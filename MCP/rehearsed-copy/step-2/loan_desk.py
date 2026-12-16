import csv
from pathlib import Path
from typing import Annotated
from pydantic import Field
from fastmcp import FastMCP

mcp = FastMCP("loan-desk")
HERE = Path(__file__).parent

def rows(name):
    with open(HERE / name, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))

def borrower(borrower_id):
    for b in rows("borrowers.csv"):
        if b["id"] == borrower_id:
            return b
    raise ValueError(f"Unknown borrower '{borrower_id}'. Use list_borrowers for valid ids.")

@mcp.tool
def list_borrowers() -> list[dict]:
    """List every borrower. sales_* is yearly sales; owed_* is what the borrower's customers owe it (not its loan); limit is the most we lend it. All amounts are in Rs lakh."""
    return rows("borrowers.csv")

@mcp.tool
def days_to_pay(borrower_id: str) -> dict:
    """Days to pay (owed / sales x 365) for last year and this year."""
    b = borrower(borrower_id)
    days = lambda y: round(float(b[f"owed_{y}"]) / float(b[f"sales_{y}"]) * 365)
    last, this = days("last_year"), days("this_year")
    if max(last, this) > 365:
        raise ValueError(f"Refusing to answer: days to pay is {max(last, this)}, more than 365. The data is probably wrong.")
    return {"borrower_id": borrower_id, "last_year": last, "this_year": this}

@mcp.tool
def get_evidence(borrower_id: str) -> list[dict]:
    """What we know about a borrower, and the source of each fact."""
    borrower(borrower_id)
    return [e for e in rows("evidence.csv") if e["borrower_id"] == borrower_id]

@mcp.tool
def request_limit_change(borrower_id: str, new_limit: Annotated[float, Field(ge=1, le=200)], reason: str) -> str:
    """Ask for a new limit (Rs lakh, 1 to 200). Only adds a line to requests.csv for a person to decide; changes nothing else."""
    borrower(borrower_id)
    with open(HERE / "requests.csv", "a", newline="", encoding="utf-8") as f:
        csv.writer(f).writerow([borrower_id, new_limit, reason, "waiting for a person"])
    return "Request saved: waiting for a person. No limit has been changed."

if __name__ == "__main__":
    mcp.run()
