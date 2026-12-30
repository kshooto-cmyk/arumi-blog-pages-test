#!/usr/bin/env python3
"""ブログを作る・見る・記事を足す。 / Build, look at, and add to the blog.

    python blog.py new my-post --title "題名"   下書きを1本足す / add a draft post
    python blog.py preview                      下書きも入れて作り、手元で見る（preview/） / build with drafts and look at it locally
    python blog.py changes                      公開中（main）と比べて、増える・変わる・消えるURLを見る / compare with what is live (main)
    python blog.py build                        公開する形を作る（dist/）。問題があれば作らずに止まる / build for publishing; stops if anything is wrong
"""

from __future__ import annotations

import argparse
import datetime as dt
import functools
import http.server
import json
import sys
from pathlib import Path

from blogkit.changes import changes
from blogkit.config import BlogError, load_config
from blogkit.content import usable
from blogkit.output import build
from blogkit.say import say, use_blog

ROOT = Path(__file__).resolve().parent


class Handler(http.server.SimpleHTTPRequestHandler):
    """本番と同じように、ないページでは 404.html を出す。"""

    def send_error(self, code, message=None, explain=None):
        page = Path(self.directory) / "404.html"
        if code != 404 or not page.exists():
            return super().send_error(code, message, explain)
        body = page.read_bytes()
        self.send_response(404)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, *args):
        pass


def new(slug: str, title: str) -> None:
    cfg = load_config(ROOT)
    if not usable(slug):
        raise BlogError([say(f"「{slug}」はURL名に使えません。文字・数字・ハイフンだけにし、category・page・search・static・media・feed・4桁の年は避けてください", f"\"{slug}\" does not work in a URL. Use only letters, digits and hyphens, and avoid category, page, search, static, media, feed and 4-digit years")])
    folder = ROOT / "posts" / slug
    if folder.exists():
        raise BlogError([say(f"posts/{slug} はもうあります", f"posts/{slug} already exists")])
    folder.mkdir(parents=True)
    now = dt.datetime.now(cfg.tz)
    (folder / "index.md").write_text(
        f"---\ntitle: {json.dumps(title, ensure_ascii=False)}\ndate: {now:%Y-%m-%d %H:%M}\n"
        f"categories: [{next(iter(cfg.categories))}]\ndescription: \"\"\ndraft: true\n---\n\n", encoding="utf-8")
    print(say(f"posts/{slug}/index.md を作りました。書き終えたら draft の行を消すと、次の build から公開されます", f"Created posts/{slug}/index.md. When it is ready, delete the draft line and the next build will include it"))


def main() -> int:
    use_blog(ROOT)
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    n = sub.add_parser("new", help=say("下書きを1本足す", "add a draft post"))
    n.add_argument("slug")
    n.add_argument("--title", required=True)
    p = sub.add_parser("preview", help=say("下書きも入れて手元で見る", "look at the blog locally, drafts included"))
    p.add_argument("--port", type=int, default=8000)
    p.add_argument("--no-serve", action="store_true", help=say("作るだけで、サーバーは動かさない", "only build, do not start the server"))
    sub.add_parser("build", help=say("公開する形を作る", "build the site for publishing"))
    c = sub.add_parser("changes", help=say("公開中のものとの違いを見る", "show what differs from the live version"))
    c.add_argument("--from", dest="base", default="", help=say("比べる相手（省くと main）", "what to compare with (default: main)"))
    args = ap.parse_args()
    try:
        if args.cmd == "new":
            new(args.slug, args.title)
        elif args.cmd == "changes":
            print(changes(ROOT, args.base))
        elif args.cmd == "build":
            print(build(load_config(ROOT), ROOT / "dist"))
        else:
            local = f"http://localhost:{args.port}"
            print(build(load_config(ROOT, preview_url=local), ROOT / "preview", preview=True))
            if not args.no_serve:
                handler = functools.partial(Handler, directory=str(ROOT / "preview"))
                with http.server.ThreadingHTTPServer(("127.0.0.1", args.port), handler) as server:
                    print(say(f"{local}/ で見られます（Ctrl+C で終わる。直したら、もう一度 preview を動かす）", f"Open {local}/ (Ctrl+C to stop; run preview again after changes)"), flush=True)
                    server.serve_forever()
    except BlogError as err:
        print(say(f"止めました。直すところが{len(err.problems)}件あります。", f"Stopped. {len(err.problems)} thing(s) to fix."), *(f"- {x}" for x in err.problems), sep="\n", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
