"""Tomorrow to-do bot.

Asks what you want to add to tomorrow's to-do list, checks Todoist for
duplicates, and only adds what is not already there.

    python -m agents.todo_bot                      # asks you in the terminal
    python -m agents.todo_bot --items "gym, bio chapter 7"
    python -m agents.todo_bot --dry-run            # show what would happen
"""
from __future__ import annotations

import argparse
import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher

import requests

from .common.config import load_env, require_env
from .common.llm import LLM
from .common.notify import notify

TODOIST_API = "https://api.todoist.com/api/v1"
FILLER = {"a", "an", "the", "to", "my", "go", "do", "some", "for", "of", "on", "at", "and"}


# --------------------------------------------------------------------- Todoist
class TodoistClient:
    def __init__(self, token: str, session: requests.Session | None = None):
        self.session = session or requests.Session()
        self.session.headers.update({"Authorization": f"Bearer {token}"})

    def tasks_matching(self, query: str) -> list[dict]:
        """All open tasks matching a Todoist filter such as 'tomorrow | overdue'."""
        tasks: list[dict] = []
        cursor = None
        while True:
            params = {"query": query, "limit": 200}
            if cursor:
                params["cursor"] = cursor
            response = self.session.get(f"{TODOIST_API}/tasks/filter", params=params, timeout=20)
            response.raise_for_status()
            body = response.json()
            if isinstance(body, list):  # older API shape
                return tasks + body
            tasks += body.get("results", [])
            cursor = body.get("next_cursor")
            if not cursor:
                return tasks

    def add_task(self, content: str, due_string: str = "tomorrow") -> dict:
        response = self.session.post(
            f"{TODOIST_API}/tasks",
            json={"content": content, "due_string": due_string},
            timeout=20,
        )
        response.raise_for_status()
        return response.json()


# ------------------------------------------------------------ duplicate checks
def split_items(text: str) -> list[str]:
    """'gym, read ch 7; call bank' -> ['gym', 'read ch 7', 'call bank']"""
    parts = re.split(r"[\n;,]+", text)
    seen, items = set(), []
    for part in parts:
        item = re.sub(r"^\s*(?:[-*•]|\d+[.)])\s*", "", part).strip()
        if item and item.lower() not in seen:
            seen.add(item.lower())
            items.append(item)
    return items


def normalise(text: str) -> str:
    words = re.findall(r"[a-z0-9]+", text.lower())
    return " ".join(w for w in words if w not in FILLER)


def is_obvious_duplicate(new: str, existing: str) -> bool:
    """Same task once case, punctuation and filler words are ignored."""
    a, b = normalise(new), normalise(existing)
    if not a or not b:
        return False
    if a == b or set(a.split()) == set(b.split()):
        return True
    if re.findall(r"\d+", a) != re.findall(r"\d+", b):
        return False  # "chapter 7" and "chapter 8" are different tasks
    return SequenceMatcher(None, a, b).ratio() >= 0.9


def llm_duplicates(items: list[str], existing: list[str], llm: LLM) -> dict[str, str]:
    """Ask Claude which items mean the same as an existing task."""
    if not items or not existing:
        return {}
    numbered = "\n".join(f"{i}: {t}" for i, t in enumerate(existing))
    prompt = (
        "Existing to-do tasks:\n" + numbered + "\n\nNew items:\n"
        + "\n".join(f"- {i}" for i in items)
        + "\n\nFor each new item decide if an existing task already covers the SAME thing "
        "(same action and same subject, even if worded differently). Different amounts, "
        "chapters or subjects are NOT duplicates. If unsure, it is not a duplicate.\n"
        'Reply as JSON: [{"item": "<new item exactly as given>", "duplicate_of": <number or null>}]'
    )
    result: dict[str, str] = {}
    for row in llm.ask_json(prompt):
        index = row.get("duplicate_of")
        if isinstance(index, int) and 0 <= index < len(existing) and row.get("item") in items:
            result[row["item"]] = existing[index]
    return result


@dataclass
class Plan:
    to_add: list[str] = field(default_factory=list)
    skipped: dict[str, str] = field(default_factory=dict)  # new item -> existing task


def plan_additions(items: list[str], existing: list[str], llm: LLM | None = None) -> Plan:
    plan = Plan()
    unsure: list[str] = []
    for item in items:
        match = next((e for e in existing if is_obvious_duplicate(item, e)), None)
        if match:
            plan.skipped[item] = match
        else:
            unsure.append(item)
    if llm and unsure:
        try:
            plan.skipped.update(llm_duplicates(unsure, existing, llm))
        except Exception as error:  # the bot still works without the smart check
            print(f"(smart duplicate check skipped: {error})")
    plan.to_add = [i for i in unsure if i not in plan.skipped]
    return plan


# ------------------------------------------------------------------------ main
def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--items", help="comma-separated tasks; skips the question")
    parser.add_argument("--dry-run", action="store_true", help="do not change Todoist")
    parser.add_argument("--no-llm", action="store_true", help="exact/fuzzy matching only")
    args = parser.parse_args(argv)

    load_env()
    question = "What do you want to add to tomorrow's to-do list?"
    if args.items is None:
        notify("To-do bot", question)
        text = input("> ")
    else:
        text = args.items
    items = split_items(text)
    if not items or text.strip().lower() in {"nothing", "no", "none", "n"}:
        print("Okay, nothing added.")
        return

    todoist = TodoistClient(require_env("TODOIST_API_TOKEN"))
    existing = [t["content"] for t in todoist.tasks_matching("tomorrow | today | overdue")]
    plan = plan_additions(items, existing, None if args.no_llm else LLM())

    for item in plan.to_add:
        if not args.dry_run:
            todoist.add_task(item, "tomorrow")
    lines = []
    if plan.to_add:
        lines.append(("Would add: " if args.dry_run else "Added: ") + ", ".join(plan.to_add))
    for item, match in plan.skipped.items():
        lines.append(f'Skipped "{item}" (already there as "{match}")')
    notify("To-do bot", "\n".join(lines) or "Nothing to add.")


if __name__ == "__main__":
    main()
