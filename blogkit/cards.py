"""本文の ::: の枠を、HTMLに変える。

    :::point        ポイント。ほかに conclusion（結論）、note（補足）、warning（注意）
    中身は Markdown
    :::

    :::product      商品の紹介
    name: 商品名
    desc: ひとこと
    spec: 大きさや値段
    link: https://...
    :::
"""

from __future__ import annotations

import html
import re

import markdown

from .say import say

BOXES = ("conclusion", "point", "note", "warning")
FIELDS = ("name", "desc", "spec", "link")
_OPEN = re.compile(r":::([A-Za-z]+)\s*")
_FENCE = re.compile(r"\s{0,3}(`{3,}|~{3,})")


def to_html(text: str) -> str:
    return markdown.markdown(text, extensions=["tables", "fenced_code", "sane_lists", "footnotes"])


def _product(body: str, line: int, t: dict) -> str:
    got: dict[str, str] = {}
    for row in filter(str.strip, body.splitlines()):
        key, sep, value = row.partition(":")
        key = key.strip()
        if not sep or key not in FIELDS or key in got:
            raise ValueError(say(f"本文{line}行目の :::product に書けるのは {'・'.join(FIELDS)} を1回ずつです：{row.strip()}", f":::product on line {line} of the text can only have {', '.join(FIELDS)}, once each: {row.strip()}"))
        got[key] = value.strip()
    if not got.get("name") or not re.fullmatch(r"https?://\S+", got.get("link", "")):
        raise ValueError(say(f"本文{line}行目の :::product には name と、https:// から始まる link が要ります", f":::product on line {line} of the text needs a name and a link starting with https://"))
    rows = "".join(f'<p class="product-{k}">{html.escape(got[k])}</p>' for k in ("name", "desc", "spec") if got.get(k))
    return f'<div class="card product"><div>{rows}</div><a class="button" rel="sponsored noopener" href="{html.escape(got["link"])}">{html.escape(t["product_link"])}</a></div>'


def render(text: str, t: dict) -> str:
    # 脚注の番号が枠の前後で切れないように、枠は目印に置き換え、本文は1回で変える
    out: list[str] = []
    cards: list[str] = []
    kind, start, buf, fence = "", 0, [], ""
    for no, line in enumerate(text.splitlines(), 1):
        mark = _FENCE.match(line)
        if mark and not fence:
            fence = mark[1]
        elif mark and mark[1].startswith(fence) and not line.strip().strip(fence[0]):
            fence = ""
        opened = None if fence else _OPEN.fullmatch(line)
        closed = not fence and line.strip() == ":::"
        if opened:
            if kind:
                raise ValueError(say(f"本文{start}行目の :::{kind} が閉じていません", f":::{kind} on line {start} of the text is never closed"))
            if opened[1] not in (*BOXES, "product"):
                raise ValueError(say(f"本文{no}行目の :::{opened[1]} は使えません（{'・'.join((*BOXES, 'product'))}）", f":::{opened[1]} on line {no} of the text is not available (use {', '.join((*BOXES, 'product'))})"))
            kind, start, buf = opened[1], no, []
        elif closed:
            if not kind:
                raise ValueError(say(f"本文{no}行目の ::: に、始まりがありません", f"::: on line {no} of the text closes a box that was never opened"))
            body = "\n".join(buf).strip()
            if not body:
                raise ValueError(say(f"本文{start}行目の :::{kind} の中身が空です", f":::{kind} on line {start} of the text is empty"))
            cards.append(_product(body, start, t) if kind == "product" else
                         f'<div class="card {kind}"><p class="card-label">{html.escape(t["cards"][kind])}</p>{to_html(body)}</div>')
            out += ["", f"<div data-card=\"{len(cards) - 1}\"></div>", ""]
            kind = ""
        else:
            (buf if kind else out).append(line)
    if kind:
        raise ValueError(say(f"本文{start}行目の :::{kind} が閉じていません", f":::{kind} on line {start} of the text is never closed"))
    page = to_html("\n".join(out))
    return re.sub(r'<div data-card="(\d+)"></div>', lambda m: cards[int(m[1])], page)
