"""Runs inside the worker image before it starts: do both keys open the one chosen project, and nothing else?
Prints one plain line and never a key."""

import os
import re
import sys

PROJECTS = {"preview": "duupnlwjavjvofjsjqki", "production": "xzkbwcqskmdhwsskehnp"}
WHERE = os.environ.get("KYCBOT_PROJECT", "preview")
REF = PROJECTS.get(WHERE, "none")
URL = f"https://{REF}.supabase.co"
DB = re.compile(
    rf"postgres(?:ql)?://postgres\.{REF}:(.+)@[a-z0-9.-]+\.pooler\.supabase\.com:(?:6543|5432)/postgres"
)


def main() -> str | None:
    import httpx
    import psycopg

    db, key = os.environ.get("SUPABASE_DB_URL", ""), os.environ.get("SUPABASE_SERVICE_ROLE_KEY", "")
    if os.environ.get("SUPABASE_URL") != URL or not DB.fullmatch(db):
        return f"REFUSED: these settings are not for the {WHERE} project."
    if os.environ.get("FINAI_AI_EXTERNAL") != "0":
        return "REFUSED: outside AI must be off."
    try:
        with psycopg.connect(db, connect_timeout=15, prepare_threshold=None) as c:
            c.execute("select 1 from public.processing_jobs limit 1")
    except psycopg.errors.UndefinedTable:
        return "REFUSED: the database steps of this release have not been applied there yet."
    except psycopg.OperationalError as e:
        wrong = "password" in str(e).lower()
        return "REFUSED: the database " + (
            "did not accept that password." if wrong else "could not be reached."
        )
    try:
        r = httpx.get(
            f"{URL}/storage/v1/bucket/{os.environ['SUPABASE_STORAGE_BUCKET']}",
            headers={"apikey": key, "Authorization": f"Bearer {key}"},
            timeout=15,
        )
    except httpx.HTTPError:
        return "REFUSED: the file storage could not be reached."
    if r.status_code != 200:
        return "REFUSED: the file storage did not accept that service_role key."
    print(f"ACCEPTED: both keys open the {WHERE} project.")
    return None


if __name__ == "__main__":
    if problem := main():
        print(problem)
        sys.exit(1)
