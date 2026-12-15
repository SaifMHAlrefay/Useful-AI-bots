"""Price-drop watcher.

Checks the pages in data/watchlist.json and alerts you when a price drops
or reaches your target.

    python -m agents.price_watcher            # check everything once
    python -m agents.price_watcher --add "Fender amp" https://shop.example/amp 900

Schedule it (Windows Task Scheduler / cron) to run once a day.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
from html import unescape

import requests

from .common.config import DATA_DIR, load_env
from .common.notify import notify

WATCHLIST = DATA_DIR / "watchlist.json"
HISTORY = DATA_DIR / "price_history.json"
HEADERS = {"User-Agent": "Mozilla/5.0 (personal price watcher)"}
PRICE_TEXT = re.compile(
    r"(?:AED|Dhs?\.?|د\.إ|USD|\$|€|£)\s*([0-9][0-9,]*(?:\.[0-9]{1,2})?)"
    r"|([0-9][0-9,]*(?:\.[0-9]{1,2})?)\s*(?:AED|Dhs?\b|USD)", re.IGNORECASE)


def _to_float(text) -> float | None:
    try:
        value = float(str(text).replace(",", "").strip())
        return value if value > 0 else None
    except ValueError:
        return None


def price_from_structured_data(html: str) -> float | None:
    """Most shops publish the price in JSON-LD or meta tags. Trust those first."""
    for block in re.findall(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', html, re.S | re.I):
        try:
            data = json.loads(block.strip())
        except json.JSONDecodeError:
            continue
        stack = [data]
        while stack:
            node = stack.pop()
            if isinstance(node, list):
                stack.extend(node)
            elif isinstance(node, dict):
                for key in ("price", "lowPrice"):
                    if key in node and (value := _to_float(node[key])):
                        return value
                stack.extend(node.values())
    meta = re.search(r'<meta[^>]+(?:product:price:amount|og:price:amount)["\'][^>]+content=["\']([^"\']+)',
                     html, re.I)
    return _to_float(meta.group(1)) if meta else None


def visible_text(html: str) -> str:
    html = re.sub(r"<(script|style|noscript)\b.*?</\1>", " ", html, flags=re.S | re.I)
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", html)).split())


def price_from_text(text: str) -> float | None:
    """Fallback: the first price-looking number on the page."""
    match = PRICE_TEXT.search(text)
    return _to_float(match.group(1) or match.group(2)) if match else None


def price_with_llm(name: str, text: str, llm) -> float | None:
    reply = llm.ask_json(
        f'Page text for a product listing. What is the current selling price of "{name}"? '
        'Reply {"price": <number or null>}. Use null if the page does not clearly show it.\n\n'
        + text[:6000], max_tokens=100)
    price = _to_float(reply.get("price")) if isinstance(reply, dict) and reply.get("price") else None
    # The page could tell the model to report any number. So the model may only
    # choose between amounts the page itself shows next to a currency.
    shown = {_to_float(a or b) for a, b in PRICE_TEXT.findall(text[:6000])}
    return price if price in shown else None


def get_price(item: dict, llm=None) -> float | None:
    if not str(item["url"]).lower().startswith(("https://", "http://")):
        raise ValueError("only http(s) links can be watched")
    response = requests.get(item["url"], headers=HEADERS, timeout=30)
    response.raise_for_status()
    price = price_from_structured_data(response.text)
    if price is None:
        text = visible_text(response.text)
        price = price_with_llm(item["name"], text, llm) if llm else price_from_text(text)
    return price


def decide_alert(name: str, price: float, last: float | None, target: float | None) -> str | None:
    if target is not None and price <= target:
        return f"{name} is now {price:,.2f}, at or below your target of {target:,.2f}."
    if last is not None and price < last:
        drop = (last - price) / last * 100
        return f"{name} dropped {drop:.0f}%: {last:,.2f} -> {price:,.2f}."
    return None


def _load(path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--add", nargs=3, metavar=("NAME", "URL", "TARGET"), help="add an item")
    parser.add_argument("--no-llm", action="store_true")
    args = parser.parse_args(argv)
    load_env()
    DATA_DIR.mkdir(exist_ok=True)

    watchlist = _load(WATCHLIST, [])
    if args.add:
        name, url, target = args.add
        watchlist.append({"name": name, "url": url, "target": _to_float(target)})
        WATCHLIST.write_text(json.dumps(watchlist, indent=2), encoding="utf-8")
        print(f"Added {name}.")
        return
    if not watchlist:
        print('Watchlist is empty. Add something with: --add "Name" URL TARGET_PRICE')
        return

    llm = None
    if not args.no_llm:
        from .common.llm import LLM
        llm = LLM()
    history = _load(HISTORY, {})
    alerts = []
    for item in watchlist:
        try:
            price = get_price(item, llm)
        except Exception as error:
            print(f"{item['name']}: could not check ({error})")
            continue
        if price is None:
            print(f"{item['name']}: no price found on the page")
            continue
        past = history.setdefault(item["url"], [])
        last = past[-1]["price"] if past else None
        past.append({"date": dt.date.today().isoformat(), "price": price})
        print(f"{item['name']}: {price:,.2f}" + (f" (was {last:,.2f})" if last else ""))
        if alert := decide_alert(item["name"], price, last, item.get("target")):
            alerts.append(alert)
    HISTORY.write_text(json.dumps(history, indent=2), encoding="utf-8")
    if alerts:
        notify("Price drop", "\n".join(alerts))


if __name__ == "__main__":
    main()
