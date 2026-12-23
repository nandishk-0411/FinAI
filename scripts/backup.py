"""An encrypted copy of one Supabase project's data: every table and every stored file, in one file.

    python scripts/backup.py take  FILE    copy the data (reads only; asks for the keys, hidden)
    python scripts/backup.py prove FILE    restore it into an empty local database and compare
    python scripts/backup.py restore FILE  put it into an EMPTY database with the same migrations

pg_dump must not be older than the server, and a database dump holds none of the uploaded files, so
this reads the tables itself, all at one moment. The structure is not in the copy: it is in
supabase/migrations. The file is encrypted (AES-256-GCM, key from a password through scrypt) before
it is written; without the password nobody can open it, and it cannot be recovered.
"""

import getpass
import hashlib
import io
import json
import os
import re
import shutil
import sys
import tempfile
import time
import urllib.parse
import zipfile
from datetime import UTC, datetime
from pathlib import Path

import httpx
import psycopg
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
from psycopg import sql

MIG = Path(__file__).resolve().parents[1] / "supabase" / "migrations"
BUCKET = "pannadesk-documents"
MAGIC = b"KYCBOT-BACKUP-1\n"
SHARED = ("onedrive", "dropbox", "google drive", "googledrive", "icloud", "public")


class Stop(Exception):
    """A plain reason to go no further."""


def layout(c) -> dict[str, list[list[str]]]:
    """{table: [[column, type, nullable, default], ...]} for the tables of this project."""
    out: dict[str, list[list[str]]] = {}
    for t, *col in c.execute(
        "select c.table_name, c.column_name, c.data_type, c.is_nullable, "
        "coalesce(c.column_default,'') "
        "from information_schema.columns c join information_schema.tables t "
        "using (table_schema, table_name) "
        "where c.table_schema='public' and t.table_type='BASE TABLE' and c.is_generated='NEVER' "
        "order by c.table_name, c.column_name"
    ):
        out.setdefault(t, []).append(col)
    return out


def parents_first(c, tables) -> list[str]:
    links = c.execute(
        "select distinct conrelid::regclass::text, confrelid::regclass::text from pg_constraint "
        "where contype='f' and connamespace='public'::regnamespace and conrelid<>confrelid"
    ).fetchall()
    needs = {t: {b.strip('"') for a, b in links if a.strip('"') == t} for t in tables}
    order: list[str] = []
    while needs:
        free = sorted(t for t, n in needs.items() if not n - set(order))
        if not free:
            raise Stop("The tables refer to each other in a circle.")
        order += free
        for t in free:
            del needs[t]
    return order


def copy_out(c, table, columns) -> bytes:
    """One table as text, in a fixed row order, so equal contents give equal bytes."""
    cols = sql.SQL(",").join(sql.Identifier(x[0]) for x in columns)
    q = sql.SQL('copy (select {} from {} t order by t::text collate "C") to stdout').format(
        cols, sql.Identifier("public", table)
    )
    with c.cursor().copy(q) as out:
        return b"".join(out)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def seal(parts: dict[str, bytes], password: str) -> bytes:
    box = io.BytesIO()
    with zipfile.ZipFile(box, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in parts.items():
            z.writestr(name, data)
    head = MAGIC + os.urandom(16)
    nonce = os.urandom(12)
    return head + nonce + AESGCM(_key(password, head[-16:])).encrypt(nonce, box.getvalue(), head)


def unseal(data: bytes, password: str) -> dict[str, bytes]:
    n = len(MAGIC) + 16
    if not data.startswith(MAGIC):
        raise Stop("That is not one of our backups.")
    try:
        plain = AESGCM(_key(password, data[n - 16 : n])).decrypt(
            data[n : n + 12], data[n + 12 :], data[:n]
        )
    except InvalidTag:
        raise Stop("Wrong password, or the file is damaged.") from None
    with zipfile.ZipFile(io.BytesIO(plain)) as z:
        return {name: z.read(name) for name in z.namelist()}


def _key(password: str, salt: bytes) -> bytes:
    return Scrypt(salt=salt, length=32, n=2**16, r=8, p=1).derive(password.encode())


def private_place(file: Path) -> Path:
    file = file.resolve()
    if any((p / ".git").exists() for p in file.parents):
        raise Stop("That place is inside a Git project. Choose one outside it.")
    if any(p.name.lower().startswith(SHARED) for p in file.parents):
        raise Stop("That place is shared or copied to a cloud. Choose another one.")
    if file.exists():
        raise Stop("That file exists already. Nothing was overwritten.")
    return file


def take(file: Path, password: str, db: str, url: str = "", key: str = "", http=None) -> dict:
    file = private_place(file)
    parts: dict[str, bytes] = {}
    with psycopg.connect(db, connect_timeout=20, prepare_threshold=None) as c:
        c.read_only = True
        c.isolation_level = psycopg.IsolationLevel.REPEATABLE_READ  # all tables at one moment
        c.execute("set local time zone 0")  # times are written the same everywhere
        shape = layout(c)
        note = {
            "taken": datetime.now(UTC).isoformat(),
            "server": c.execute("show server_version").fetchone()[0],
            "layout": shape,
            "order": parents_first(c, shape),
            "tables": {},
            "files": {},
        }
        for t, cols in shape.items():
            data = copy_out(c, t, cols)
            parts[f"tables/{t}.txt"] = data
            n = c.execute(sql.SQL("select count(*) from {}").format(sql.Identifier("public", t)))
            note["tables"][t] = {"rows": n.fetchone()[0], "sha256": sha(data)}
        stored = []
        if url:
            stored = c.execute(
                "select name, (metadata->>'size')::bigint from storage.objects where bucket_id=%s",
                (BUCKET,),
            ).fetchall()
    http = http or httpx.Client(timeout=60)
    for i, (name, size) in enumerate(sorted(stored)):
        r = http.get(
            f"{url}/storage/v1/object/authenticated/{BUCKET}/{name}",
            headers={"apikey": key, "Authorization": f"Bearer {key}"},
        )
        if r.status_code != 200 or (size is not None and len(r.content) != size):
            raise Stop(
                f"Stored file {i + 1} could not be copied completely. The backup is not usable."
            )
        parts[f"files/{i:05d}.bin"] = r.content
        note["files"][name] = {"copy": f"{i:05d}.bin", "sha256": sha(r.content)}
    parts["manifest.json"] = json.dumps(note).encode()
    file.parent.mkdir(parents=True, exist_ok=True)
    with file.open("xb") as f:
        f.write(seal(parts, password))
    return note


def load(file: Path, password: str) -> tuple[dict, dict[str, bytes]]:
    """The list of contents and the contents, after checking each against its fingerprint."""
    parts = unseal(file.read_bytes(), password)
    note = json.loads(parts["manifest.json"])
    for t, x in note["tables"].items():
        if sha(parts[f"tables/{t}.txt"]) != x["sha256"]:
            raise Stop(f"The copy of table {t} is damaged.")
    for x in note["files"].values():
        if sha(parts[f"files/{x['copy']}"]) != x["sha256"]:
            raise Stop(f"The copied file {x['copy']} is damaged.")
    return note, parts


def restore(file: Path, password: str, db: str) -> dict:
    """All or nothing, and only into tables that are empty and shaped the same."""
    note, parts = load(file, password)
    with psycopg.connect(db, connect_timeout=20, prepare_threshold=None) as c:
        c.execute("set local time zone 0")
        if layout(c) != note["layout"]:
            raise Stop("The tables there have another shape. Apply the same migrations first.")
        for t in note["order"]:
            if c.execute(
                sql.SQL("select 1 from {} limit 1").format(sql.Identifier("public", t))
            ).fetchone():
                raise Stop(f"Table {t} is not empty. Nothing was changed.")
        for t in note["order"]:
            cols = sql.SQL(",").join(sql.Identifier(x[0]) for x in note["layout"][t])
            with c.cursor().copy(
                sql.SQL("copy {} ({}) from stdin").format(sql.Identifier("public", t), cols)
            ) as into:
                into.write(parts[f"tables/{t}.txt"])
        for t, cols in note["layout"].items():  # numbering continues after the highest restored row
            for name, _, _, default in cols:
                if default.startswith("nextval("):
                    c.execute(
                        sql.SQL("select setval(pg_get_serial_sequence({}, {}), max({})) from {}"
                        ).format(
                            sql.Literal(f'public."{t}"'), sql.Literal(name), sql.Identifier(name),
                            sql.Identifier("public", t),
                        )
                    )  # fmt: skip
        for t, x in note["tables"].items():
            if sha(copy_out(c, t, note["layout"][t])) != x["sha256"]:
                raise Stop(f"Table {t} did not come back the same. Nothing was changed.")
    return note


def prove(file: Path, password: str) -> dict:
    """Restore into a throwaway local database whose structure comes from the migrations."""
    import pgserver

    note, _ = load(file, password)
    place = tempfile.mkdtemp(prefix="kycbot-prove-")
    try:
        srv = pgserver.get_server(place, cleanup_mode="stop")
        try:
            roles = "create role anon nologin; create role authenticated nologin;"
            srv.psql(roles)
            for p in sorted(MIG.glob("*.sql")):
                with psycopg.connect(srv.get_uri()) as c:
                    if layout(c) == note["layout"]:
                        break
                srv.psql(p.read_text(encoding="utf-8").split("-- private bucket")[0])
            return restore(file, password, srv.get_uri())
        finally:
            srv.cleanup()
    finally:  # the restored copy is readable, so it must really be gone
        for _ in range(20):
            shutil.rmtree(place, ignore_errors=True)
            if not Path(place).exists():
                break
            time.sleep(0.5)
        else:
            print(f"DELETE THIS FOLDER BY HAND, it holds readable data: {place}")


def tell(note: dict, words: str) -> None:
    rows = sum(t["rows"] for t in note["tables"].values())
    print(f"{words}: {len(note['tables'])} tables, {rows} rows, {len(note['files'])} files.")
    for t in ("users", "applications", "documents", "decisions"):
        if t in note["tables"]:
            print(f"  {t}: {note['tables'][t]['rows']}")


def ask(label: str) -> str:
    return getpass.getpass(label + " (hidden), then Enter: ").strip().strip("\"'")


def database() -> tuple[str, str]:
    db = ask("Session pooler connection string")
    if hole := re.search(r"\[YOUR-[A-Z-]*PASSWORD\]", db, re.I):
        db = db.replace(hole[0], urllib.parse.quote(ask("Database password"), safe=""))
    ref = re.fullmatch(
        r"postgres(?:ql)?://postgres\.([a-z]{20}):.+@[a-z0-9.-]+\.pooler\.supabase\.com:5432/postgres",
        db,
    )
    if not ref:
        raise Stop("That is not a Supabase Session pooler string (port 5432). Nothing was done.")
    print("Project:", ref[1])
    return db, ref[1]


def main(argv: list[str]) -> None:
    if len(argv) != 2 or argv[0] not in ("take", "prove", "restore"):
        raise Stop(__doc__)
    what, file = argv[0], Path(argv[1])
    if what == "prove":
        note = prove(file, ask("Backup password"))
        return tell(note, "PROVED, it restores and is identical")
    if what == "take":
        private_place(file)
        password = ask("Choose a NEW password for the backup, 12 characters or more")
        if len(password) < 12:
            raise Stop("That is too short. Nothing was copied.")
        if ask("The same password again") != password:
            raise Stop("The two were not the same. Nothing was copied.")
        db, ref = database()
        key = ask("service_role key of the same project")
        return tell(take(file, password, db, f"https://{ref}.supabase.co", key), "COPIED")
    password = ask("Backup password")
    db, ref = database()
    if (
        input(f"This writes into {ref}. Type:  restore into {ref}\n> ").strip()
        != f"restore into {ref}"
    ):
        raise Stop("Not confirmed. Nothing was changed.")
    tell(restore(file, password, db), "RESTORED (tables only; the stored files are in the backup)")


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except (Stop, KeyboardInterrupt) as e:
        sys.exit(f"\n{e or 'Stopped.'}")
    except psycopg.OperationalError:
        sys.exit("\nThe database could not be opened. Check the string and the password.")
