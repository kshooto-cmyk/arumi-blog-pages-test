"""いま公開しているもの（main）と手元の、作った結果どうしを比べる。消えるURLに、公開する前に気づくため。"""

from __future__ import annotations

import io
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from urllib.parse import unquote

from .config import BlogError, load_config
from .output import build
from .say import say

QUIET = {"_redirects", "_headers", ".htaccess", ".assetsignore", ".nojekyll", "search.json", "sitemap.xml", "feed.xml", "feed/index.html", "feed/.htaccess", "robots.txt"}
SHOWN = 20


def git(root: Path, *args: str) -> bytes:
    try:
        return subprocess.run(["git", "-C", str(root), *args], capture_output=True, check=True).stdout
    except FileNotFoundError:
        raise BlogError([say("git が入っていないので、比べられません", "git is not installed, so there is nothing to compare with")]) from None


def base_of(root: Path, asked: str) -> str:
    for name in [asked] if asked else ["origin/main", "main"]:
        try:
            return git(root, "rev-parse", "--verify", "--quiet", "--end-of-options", name + "^{commit}").decode().strip()
        except subprocess.CalledProcessError:
            pass
    raise BlogError([say(f"比べる相手（{asked or 'main'}）が、git の記録にありません", f"There is no {asked or 'main'} in the git history to compare with")])


def files_in(site: Path) -> dict[str, bytes]:
    """CSS と JS の名前に付けた印は、外して比べる（デザインを直しただけで、全部のページが変わったと出さない）。"""
    mark = r"\.[0-9a-f]{12}(?=\.(?:css|js)%s)"
    files = {f.relative_to(site).as_posix(): f.read_bytes() for f in site.rglob("*") if f.is_file()}
    files = {n: data for n, data in files.items() if (plain := re.sub(mark % "$", "", n)) == n or plain not in files}
    return {n: re.sub((mark % "[\"']").encode(), b"", data) if n.endswith(".html") else data for n, data in files.items()}


def changes(root: Path, asked: str = "") -> str:
    base = base_of(root, asked)
    cfg = load_config(root)
    with tempfile.TemporaryDirectory() as tmp:
        old = Path(tmp) / "old"
        zipfile.ZipFile(io.BytesIO(git(root, "archive", "--format=zip", base))).extractall(old)
        if not (old / "blog.py").is_file():
            raise BlogError([say(f"比べる相手（{asked or 'main'}）に、まだブログがありません", f"There is no blog in {asked or 'main'} yet")])
        # 前のものは、前の仕組みで作る。仕組みを新しくしたときの違いも、これでわかる
        made = subprocess.run([sys.executable, "blog.py", "build"], cwd=old, capture_output=True, text=True, encoding="utf-8", env={**os.environ, "PYTHONUTF8": "1"})
        if made.returncode:
            raise BlogError([say("比べる相手を作れませんでした：", "Could not build the version to compare with: ") + made.stderr.strip()[-1000:]])
        build(cfg, Path(tmp) / "new")
        before, after = files_in(old / "dist"), files_in(Path(tmp) / "new")

    moved = {unquote(k).strip("/") for k in cfg.redirects}
    url = lambda name: cfg.base + "/" + re.sub(r"(^|/)index\.html$", r"\1", name)
    gone = [url(n) for n in before if n not in after and n not in QUIET and n not in moved]
    new = [url(n) for n in after if n not in before and n not in QUIET]
    differ = [url(n) for n in after if n in before and n not in QUIET and before[n] != after[n]]
    lines = [say(f"公開中のもの（{asked or 'main'} の {base[:7]}）との違い：", f"Compared with {asked or 'main'} ({base[:7]}):")]
    for title, urls in ((say("増えるURL", "New URLs"), new), (say("中身が変わるURL", "URLs with changed content"), differ), (say("消えるURL", "URLs that disappear"), gone)):
        lines.append(f"{title}: {len(urls)}")
        lines += [f"  {u}" for u in sorted(urls)[:SHOWN]]
        if len(urls) > SHOWN:
            lines.append(say(f"  ほか{len(urls) - SHOWN}件", f"  and {len(urls) - SHOWN} more"))
    if gone:
        lines.append(say("消えるURLを開いた人には、ページがないと出ます。移したものなら、blog.yaml の redirects に前のURLを書いてください",
                         "Visitors to a URL that disappears will get \"page not found\". If it moved, add the old URL to redirects in blog.yaml"))
    return "\n".join(lines)
