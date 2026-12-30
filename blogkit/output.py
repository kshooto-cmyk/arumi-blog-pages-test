"""読んだ記事から、サイトのファイル一式を書き出す。どのサーバーに置いても動くように、設定ファイルは全部入れる。"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import shutil
import tempfile
from email.utils import format_datetime
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit
from xml.sax.saxutils import escape

from bs4 import BeautifulSoup
from jinja2 import Environment, FileSystemLoader, StrictUndefined
from markupsafe import Markup
from PIL import Image, ImageOps

from .config import BlogError, Config
from .content import Entry, static_file, load, unfinished
from .safety import inside
from .say import say

FEED = "/feed.xml"


def _strip_png(data: bytes) -> bytes:
    """PNG から、撮影情報と文字の書き込みだけを抜く。絵と動きは、そのまま残る。"""
    out, at = [data[:8]], 8
    while at + 12 <= len(data):
        end = at + 12 + int.from_bytes(data[at:at + 4], "big")
        kind = data[at + 4:at + 8]
        if kind not in (b"eXIf", b"tEXt", b"zTXt", b"iTXt", b"tIME"):
            out.append(data[at:end])
        if kind == b"IEND":
            break
        at = end
    return b"".join(out)


def _strip_webp(data: bytes) -> bytes:
    """WebP から、絵と動きと色の情報だけを残す。"""
    out, at = [], 12
    while at + 8 <= len(data):
        size = int.from_bytes(data[at + 4:at + 8], "little")
        end = at + 8 + size + size % 2
        kind, chunk = data[at:at + 4], data[at:end]
        if kind == b"VP8X":
            chunk = chunk[:8] + bytes([chunk[8] & ~0x0C]) + chunk[9:]     # 「撮影情報あり」の印を消す
        if kind in (b"VP8X", b"VP8 ", b"VP8L", b"ALPH", b"ANIM", b"ANMF", b"ICCP"):
            out.append(chunk)
        at = end
    body = b"WEBP" + b"".join(out)
    return b"RIFF" + len(body).to_bytes(4, "little") + body


def copy_file(src: Path, dest: Path) -> None:
    """写す。写真に付いている撮影場所などの情報（EXIF・XMP・IPTC・書き込み）は、公開前に落とす。"""
    dest.parent.mkdir(parents=True, exist_ok=True)
    if src.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"):
        with Image.open(src) as im:
            turned = im.getexif().get(0x0112, 1) != 1
            moving = im.format in ("PNG", "WEBP") and getattr(im, "n_frames", 1) > 1
            if im.format in ("PNG", "WEBP") and (moving or not turned):
                dest.write_bytes((_strip_png if im.format == "PNG" else _strip_webp)(src.read_bytes()))
                return
            # スマホの写真には、2枚目の画像が入った JPEG（MPO）がある。公開するのは1枚目だけ
            tagged = len(im.getexif()) or im.format == "MPO" or any(k.lower() in ("xmp", "exif", "comment", "photoshop") for k in im.info)
            if tagged and im.format in ("JPEG", "MPO", "PNG", "WEBP"):
                fmt, icc = "JPEG" if im.format == "MPO" else im.format, im.info.get("icc_profile")
                clean = ImageOps.exif_transpose(im)
                clean.info = {}
                clean.save(dest, fmt, exif=b"", **({"icc_profile": icc} if icc else {}), **({} if fmt == "PNG" else {"quality": 90}))
                return
    shutil.copyfile(src, dest)


class Site:
    def __init__(self, cfg: Config, posts: list[Entry], pages: list[Entry], now: dt.datetime, preview: bool):
        self.cfg, self.posts, self.pages, self.now, self.preview = cfg, posts, pages, now, preview
        self.files: dict[str, str] = {}                       # サイト内のパス → 中身
        self.sitemap: list[tuple[str, dt.datetime | None]] = []
        self.env = Environment(loader=FileSystemLoader(cfg.root / "theme"), autoescape=True, undefined=StrictUndefined, trim_blocks=True, lstrip_blocks=True)
        self.env.filters.update(url=cfg.href, absolute=cfg.absolute, day=lambda d: d.strftime("%Y-%m-%d"))
        months = sorted({(p.date.year, p.date.month) for p in posts}, reverse=True)
        used = [c for c in cfg.categories.values() if any(c in p.categories for p in posts)]
        self.env.globals.update(
            site=cfg, t=cfg.t, all_posts=posts, menu=[p for p in pages if p.menu], all_categories=used, year=now.year, feed=FEED, preview=preview,
            count=lambda c: sum(c in p.categories for p in posts),
            months=[dict(year=y, month=f"{m:02d}", url=f"/{y}/{m:02d}/", count=sum((p.date.year, p.date.month) == (y, m) for p in posts)) for y, m in months])
        self.month_keys = months

    def add(self, url: str, template: str, title: str, *, description: str = "", index: bool = True,
            modified: dt.datetime | None = None, image: str = "", ld: dict | None = None, **data) -> None:
        name = url if url.endswith(".html") else url + "index.html"
        if name in self.files:
            raise BlogError([say(f"URL {url} が2つあります。記事か固定ページの名前を変えてください", f"Two pages have the URL {url}. Rename one of the posts or pages")])
        index = index and not self.preview
        image = image or self.cfg.image
        script = Markup(json.dumps(ld, ensure_ascii=False).replace("<", "\\u003c")) if ld else ""
        self.files[name] = self.env.get_template(template).render(
            url=url, title=title, description=description or self.cfg.tagline, index=index, image=image, ld=script, **data)
        if index:
            self.sitemap.append((url, modified))

    def list_pages(self) -> None:
        cfg, size = self.cfg, self.cfg.per_page

        def paged(root: str, posts: list[Entry], template: str, title: str, **data) -> None:
            last = max(1, -(-len(posts) // size))
            at = lambda n: root if n == 1 else f"{root}page/{n}/"
            for n in range(1, last + 1):
                self.add(at(n), template, title if n == 1 else f"{title} ({n}/{last})", posts=posts[(n - 1) * size:n * size], page=n, last=last,
                         older=at(n + 1) if n < last else "", newer=at(n - 1) if n > 1 else "",
                         modified=max((p.updated or p.date for p in posts), default=None), **data)

        paged("/", self.posts, "home.html", cfg.name)
        for c in cfg.categories.values():
            mine = [p for p in self.posts if c in p.categories]
            if mine:
                paged(f"/category/{c['slug']}/", mine, "list.html", c["name"], description=c["description"], color=c["color"])
        for y, m in self.month_keys:
            paged(f"/{y}/{m:02d}/", [p for p in self.posts if (p.date.year, p.date.month) == (y, m)], "list.html", f"{y}-{m:02d}", color=cfg.accent)

    def article_pages(self) -> None:
        cfg = self.cfg
        for i, p in enumerate(self.posts):
            newer = self.posts[i - 1] if i else None
            older = self.posts[i + 1] if i + 1 < len(self.posts) else None
            mine = {c["slug"] for c in p.categories}
            shared = lambda q: len(mine & {c["slug"] for c in q.categories})
            related = sorted((q for q in self.posts if q not in (p, newer, older) and shared(q)),
                             key=lambda q: (-shared(q), abs((q.date - p.date).total_seconds())))[:4]
            author = {"@type": cfg.author["type"], "name": cfg.author["name"]}
            if cfg.author["url"]:
                author["url"] = cfg.absolute(cfg.author["url"])
            ld = {"@context": "https://schema.org", "@type": "BlogPosting", "headline": p.title, "description": p.description,
                  "datePublished": p.date.isoformat(), "dateModified": (p.updated or p.date).isoformat(),
                  "mainEntityOfPage": cfg.absolute(p.url), "inLanguage": cfg.language, "author": author}
            if p.image or cfg.image:
                ld["image"] = cfg.absolute(p.image or cfg.image)
            self.add(p.url, "post.html", p.title, description=p.description, modified=p.updated or p.date, image=p.image, ld=ld,
                     post=p, body=Markup(p.body), newer=newer, older=older, related=related, color=p.categories[0]["color"] if p.categories else cfg.accent)
        for p in self.pages:
            # 広告の断り。テンプレートではなくここで足すと、前に作ったブログでも、仕組みを新しくするだけで出る
            notice = Markup('<p class="disclosure">{}</p>\n').format(cfg.disclosure) if p.sponsored and cfg.disclosure else Markup("")
            self.add(p.url, "page.html", p.title, description=p.description, index=p.index, image=p.image, post=p, body=notice + Markup(p.body))
        self.add("/search/", "search.html", cfg.t["search"], index=False)
        self.add("/404.html", "404.html", cfg.t["not_found"], index=False)

    def data_files(self) -> None:
        cfg, link = self.cfg, self.cfg.absolute
        self.files["/search.json"] = json.dumps(
            [{"title": p.title, "url": cfg.href(p.url), "date": f"{p.date:%Y-%m-%d}", "text": p.text} for p in self.posts], ensure_ascii=False, separators=(",", ":"))
        items = "".join(f"<item><title>{escape(p.title)}</title><link>{escape(link(p.url))}</link><guid>{escape(link(p.url))}</guid>"
                        f"<pubDate>{format_datetime(p.date)}</pubDate><description>{escape(p.description)}</description></item>" for p in self.posts[:20])
        self.files[FEED] = (f'<?xml version="1.0" encoding="UTF-8"?>\n<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom"><channel><title>{escape(cfg.name)}</title>'
                            f'<link>{escape(link("/"))}</link><description>{escape(cfg.tagline)}</description><language>{cfg.language}</language>'
                            f'<atom:link href="{escape(link(FEED))}" rel="self" type="application/rss+xml"/>{items}</channel></rss>\n')
        urls = "".join(f"<url><loc>{escape(link(u))}</loc>{f'<lastmod>{d.isoformat()}</lastmod>' if d else ''}</url>" for u, d in self.sitemap)
        self.files["/sitemap.xml"] = f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>\n'
        self.files["/robots.txt"] = "User-agent: *\nDisallow: /\n" if self.preview else f"User-agent: *\nAllow: /\nSitemap: {link('/sitemap.xml')}\n"

    def host_files(self) -> list[str]:
        """転送とヘッダー。Cloudflare・Netlify（_redirects・_headers）、Apache（.htaccess）、どちらもない所（転送用のページ）の3通りを出す。"""
        cfg, problems = self.cfg, []
        moves = {"/feed/": FEED, **cfg.redirects}
        cloud, apache = [], []
        for old, new in moves.items():
            old = unquote(old)
            bare = old.rstrip("/")
            is_file = "." in bare.rsplit("/", 1)[-1] and not old.endswith("/")
            stub = old if is_file else bare + "/index.html"
            if stub in self.files or not bare:
                problems.append(say(f"転送元 {old} は、いまあるページのURLと同じです", f"The redirect from {old} uses the URL of an existing page"))
                continue
            local = new.startswith("/")
            target = unquote(cfg.base + new) if local else new
            dest = quote(target, safe="/#?=&%:")
            for a in ([bare] if is_file else [bare, bare + "/"]):
                cloud.append(f"{cfg.href(a)} {dest} 301")
            pattern = re.escape(bare[1:]) + ("" if is_file else "/?")
            escaped = re.sub(r"([%$])", r"\\\1", dest)   # Apache では % と $ に別の意味がある
            apache.append(f'RewriteRule "^{pattern}$" "{escaped}" [R=301,NE,L]')
            if bare == "/feed" and new == FEED:
                # 転送が効かない公開先でも、RSSを読むアプリに中身が届くように、同じものを置く
                self.files[stub] = self.files[FEED]
                self.files["/feed/.htaccess"] = "ForceType 'application/rss+xml; charset=utf-8'\n"
            elif not is_file or stub.endswith((".html", ".htm")):
                self.files[stub] = (f'<!DOCTYPE html><html lang="{cfg.language}"><meta charset="utf-8"><meta name="robots" content="noindex"><title>{escape(cfg.name)}</title>'
                                    f'<link rel="canonical" href="{escape(cfg.absolute(new) if local else new)}"><meta http-equiv="refresh" content="0;url={escape(dest)}"><a href="{escape(dest)}">{escape(dest)}</a></html>\n')
        self.files["/_redirects"] = "\n".join(cloud) + "\n"
        self.files["/_headers"] = "/*\n  X-Content-Type-Options: nosniff\n  Referrer-Policy: strict-origin-when-cross-origin\n"
        self.files["/.htaccess"] = f"""# {say("blog.py が毎回作る。手で直さず、転送は blog.yaml に書く", "Rebuilt by blog.py every time. Do not edit; put redirects in blog.yaml")}
ErrorDocument 404 {cfg.href("/404.html")}
AddType application/rss+xml .xml
<IfModule mod_headers.c>
Header set X-Content-Type-Options "nosniff"
Header set Referrer-Policy "strict-origin-when-cross-origin"
<FilesMatch "\\.(html|json|xml|txt|css|js)$">
Header set Cache-Control "no-cache"
</FilesMatch>
</IfModule>
<Files ".blog-manifest.json">
Require all denied
</Files>
<IfModule mod_rewrite.c>
RewriteEngine On
{chr(10).join(apache)}
</IfModule>
"""
        self.files["/.assetsignore"] = ".htaccess\n.nojekyll\n.assetsignore\n"   # Cloudflare に送らないもの
        self.files["/.nojekyll"] = ""                                           # GitHub Pages に、そのまま配らせる
        return problems


def check_redirects(out: Path, cfg: Config) -> list[str]:
    """転送を最後までたどり、ぐるぐる回るものと、行き先のないものを見つける。

    自分のサイトを https:// から書いた行き先は、load_config がサイト内のパスに直してある。
    """
    key = lambda path: unquote(re.split(r"[?#]", path)[0]).removesuffix("/index.html").rstrip("/")
    moves = {key(k): v for k, v in {"/feed/": FEED, **cfg.redirects}.items()}
    problems = []
    for old, target in moves.items():
        seen = {old}
        while target.startswith("/") and key(target) in moves and key(target) not in seen:
            seen.add(key(target))
            target = moves[key(target)]
        if not target.startswith("/"):
            continue
        plain = unquote(re.split(r"[?#]", target)[0])
        if key(target) in seen:
            problems.append(say(f"転送 {old} が、ぐるぐる回って終わりません", f"The redirect from {old} goes round in a loop"))
        elif not (out / (plain + "index.html" if plain.endswith("/") else plain).lstrip("/")).is_file() and not (out / plain.lstrip("/") / "index.html").is_file():
            problems.append(say(f"転送 {old} の行き先 {target} がありません", f"The redirect from {old} goes to {target}, which does not exist"))
    return problems


# static/ に紛れていたら公開を止めるもの（鍵、控え、データベース、作業用のファイル）
PRIVATE = re.compile(r"\.(?:env|pem|key|p12|pfx|sql|sqlite3?|db|bak|old|log|psd|ai|xcf|swp|tmp|py|ya?ml)$|~$", re.I)


def shared_files(cfg: Config, made: dict[str, str]) -> tuple[dict[str, Path], list[str]]:
    """static/ と theme/ から、そのまま配るファイル。static/ は全部公開されるので、怪しいものがあれば知らせる。"""
    files, problems = {}, []
    for name in ("style.css", "site.js"):
        f = cfg.root / "theme" / name
        if f.is_symlink() or not f.is_file():
            problems.append(say(f"theme/{name} がないか、リンクになっています。ファイルそのものを置いてください", f"theme/{name} is missing or is a symlink. Put the file itself there"))
        else:
            files[name] = f
    static = cfg.root / "static"
    for f in sorted(static.rglob("*")) if static.exists() else ():
        name = f.relative_to(static).as_posix()
        if f.is_symlink():
            problems.append(say(f"static/{name} はリンクです。ファイルそのものを置いてください", f"static/{name} is a symlink. Put the file itself there"))
        elif not f.is_file() or f.name in (".DS_Store", ".gitkeep"):
            continue
        elif PRIVATE.search(f.name) or any(p.startswith(".") and p != ".well-known" for p in name.split("/")):
            problems.append(say(f"static/{name} は公開してはいけないファイルに見えます。static/ の中は全部公開されるので、別の場所に移してください", f"static/{name} looks like a file that should not be public. Everything in static/ is published, so move it elsewhere"))
        elif "/" + name in made or name in ("style.css", "site.js"):
            problems.append(say(f"static/{name} は、自動で作るファイルか theme/ のファイルと同じ名前です", f"static/{name} has the same name as a generated file or a file from theme/"))
        else:
            files[name] = f
    return files, problems


def mark_design(cfg: Config, shared: dict[str, Path], made: dict[str, str]) -> dict[str, Path]:
    """CSS と JS を、中身の印を付けた名前（style.<印>.css）でも置き、ページからはそちらを読ませる。

    1つずつ送る公開先では、送り終わるまで新しいファイルと古いページが混ざる。名前が同じだと、古いページが新しいデザインで表示されて崩れる。
    印の付いた古いファイルは、ページが全部入れ替わったあとに消える。元の名前も、ほかから読んでいるときのために残す。
    """
    marked, links = {}, {}
    for name, f in shared.items():
        if name.endswith((".css", ".js")):
            stem, kind = name.rsplit(".", 1)
            new = f"{stem}.{hashlib.sha256(f.read_bytes()).hexdigest()[:12]}.{kind}"
            marked[new] = f
            links[cfg.href("/" + name)] = cfg.href("/" + new)
    swap = lambda m: m[1] + links.get(m[2], m[2])
    for page, text in made.items():
        if page.endswith(".html"):
            made[page] = re.sub(r"""(<(?:link|script)\b[^>]*?\s(?:href|src)=["'])([^"']+)""", swap, text)
    return marked


def check_links(out: Path, cfg: Config, files: dict[str, str]) -> list[str]:
    """サイト内のリンクと画像が、全部開けるかを見る。"""
    moved = {unquote(k).rstrip("/") for k in ("/feed/", *cfg.redirects)}
    bad: dict[str, str] = {}
    ids: dict[str, set[str]] = {}
    pages = {n: BeautifulSoup(text, "html.parser") for n, text in files.items() if n.endswith(".html") and text != files.get(FEED)}
    for name, soup in pages.items():
        ids[name] = {x["id"] for x in soup.find_all(id=True)}
    for name, soup in pages.items():
        for tag, link in ((x, x[k]) for x in soup.find_all(["a", "img", "link", "script", "iframe", "source", "video", "audio"])
                          for k in ("href", "src", "poster") if x.get(k)):
            if link.startswith(cfg.origin + "/") and tag.name == "a":
                link = link[len(cfg.origin):]
            if link.startswith("#"):
                if link != "#" and unquote(link[1:]) not in ids[name]:
                    bad.setdefault(link, name)
                continue
            if not link.startswith("/") or link.startswith("//"):
                continue
            parts = urlsplit(link)
            path = unquote(parts.path)
            if cfg.base and not (path + "/").startswith(cfg.base + "/"):
                bad.setdefault(link, name)
                continue
            path = path[len(cfg.base):] or "/"
            file = path + "index.html" if path.endswith("/") else path
            if path.rstrip("/") in moved:
                continue
            if not (out / file.lstrip("/")).is_file():
                bad.setdefault(link, name)
            elif parts.fragment and file in ids and unquote(parts.fragment) not in ids[file]:
                bad.setdefault(link, name)
    return [say(f"{name.removesuffix('index.html')} にある「{link}」が開けません", f"{name.removesuffix('index.html')} links to \"{link}\", which does not open") for link, name in bad.items()]


def build(cfg: Config, dest: Path, preview: bool = False, now: dt.datetime | None = None) -> str:
    """dest に書き出す。問題があれば BlogError を出し、前に作ったものは残す。preview は、問題を知らせるだけで続ける。"""
    now = now or dt.datetime.now(cfg.tz)
    posts, pages, problems = load(cfg, now, preview)
    if not preview and not posts:
        problems.append(say("公開する記事が1本もありません", "There are no posts to publish"))
    if problems and not preview:
        raise BlogError(problems)
    site = Site(cfg, posts, pages, now, preview)
    site.list_pages()
    site.article_pages()
    site.data_files()
    problems += site.host_files()
    shared, more = shared_files(cfg, site.files)
    problems += more
    shared |= mark_design(cfg, shared, site.files)
    about = [cfg.name, cfg.tagline, cfg.disclosure, cfg.author["name"], cfg.author["bio"], *(c[k] for c in cfg.categories.values() for k in ("name", "description"))]
    problems += [say(f"blog.yaml：{x}", f"blog.yaml: {x}") for x in unfinished("\n".join(about), cfg)]
    if cfg.image and not re.match(r"https://", cfg.image) and not static_file(cfg, cfg.image):
        problems.append(say(f"blog.yaml の image「{cfg.image}」が static/ にありません", f"image \"{cfg.image}\" in blog.yaml is not in static/"))

    with tempfile.TemporaryDirectory(prefix=".build-", dir=cfg.root) as tmp:
        out = Path(tmp) / "site"
        out.mkdir()
        for name, f in shared.items():
            copy_file(f, inside(out, name))
        for entry in posts + pages:
            for where, src in entry.assets.items():
                copy_file(src, inside(out, where.lstrip("/")))
        for name, text in site.files.items():
            f = inside(out, name.lstrip("/"))
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(text, encoding="utf-8")
        problems += check_redirects(out, cfg) + check_links(out, cfg, site.files)
        if problems and not preview:
            raise BlogError(problems)
        if dest.exists():
            shutil.rmtree(dest)
        shutil.move(out, dest)

    done = say(f"記事{len(posts)}本、固定ページ{len(pages)}枚を {dest.name}/ に書き出しました", f"Wrote {len(posts)} post(s) and {len(pages)} page(s) to {dest.name}/")
    if problems:
        done += say("\n公開する前に直すところ：\n", "\nTo fix before publishing:\n") + "\n".join(f"- {p}" for p in problems)
    return done
