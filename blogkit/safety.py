"""置いてよい場所と、本文に入れてよいHTMLを決める。ここに書いていないものは通さない。"""

from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import unquote, urlsplit

import nh3
from bs4 import BeautifulSoup

from .say import say

_CELL = {"colspan", "rowspan", "scope"}
_MEDIA = {"src", "width", "height", "controls", "loop", "muted", "poster", "preload", "playsinline"}
ATTRS = {
    "*": {"class", "id", "title", "lang", "dir", "role"},
    "a": {"href", "rel"}, "img": {"src", "alt", "width", "height", "loading"},
    "td": _CELL, "th": _CELL, "col": {"span"}, "colgroup": {"span"}, "ol": {"start", "reversed", "type"}, "li": {"value"},
    "div": {"tabindex"}, "details": {"open"}, "time": {"datetime"}, "blockquote": {"cite"}, "q": {"cite"},
    "video": _MEDIA, "audio": _MEDIA, "source": {"src", "type"},
    "iframe": {"src", "width", "height", "loading", "allow", "allowfullscreen"},
}
TAGS = set("""a abbr audio b blockquote br caption cite code col colgroup dd del details dfn div dl dt em figcaption figure h2 h3 h4 h5 h6 hr i
iframe img ins kbd li mark ol p picture pre q rp rt ruby s samp section small source span strong sub summary sup table tbody td tfoot th thead time tr u ul
var video wbr""".split())
SCHEMES = {"http", "https", "mailto", "tel"}
_URLS = {"href", "src", "poster", "cite"}
_CONTROL = re.compile(r"[\x00-\x1f\x7f\\]")


def site_path(path: str) -> str:
    """サイト内のパス（/ から始まる）を、読める文字に戻して確かめる。上のフォルダに出るものは ValueError。"""
    plain = unquote(path)
    parts = plain.split("/")
    if not plain.startswith("/") or _CONTROL.search(plain) or "%" in plain or any(p in (".", "..") for p in parts) or "" in parts[1:-1]:
        raise ValueError(say(f"「{path}」は使えないパスです", f"\"{path}\" is not a usable path"))
    return plain


def inside(root: Path, name: str) -> Path:
    """root の中のファイルの場所。リンクをたどった先も含めて、外に出るものは ValueError。"""
    path = (root / name).resolve()
    if _CONTROL.search(name) or not path.is_relative_to(root.resolve()) or path == root.resolve():
        raise ValueError(say(f"「{name}」は {root.name}/ の外を指しています", f"\"{name}\" points outside {root.name}/"))
    return path


def _embed_ok(src: str, embeds: list[str]) -> bool:
    """埋め込んでよい場所か。「\\」や「@」の読み方はブラウザと Python で違うので、決まった形に丸ごと合うものだけを通す。"""
    if re.fullmatch(r"/(?!/)[^\s\\\x00-\x1f\x7f]*", src):
        return True                         # static/ に自分で置いたページ
    m = re.fullmatch(r"https://([A-Za-z0-9.-]+)(?::443)?(?:[/?#][^\s\\\x00-\x1f\x7f]*)?", src)
    return bool(m) and m[1].lower() in embeds


def _url_ok(value: str) -> bool:
    if "\\" in value:
        return False
    try:
        scheme = urlsplit(re.sub(r"[\x00-\x20]+", "", value)).scheme
    except ValueError:
        return False
    return not scheme or scheme.lower() in SCHEMES


def inspect(soup: BeautifulSoup, embeds: list[str]) -> list[str]:
    """本文の中の、入れてはいけないもの。"""
    found: dict[str, None] = {}
    for tag in soup.find_all(True):
        if tag.name == "h1":
            continue                        # 別に、わかりやすく知らせる
        if tag.name not in TAGS:
            found[say(f"<{tag.name}> は本文に入れられません", f"<{tag.name}> is not allowed in the text")] = None
            continue
        for name, value in tag.attrs.items():
            value = " ".join(value) if isinstance(value, list) else str(value or "")
            if name not in ATTRS["*"] and name not in ATTRS.get(tag.name, ()) and not name.startswith("aria-"):
                found[say(f"<{tag.name}> の {name} は使えません", f"{name} is not allowed on <{tag.name}>")] = None
            elif name in _URLS and not _url_ok(value):
                found[say(f"<{tag.name}> の {name}「{value[:40]}」は使えないURLです", f"{name} on <{tag.name}> has a URL that is not allowed: {value[:40]}")] = None
        if tag.name == "iframe" and not _embed_ok(tag.get("src", ""), embeds):
            found[say(f"埋め込み「{tag.get('src', '')[:80]}」は、blog.yaml の embeds にない場所です", f"The embed {tag.get('src', '')[:80]} is not from a site listed under embeds in blog.yaml")] = None
    return list(found)


def clean(html: str, embeds: list[str]) -> str:
    """決めたもの以外を取り除く。inspect が見落としても、ここで落ちる。"""
    return nh3.clean(html, tags=TAGS, attributes=ATTRS, url_schemes=SCHEMES, link_rel=None, generic_attribute_prefixes={"aria-"},
                     attribute_filter=lambda tag, name, value: None if (tag, name) == ("iframe", "src") and not _embed_ok(value, embeds) else value)
