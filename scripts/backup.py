"""A full copy of one Supabase project's data: every table and every stored file.

    python scripts/backup.py take  FOLDER    copy the data (reads only; asks for two keys)
    python scripts/backup.py prove FOLDER    restore it into an empty local database and compare
    python scripts/backup.py restore FOLDER  put it into an EMPTY database with the same migrations

pg_dump must not be older than the server, and a database dump holds none of the uploaded files, so
this reads the tables itself, all at one moment. The structure is not in the copy: it is in
supabase/migrations.
The copy holds personal data. Keep it private; the script refuses to write inside a Git folder.
"""

import getpass
import hashlib
import json
import re
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path

import httpx
import psycopg
from psycopg import sql

MIG = Path(__file__).resolve().parents[1] / "supabase" / "migrations"
BUCKET = "pannadesk-documents"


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


def take(folder: Path, db: str, url: str = "", key: str = "", http=None) -> dict:
    folder = folder.resolve()
    if any((p / ".git").exists() for p in (folder, *folder.parents)):
        raise Stop("That folder is inside a Git project. Choose one outside it.")
    if folder.exists() and any(folder.iterdir()):
        raise Stop("That folder is not empty.")
    for sub in ("tables", "files"):
        (folder / sub).mkdir(parents=True, exist_ok=True)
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
            (folder / "tables" / f"{t}.txt").write_bytes(data)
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
        (folder / "files" / f"{i:05d}.bin").write_bytes(r.content)
        note["files"][name] = {"copy": f"{i:05d}.bin", "sha256": sha(r.content)}
    (folder / "manifest.json").write_text(json.dumps(note, indent=1), encoding="utf-8")
    return note


def load(folder: Path) -> dict:
    """The manifest, after checking that no copied file changed since."""
    note = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    for t, x in note["tables"].items():
        if sha((folder / "tables" / f"{t}.txt").read_bytes()) != x["sha256"]:
            raise Stop(f"The copy of table {t} is damaged.")
    for x in note["files"].values():
        if sha((folder / "files" / x["copy"]).read_bytes()) != x["sha256"]:
            raise Stop(f"The copied file {x['copy']} is damaged.")
    return note


def restore(folder: Path, db: str) -> dict:
    """All or nothing, and only into tables that are empty and shaped the same."""
    note = load(folder)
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
                into.write((folder / "tables" / f"{t}.txt").read_bytes())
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


def prove(folder: Path) -> dict:
    """Restore into a throwaway local database whose structure comes from the migrations."""
    import pgserver

    note = load(folder)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
        srv = pgserver.get_server(d, cleanup_mode="stop")
        try:
            roles = "create role anon nologin; create role authenticated nologin;"
            srv.psql(roles)
            for p in sorted(MIG.glob("*.sql")):
                with psycopg.connect(srv.get_uri()) as c:
                    if layout(c) == note["layout"]:
                        break
                srv.psql(p.read_text(encoding="utf-8").split("-- private bucket")[0])
            return restore(folder, srv.get_uri())
        finally:
            srv.cleanup()


def tell(note: dict, words: str) -> None:
    rows = sum(t["rows"] for t in note["tables"].values())
    print(f"{words}: {len(note['tables'])} tables, {rows} rows, {len(note['files'])} files.")
    for t in ("users", "applications", "documents", "decisions"):
        if t in note["tables"]:
            print(f"  {t}: {note['tables'][t]['rows']}")


def main(argv: list[str]) -> None:
    if len(argv) != 2 or argv[0] not in ("take", "prove", "restore"):
        raise Stop(__doc__)
    what, folder = argv[0], Path(argv[1])
    if what == "prove":
        return tell(prove(folder), "PROVED, it restores and is identical")
    db = getpass.getpass(
        "Session pooler connection string, with the password in it (hidden): "
    ).strip()
    ref = re.match(
        r"postgres(?:ql)?://postgres\.([a-z]{20}):.+@[a-z0-9.-]+\.pooler\.supabase\.com:5432/", db
    )
    if not ref:
        raise Stop("That is not a Supabase Session pooler string (port 5432). Nothing was done.")
    print("Project:", ref[1])
    if what == "take":
        key = getpass.getpass("service_role key of the same project (hidden): ").strip()
        return tell(take(folder, db, f"https://{ref[1]}.supabase.co", key), "COPIED")
    if (
        input(f"This writes into {ref[1]}. Type:  restore into {ref[1]}\n> ").strip()
        != f"restore into {ref[1]}"
    ):
        raise Stop("Not confirmed. Nothing was changed.")
    tell(restore(folder, db), "RESTORED (tables; upload the files folder separately)")


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except (Stop, KeyboardInterrupt) as e:
        sys.exit(f"\n{e or 'Stopped.'}")
    except psycopg.OperationalError:
        sys.exit("\nThe database could not be opened. Check the string and the password.")
