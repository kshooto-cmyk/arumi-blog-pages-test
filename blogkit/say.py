"""メッセージを、ブログの言語で出す。日本語と英語を並べて書き、language が ja なら日本語、ほかは英語にする。"""

from __future__ import annotations

import re
from pathlib import Path

_japanese = True


def use(language: str) -> None:
    global _japanese
    _japanese = language.lower().split("-")[0] == "ja"


def use_blog(root: Path) -> None:
    """blog.yaml の language に合わせる。書き方の間違いで設定を読めないときも、その間違いを正しい言語で伝えられるように、1行だけを探す。"""
    try:
        m = re.search(r"^language:\s*[\"']?([A-Za-z-]+)", (root / "blog.yaml").read_text(encoding="utf-8"), re.M)
    except (OSError, UnicodeError):
        return
    use(m[1] if m else "ja")


def say(ja: str, en: str) -> str:
    return ja if _japanese else en


def listing(items) -> str:
    return say("・", ", ").join(items)
