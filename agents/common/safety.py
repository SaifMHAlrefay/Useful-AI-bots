"""Controls that sit in code, outside the model.

Anything Claude writes may have been steered by text it read (a web page, a
PDF, a repo file). So model output is treated as untrusted data and
cleaned here before it is saved or shown.
"""
from __future__ import annotations

import re

_IMAGE = re.compile(r"!\[([^\]]*)\]\([^)]*\)")
_LINK = re.compile(r"\[([^\]]+)\]\(\s*<?([^)\s>]+)>?[^)]*\)")
_HTML = re.compile(r"<[^>]+>")
_BARE_URL = re.compile(r"(?<![\w(])(?:https?://|www\.)[^\s)>\]]+")


def sanitize_markdown(text: str, allowed_urls: set[str] | frozenset[str] = frozenset()) -> str:
    """Remove ways for injected text to reach out of a report.

    - images are dropped (loading a remote image can leak data in its URL)
    - raw HTML is dropped
    - a link survives only if its URL is one we fetched ourselves; any other
      link, and any bare URL, is replaced by its text / a placeholder
    """
    text = _IMAGE.sub(lambda m: m.group(1), text)
    text = _HTML.sub("", text)
    kept: list[str] = []

    def link(match: re.Match) -> str:
        if match.group(2) in allowed_urls:
            kept.append(match.group(0))
            return f"\x00{len(kept) - 1}\x00"
        return match.group(1)

    text = _LINK.sub(link, text)
    text = _BARE_URL.sub(lambda m: m.group(0) if m.group(0) in allowed_urls else "[link removed]", text)
    return re.sub(r"\x00(\d+)\x00", lambda m: kept[int(m.group(1))], text)


def safe_name(name: str) -> str:
    """A folder-safe name: no slashes, dots-only names or drive letters."""
    cleaned = re.sub(r"[^\w .-]", "_", name).strip(" .")
    if not cleaned:
        raise ValueError("empty name")
    return cleaned
