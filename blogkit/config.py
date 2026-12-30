"""blog.yaml を読んで確かめる。"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit
from zoneinfo import ZoneInfo

import yaml

from .safety import site_path
from .say import say, use_blog


class BlogError(Exception):
    """直してほしいことの一覧。1つ見つけて止まるのではなく、まとめて伝える。"""

    def __init__(self, problems: list[str]):
        super().__init__("\n".join(problems))
        self.problems = problems


class _Loader(yaml.BaseLoader):
    """同じ項目が2回あれば止まる（ふつうは黙って後のほうが使われ、draft: true が消えることがある）。"""

    def construct_mapping(self, node, deep=False):
        seen = set()
        for key, _ in node.value:
            if not isinstance(key.value, str):
                continue
            if key.value in seen:
                raise ValueError(say(f"「{key.value}」が2回あります（{key.start_mark.line + 1}行目）。1つにしてください", f"\"{key.value}\" is written twice (line {key.start_mark.line + 1}). Keep only one"))
            seen.add(key.value)
        return super().construct_mapping(node, deep)


def read_yaml(text: str) -> dict:
    """値を全部文字のまま読む（YAMLが no を False に、時刻を数に変えるのを防ぐ）。"""
    data = yaml.load(text, Loader=_Loader)
    if data in (None, ""):
        return {}
    if not isinstance(data, dict):
        raise ValueError(say("「項目: 値」の形になっていません", "not in the form \"key: value\""))
    return data


@dataclass
class Config:
    root: Path
    name: str
    tagline: str
    origin: str          # https://example.net
    base: str            # 下の階層で公開するときの /repo。ふつうは空
    language: str
    tz: ZoneInfo
    author: dict
    categories: dict[str, dict]
    per_page: int
    accent: str
    image: str
    disclosure: str
    affiliate_domains: list[str]
    markers: list[str]
    embeds: list[str]
    redirects: dict[str, str]
    t: dict              # 画面の文言

    def href(self, path: str) -> str:
        """サイト内のパス（/slug/）を、リンクに書ける形にする。"""
        return quote(self.base + path, safe="/#?=&%:")

    def absolute(self, path: str) -> str:
        return path if re.match(r"https?://", path) else self.origin + self.href(path)


COLOR = re.compile(r"#[0-9a-fA-F]{6}")
TEXTS = {"name", "tagline", "url", "language", "timezone", "posts_per_page", "accent", "image"}
GROUPS = {"author": {"name", "type", "bio", "url"}, "affiliate": {"disclosure", "domains"}}
KEYS = TEXTS | GROUPS.keys() | {"categories", "markers", "embeds", "redirects"}
MARKERS = ["【要記入", "【要確認", "【写真", "【画像", "[FILL IN", "[CONFIRM", "[PHOTO", "[IMAGE", "TODO:", "FIXME:"]


def _place(url: str) -> tuple[str, int]:
    """同じサイトかを比べるための、ドメインと番号。http と https の違いは同じとみなす。"""
    parts = urlsplit(url)
    host = (parts.hostname or "").rstrip(".")
    try:
        host = host.encode("idna").decode()
    except UnicodeError:
        pass
    port = parts.port or 443
    return host, 443 if port == 80 else port


def own_path(target: str, site: str) -> str:
    """自分のサイトを https:// から書いたURLを、サイト内のパスに直す。ほかのサイトと、初めからパスのものはそのまま返す。"""
    if not re.match(r"https?://", target) or _place(target) != _place(site):
        return target
    base = urlsplit(site).path.rstrip("/")
    path = re.sub(r"^https?://[^/?#]*", "", target)
    if not (re.split(r"[?#]", path)[0] + "/").startswith(base + "/"):
        return target                       # 同じドメインの、別のフォルダにあるサイト
    path = path[len(base):]
    return path if path.startswith("/") else "/" + path


def load_config(root: Path, preview_url: str = "") -> Config:
    use_blog(root)
    problems: list[str] = []
    try:
        raw = read_yaml((root / "blog.yaml").read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise BlogError([say("blog.yaml がありません", "blog.yaml is missing")])
    except (yaml.YAMLError, ValueError) as err:
        raise BlogError([say(f"blog.yaml を読めません：{err}", f"Could not read blog.yaml: {err}")])

    problems += [say(f"blog.yaml に知らない項目「{k}」があります（使えるのは {'・'.join(sorted(KEYS))}）", f"blog.yaml has an unknown setting \"{k}\" (available: {', '.join(sorted(KEYS))})") for k in raw.keys() - KEYS]
    wrong = [k for k in TEXTS if not isinstance(raw.get(k, ""), str)]
    wrong += [say(f"{g} の {k}", f"{g}.{k}") for g, keys in GROUPS.items() if isinstance(raw.get(g), dict) for k in keys - {"domains"} if not isinstance(raw[g].get(k, ""), str)]
    if wrong:                               # 形が違うまま先に進むと、ほかの検査が正しく動かない
        raise BlogError([*problems, *(say(f"blog.yaml の {k} には、文字を1つだけ書いてください", f"{k} in blog.yaml must be a single piece of text") for k in sorted(wrong))])

    def words(value: object, label: str) -> list[str]:
        """文字のリスト。1つだけの文字や空欄は、書きまちがいとして知らせる（黙って空にすると、検査が効かなくなる）。"""
        if not isinstance(value, list) or not all(isinstance(x, str) and x.strip() for x in value):
            problems.append(say(f'blog.yaml の {label} は ["…", "…"] の形にしてください（なければ []）', f'{label} in blog.yaml must look like ["…", "…"] (or [] for none)'))
            return []
        return value

    def section(key: str, kind: type):
        value = raw.get(key) or kind()
        if not isinstance(value, kind):
            problems.append(say(f"blog.yaml の {key} の書き方が違います", f"{key} in blog.yaml is not written correctly"))
            return kind()
        return value

    name = str(raw.get("name", "")).strip()
    if not name:
        problems.append(say("blog.yaml の name（ブログの名前）が空です", "name (the name of the blog) in blog.yaml is empty"))

    url = (preview_url or str(raw.get("url", ""))).strip().rstrip("/")
    try:
        parts = urlsplit(url)
        parts.port                          # 数でない番号は、ここで ValueError になる
    except ValueError:
        parts = urlsplit("")
    if parts.scheme not in ("http", "https") or not parts.netloc or parts.query or parts.fragment:
        problems.append(say("blog.yaml の url は https:// から始まる公開先のURLにしてください", "url in blog.yaml must be the address of the published blog, starting with https://"))
    elif not preview_url and parts.hostname in ("example.com", "www.example.com"):
        problems.append(say("blog.yaml の url が見本（example.com）のままです。公開するURLに変えてください", "url in blog.yaml is still the placeholder (example.com). Change it to the address you will publish to"))

    try:
        tz = ZoneInfo(raw.get("timezone") or "UTC")
    except Exception:
        problems.append(say(f"blog.yaml の timezone「{raw.get('timezone')}」がわかりません（例 Asia/Tokyo）", f"timezone \"{raw.get('timezone')}\" in blog.yaml is unknown (example: America/New_York)"))
        tz = ZoneInfo("UTC")

    language = str(raw.get("language") or "ja")
    if not re.fullmatch(r"[A-Za-z0-9-]+", language):
        raise BlogError([*problems, say("blog.yaml の language は ja や en の形にしてください", "language in blog.yaml must look like en or ja")])
    strings = root / "theme" / f"strings.{language}.yaml"
    t = {}
    if strings.exists():
        try:
            t = read_yaml(strings.read_text(encoding="utf-8"))
        except (yaml.YAMLError, ValueError) as err:
            problems.append(say(f"theme/{strings.name} を読めません：{err}", f"Could not read theme/{strings.name}: {err}"))
    else:
        problems.append(say(f"theme/strings.{language}.yaml がありません（strings.en.yaml を写して訳してください）", f"theme/strings.{language}.yaml is missing (copy strings.en.yaml and translate it)"))

    accent = raw.get("accent") or "#1f5fbf"
    categories: dict[str, dict] = {}
    for slug, value in section("categories", dict).items():
        value = value if isinstance(value, dict) else {}
        wrong = [k for k in ("name", "description", "color") if not isinstance(value.get(k, ""), str)]
        if wrong:
            problems.append(say(f"カテゴリー「{slug}」の {'・'.join(wrong)} には、文字を1つだけ書いてください", f"{', '.join(wrong)} of category \"{slug}\" must be a single piece of text"))
            continue
        color = value.get("color") or accent
        if not re.fullmatch(r"[\w-]+", slug) or not value.get("name"):
            problems.append(say(f"blog.yaml のカテゴリー「{slug}」には、URLに使える名前と name が要ります", f"Category \"{slug}\" in blog.yaml needs a key that works in a URL, and a name"))
        if not COLOR.fullmatch(color):
            problems.append(say(f"カテゴリー「{slug}」の color は #1f5fbf の形にしてください", f"color of category \"{slug}\" must look like #1f5fbf"))
        categories[slug] = {"slug": slug, "name": value.get("name", ""), "description": value.get("description", ""), "color": color}
    if not section("categories", dict):
        problems.append(say("blog.yaml の categories に、1つ以上のカテゴリーを書いてください", "categories in blog.yaml needs at least one category"))
    if not COLOR.fullmatch(accent):
        problems.append(say("blog.yaml の accent は #1f5fbf の形にしてください", "accent in blog.yaml must look like #1f5fbf"))

    per_page = str(raw.get("posts_per_page") or "10")
    if not per_page.isdigit() or int(per_page) < 1:
        problems.append(say("blog.yaml の posts_per_page は1以上の数にしてください", "posts_per_page in blog.yaml must be a number, 1 or more"))
        per_page = "10"

    redirects: dict[str, str] = {}
    site = str(raw.get("url", "")).strip()
    for old, new in section("redirects", dict).items():
        try:
            new = own_path(str(new), site)
            plain = site_path(old)
            if re.search(r"[\s*?#\"<>]", plain) or re.search(r"[\s*\"<>\\]", new) or plain == "/":
                raise ValueError
            if not re.match(r"https?://[^/]", new):
                site_path(re.split(r"[?#]", new)[0])
        except ValueError:
            problems.append(say(f"転送「{old}: {new}」は /前のURL/: /新しいURL/ の形にしてください（* や ? や .. は使えません）", f"The redirect \"{old}: {new}\" must look like /old-url/: /new-url/ (*, ? and .. are not allowed)"))
            continue
        if plain.rstrip("/") in {k.rstrip("/") for k in redirects}:
            problems.append(say(f"転送元 {old} が2回あります", f"There are two redirects from {old}"))
        if unquote(new).rstrip("/") == plain.rstrip("/"):
            problems.append(say(f"転送 {old} は、行き先と同じURLです。末尾の / の違いだけなら公開先が自動で送るので、この行を消してください", f"The redirect from {old} goes to the same URL. If only the final / differs, the host handles it for you, so remove this line"))
            continue
        redirects[plain] = new

    affiliate = section("affiliate", dict)
    author = section("author", dict)
    domains = words(affiliate.get("domains", []), say("affiliate の domains", "affiliate.domains"))
    markers = words(raw.get("markers", MARKERS), "markers")
    embeds = words(raw.get("embeds", []), "embeds")
    # 設定を全部読み終えてから判定する。この下で新しく読まない
    if problems:
        raise BlogError(problems)
    return Config(
        root=root, name=name, tagline=raw.get("tagline", ""), origin=f"{parts.scheme}://{parts.netloc}", base=parts.path,
        language=language, tz=tz,
        author={"name": author.get("name") or name, "type": author.get("type") or "Person", "bio": author.get("bio", ""), "url": author.get("url", "")},
        categories=categories, per_page=int(per_page), accent=accent, image=raw.get("image", ""),
        disclosure=affiliate.get("disclosure", ""), affiliate_domains=[d.lower() for d in domains],
        markers=markers, embeds=[d.lower() for d in embeds], redirects=redirects, t=t)
