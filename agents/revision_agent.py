"""Revision agent.

Turns a lecture PDF into a summary sheet and flashcards, then quizzes you and
keeps asking the topics you get wrong.

    python -m agents.revision_agent make lecture5.pdf     # build summary + cards
    python -m agents.revision_agent quiz lecture5         # quiz yourself
"""
from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

from .common.config import DATA_DIR, load_env
from .common.safety import safe_name

CHUNK_CHARS = 12000
MAX_CHUNKS = 15  # caps API spend: a huge PDF cannot trigger hundreds of calls


def read_pdf(path: Path) -> str:
    from pypdf import PdfReader

    return "\n".join(page.extract_text() or "" for page in PdfReader(str(path)).pages)


def chunk_text(text: str, size: int = CHUNK_CHARS) -> list[str]:
    """Split on paragraph breaks so no chunk is longer than `size`."""
    chunks, current = [], ""
    for paragraph in text.split("\n"):
        while len(paragraph) > size:  # a single huge paragraph
            chunks.append(paragraph[:size])
            paragraph = paragraph[size:]
        if len(current) + len(paragraph) + 1 > size and current:
            chunks.append(current)
            current = ""
        current += paragraph + "\n"
    if current.strip():
        chunks.append(current)
    return chunks


def clean_cards(raw) -> list[dict]:
    cards = []
    for card in raw if isinstance(raw, list) else []:
        if isinstance(card, dict) and card.get("q") and card.get("a"):
            cards.append({"topic": str(card.get("topic") or "General"),
                          "q": str(card["q"]).strip(), "a": str(card["a"]).strip()})
    return cards


def make(pdf: Path, llm) -> Path:
    text = read_pdf(pdf)
    if len(text.strip()) < 200:
        raise SystemExit("Could not read text from that PDF (it may be scanned images).")
    cards, summaries = [], []
    chunks = chunk_text(text)
    if len(chunks) > MAX_CHUNKS:
        print(f"PDF is long: using the first {MAX_CHUNKS} of {len(chunks)} parts. Split it to cover the rest.")
    for i, chunk in enumerate(chunks[:MAX_CHUNKS], 1):
        print(f"Reading part {i}...")
        summaries.append(llm.ask(
            "Write a revision summary of these lecture notes using ONLY what is in them: "
            "key ideas as short bullets, every formula with symbols and units defined, and "
            "common mistakes. Markdown.\n\n" + chunk, max_tokens=1500))
        cards += clean_cards(llm.ask_json(
            "Make 8-12 flashcards from these lecture notes, using ONLY what is in them. "
            'JSON list of {"topic": "...", "q": "...", "a": "..."}. One fact or formula per '
            "card.\n\n" + chunk, max_tokens=2500))
    out = DATA_DIR / "revision" / safe_name(pdf.stem)
    out.mkdir(parents=True, exist_ok=True)
    (out / "summary.md").write_text(f"# {pdf.stem}: summary sheet\n\n" + "\n\n".join(summaries), encoding="utf-8")
    (out / "cards.json").write_text(json.dumps(cards, indent=2), encoding="utf-8")
    print(f"Saved {len(cards)} flashcards and a summary sheet in {out}")
    return out


def pick_card(cards: list[dict], scores: dict[str, dict], rng: random.Random) -> dict:
    """Weak topics come up more often: weight = 1 + wrong answers - half the right ones."""
    def weight(card: dict) -> float:
        s = scores.get(card["topic"], {})
        return max(0.5, 1 + s.get("wrong", 0) - 0.5 * s.get("right", 0))
    return rng.choices(cards, weights=[weight(c) for c in cards], k=1)[0]


def quiz(name: str, rounds: int = 10) -> None:
    folder = DATA_DIR / "revision" / safe_name(name)
    cards = json.loads((folder / "cards.json").read_text(encoding="utf-8"))
    score_file = folder / "scores.json"
    scores = json.loads(score_file.read_text()) if score_file.exists() else {}
    rng = random.Random()  # nosec B311 - picks quiz cards, not a security value
    right = 0
    for n in range(1, rounds + 1):
        card = pick_card(cards, scores, rng)
        input(f"\nQ{n} [{card['topic']}]: {card['q']}\n(press Enter to see the answer) ")
        print("A:", card["a"])
        ok = input("Did you get it right? (y/n) ").strip().lower().startswith("y")
        right += ok
        topic = scores.setdefault(card["topic"], {"right": 0, "wrong": 0})
        topic["right" if ok else "wrong"] += 1
    score_file.write_text(json.dumps(scores, indent=2))
    weak = sorted(scores, key=lambda t: scores[t]["right"] - scores[t]["wrong"])[:2]
    print(f"\nScore: {right}/{rounds}. Weakest topics so far: {', '.join(weak)}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("make").add_argument("pdf", type=Path)
    q = sub.add_parser("quiz")
    q.add_argument("name", help="the PDF name without .pdf")
    q.add_argument("--rounds", type=int, default=10)
    args = parser.parse_args(argv)
    load_env()
    if args.command == "make":
        from .common.llm import LLM
        make(args.pdf, LLM())
    else:
        quiz(args.name, args.rounds)


if __name__ == "__main__":
    main()
