import csv
from pathlib import Path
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
    """List every borrower with its sales, amount owed and credit limit."""
    return rows("borrowers.csv")

@mcp.tool
def days_to_pay(borrower_id: str) -> dict:
    """Days to pay (owed / sales x 365) for last year and this year."""
    b = borrower(borrower_id)
    days = lambda y: round(float(b[f"owed_{y}"]) / float(b[f"sales_{y}"]) * 365)
    return {"borrower_id": borrower_id, "last_year": days("last_year"), "this_year": days("this_year")}

@mcp.tool
def get_evidence(borrower_id: str) -> list[dict]:
    """What we know about a borrower, and the source of each fact."""
    borrower(borrower_id)
    return [e for e in rows("evidence.csv") if e["borrower_id"] == borrower_id]

if __name__ == "__main__":
    mcp.run()
