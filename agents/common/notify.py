"""Send a message to the terminal and, if set up, to your phone via ntfy."""
from __future__ import annotations

import os

import requests


def notify(title: str, message: str) -> bool:
    """Print the message; also push it to the phone when NTFY_TOPIC is set.

    Returns True if a phone notification was sent.
    """
    print(f"\n[{title}] {message}")
    topic = os.environ.get("NTFY_TOPIC", "").strip()
    if not topic:
        return False
    try:
        server = os.environ.get("NTFY_SERVER", "https://ntfy.sh").rstrip("/")
        if not server.startswith("https://"):
            print("(phone notification skipped: NTFY_SERVER must use https)")
            return False
        headers = {"Title": title.encode("ascii", "ignore").decode() or "Agent"}
        if token := os.environ.get("NTFY_TOKEN", "").strip():
            headers["Authorization"] = f"Bearer {token}"  # for a protected topic
        response = requests.post(
            f"{server}/{topic}",
            data=message.encode("utf-8"),
            headers=headers,
            timeout=10,
        )
        return response.ok
    except requests.RequestException as error:
        print(f"(phone notification failed: {error})")
        return False
