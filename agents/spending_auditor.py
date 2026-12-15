"""Subscription and spending auditor.

Reads a bank statement export (CSV), finds recurring charges and shows where
the money goes. The maths is done in code; Claude only writes the advice.

    python -m agents.spending_auditor data/statement.csv
    python -m agents.spending_auditor data/statement.csv --no-llm
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import re
import statistics
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

from .common.config import REPORTS_DIR, load_env
from .common.notify import notify
from .common.safety import sanitize_markdown

DATE_FORMATS = ["%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%m/%d/%Y", "%d %b %Y", "%d-%b-%Y", "%d/%m/%y"]
DATE_COLS = ("date", "transaction date", "posting date", "value date")
DESC_COLS = ("description", "details", "merchant", "narration", "transaction details", "payee")
AMOUNT_COLS = ("amount", "debit", "withdrawal", "amount (aed)", "transaction amount")


@dataclass
class Txn:
    date: dt.date
    description: str
    amount: float  # money spent, always positive

    @property
    def merchant(self) -> str:
        return clean_merchant(self.description)


@dataclass
class Recurring:
    merchant: str
    amount: float
    every: str  # "monthly" or "yearly"
    count: int
    last: dt.date

    @property
    def yearly_cost(self) -> float:
        return self.amount * (12 if self.every == "monthly" else 1)


def parse_date(text: str) -> dt.date | None:
    for fmt in DATE_FORMATS:
        try:
            return dt.datetime.strptime(text.strip(), fmt).date()
        except ValueError:
            continue
    return None


def parse_amount(text: str) -> float | None:
    text = (text or "").strip()
    if not text:
        return None
    negative = text.startswith("-") or (text.startswith("(") and text.endswith(")"))
    digits = re.sub(r"[^0-9.]", "", text.replace(",", ""))
    if not digits or digits == ".":
        return None
    try:
        return -float(digits) if negative else float(digits)
    except ValueError:
        return None


def clean_merchant(description: str) -> str:
    """'NETFLIX.COM 4029357733 AE' -> 'NETFLIX.COM' so repeat charges group together."""
    text = re.sub(r"(?i)\b(pos|purchase|card|payment|debit|ref|txn|trx|ecom|www)\b[:#]?", " ", description.upper())
    text = re.sub(r"[*#]\S*", " ", text)
    words = [w for w in re.split(r"[\s,/]+", text)
             if len(w) > 1 and sum(c.isdigit() for c in w) < 2]  # drop reference codes
    return " ".join(words[:2]) or description.upper().strip()


def _pick(header: list[str], names: tuple[str, ...]) -> str | None:
    lowered = {h.lower().strip(): h for h in header}
    return next((lowered[n] for n in names if n in lowered), None)


def read_statement(path: Path) -> list[Txn]:
    with open(path, newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        header = reader.fieldnames or []
        date_col, desc_col, amount_col = (_pick(header, c) for c in (DATE_COLS, DESC_COLS, AMOUNT_COLS))
        if not (date_col and desc_col and amount_col):
            raise SystemExit(f"Could not find date/description/amount columns in: {header}")
        spend_is_positive = amount_col.lower().strip() in ("debit", "withdrawal")
        rows = []
        for row in reader:
            date, amount = parse_date(row[date_col] or ""), parse_amount(row[amount_col])
            if date and amount is not None:
                rows.append((date, row[desc_col].strip(), amount))
    if not spend_is_positive and rows:
        # one "amount" column: spending is whichever sign appears most often
        negatives = sum(1 for r in rows if r[2] < 0)
        sign = -1 if negatives >= len(rows) / 2 else 1
        rows = [(d, desc, a * sign) for d, desc, a in rows]
    return [Txn(d, desc, a) for d, desc, a in rows if a > 0]


def find_recurring(txns: list[Txn]) -> list[Recurring]:
    by_merchant: dict[str, list[Txn]] = defaultdict(list)
    for txn in txns:
        by_merchant[txn.merchant].append(txn)
    found = []
    for merchant, items in by_merchant.items():
        if len(items) < 2:
            continue
        items.sort(key=lambda t: t.date)
        typical = statistics.median(t.amount for t in items)
        steady = [t for t in items if abs(t.amount - typical) <= 0.15 * typical]
        if len(steady) < 2:
            continue
        gaps = [(b.date - a.date).days for a, b in zip(steady, steady[1:])]
        gap = statistics.median(gaps)
        if 25 <= gap <= 35:
            every = "monthly"
        elif 350 <= gap <= 380:
            every = "yearly"
        else:
            continue
        found.append(Recurring(merchant, round(steady[-1].amount, 2), every, len(steady), steady[-1].date))
    return sorted(found, key=lambda r: -r.yearly_cost)


def build_report(txns: list[Txn], recurring: list[Recurring]) -> str:
    total = sum(t.amount for t in txns)
    by_merchant: dict[str, float] = defaultdict(float)
    for t in txns:
        by_merchant[t.merchant] += t.amount
    top = sorted(by_merchant.items(), key=lambda kv: -kv[1])[:10]
    first, last = min(t.date for t in txns), max(t.date for t in txns)
    lines = [
        f"# Spending audit ({first} to {last})", "",
        f"Total spent: **{total:,.2f}** across {len(txns)} payments.", "",
        "## Recurring charges", "",
    ]
    if recurring:
        lines += ["| Merchant | Amount | How often | Seen | Last charged | Cost per year |",
                  "|---|---|---|---|---|---|"]
        lines += [f"| {r.merchant} | {r.amount:,.2f} | {r.every} | {r.count}x | {r.last} | {r.yearly_cost:,.2f} |"
                  for r in recurring]
        lines += ["", f"Recurring charges cost about **{sum(r.yearly_cost for r in recurring):,.2f} per year**."]
    else:
        lines.append("None found.")
    lines += ["", "## Biggest spending", "", "| Merchant | Total |", "|---|---|"]
    lines += [f"| {m} | {v:,.2f} |" for m, v in top]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("statement", type=Path, help="CSV export from your bank")
    parser.add_argument("--no-llm", action="store_true", help="numbers only, no advice")
    args = parser.parse_args(argv)
    load_env()

    txns = read_statement(args.statement)
    if not txns:
        raise SystemExit("No spending found in that file.")
    recurring = find_recurring(txns)
    report = build_report(txns, recurring)
    if not args.no_llm:
        from .common.llm import LLM

        report += "\n\n## What to do\n\n" + sanitize_markdown(LLM().ask(
            "Here is a spending summary computed from a bank statement:\n\n" + report +
            "\n\nIn plain words, give the 3 easiest savings (overlapping subscriptions, "
            "ones likely forgotten, anything unusually high), each with the yearly amount "
            "saved using only the numbers above. No investment advice. Under 150 words.",
            max_tokens=600))
    REPORTS_DIR.mkdir(exist_ok=True)
    path = REPORTS_DIR / f"spending-{dt.date.today()}.md"
    path.write_text(report, encoding="utf-8")
    print(report)
    notify("Spending audit", f"{len(recurring)} recurring charges found. Report: {path.name}")


if __name__ == "__main__":
    main()
