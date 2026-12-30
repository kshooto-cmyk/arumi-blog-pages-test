"""dist/ を、レンタルサーバーのフォルダへ暗号化したFTP（FTPS）で送る。
Send dist/ to a folder on shared hosting over encrypted FTP (FTPS).

    python -m blogkit.ftp --dry-run    何を送って何を消すかだけ見る / only show what would be sent and deleted
    python -m blogkit.ftp              送る / send

環境変数 / Environment: BLOG_FTP_HOST / BLOG_FTP_USER / BLOG_FTP_PASSWORD（あれば BLOG_FTP_DIR に送り先のフォルダ / optional: the destination folder）

前に送った一覧（.blog-manifest.json）と比べて、変わったファイルだけを送り、なくなったものだけを消す。
自分が送っていないファイルには触らない。一覧がないのに空でないフォルダには、何も送らない。
Only changed files are sent, and only files sent before are deleted. Nothing is sent to a non-empty folder without the record (.blog-manifest.json).
"""

from __future__ import annotations

import argparse
import ftplib
import hashlib
import io
import json
import os
import re
import ssl
import sys
from pathlib import Path

from .say import listing, say, use_blog

DIST = Path(__file__).resolve().parent.parent / "dist"
MANIFEST = ".blog-manifest.json"
SKIP = {"_redirects", "_headers", ".assetsignore", ".nojekyll"}


class FTPS(ftplib.FTP_TLS):
    """データ用の接続でも、最初の接続の TLS を引き継ぐ（引き継ぎを求めるサーバーがあるため）。"""

    def ntransfercmd(self, cmd, rest=None):
        conn, size = ftplib.FTP.ntransfercmd(self, cmd, rest)
        if self._prot_p:
            conn = self.context.wrap_socket(conn, server_hostname=self.host, session=self.sock.session)
        return conn, size


def local_files(dist: Path) -> dict[str, str]:
    files = {f.relative_to(dist).as_posix(): f for f in sorted(dist.rglob("*")) if f.is_file()}
    return {name: hashlib.sha256(f.read_bytes()).hexdigest() for name, f in files.items() if name not in SKIP}


def plan(local: dict[str, str], remote: dict[str, str]) -> tuple[list[str], list[str]]:
    """送るもの（画像などが先、ページは後、トップは最後）と、消すもの。"""
    send = sorted((f for f, h in local.items() if remote.get(f) != h), key=lambda f: (f == "index.html", f.endswith(".html"), f))
    return send, sorted(set(remote) - set(local))


def names_in(ftp: ftplib.FTP, hidden: bool = False) -> set[str]:
    """いまのフォルダにあるものの名前。隠しファイルも出す「-a」が使えないサーバーでは、付けずに聞き直す（hidden のときは聞き直さない）。"""
    for args in (("-a",), ()):
        try:
            names = {n.rstrip("/").rsplit("/", 1)[-1] for n in ftp.nlst(*args)}
        except ftplib.error_perm as err:
            # 空のフォルダを「550 No files found」と返すサーバーがある。「550 No permission」などは空とみなさない
            if hidden or not args and not re.match(r"550 no files( found)?\W*$", str(err), re.I):
                raise
            continue
        if hidden and not any(n.startswith(".") for n in names):
            raise ftplib.error_perm(say("550 隠しファイルが一覧に出ないサーバー", "550 this server does not list hidden files"))
        if names or hidden:                 # 「-a」に何も返さないサーバーでは、付けずに聞き直す
            return names - {".", ".."}
    return set()


def checked(manifest: object) -> dict[str, str]:
    """送った記録が壊れていたり、フォルダの外を指していたりすれば、何もせずに止まる。"""
    ok = isinstance(manifest, dict) and all(
        isinstance(h, str) and not re.search(r"[\x00-\x1f\x7f\\]", f) and not {"", ".", ".."} & set(f.split("/")) for f, h in manifest.items())
    if not ok:
        raise SystemExit(say(f"サーバーにある送信の記録（{MANIFEST}）が正しくありません。何も送っていません。", f"The upload record on the server ({MANIFEST}) is not valid. Nothing was sent."))
    return manifest


def surely_gone(ftp: ftplib.FTP, name: str) -> bool:
    """消せなかったファイルが、もうないと確かめられたときだけ True。まだあるときも、一覧を見られず確かめられないときも False。"""
    home = ftp.pwd()
    try:
        *folders, last = name.split("/")
        for folder in folders:
            if folder not in names_in(ftp, hidden=folder.startswith(".")):
                return True
            ftp.cwd(folder)
        return last not in names_in(ftp, hidden=last.startswith("."))
    except ftplib.Error:
        return False
    finally:
        ftp.cwd(home)


def read_manifest(ftp: ftplib.FTP) -> dict[str, str]:
    buf = io.BytesIO()
    try:
        ftp.retrbinary(f"RETR {MANIFEST}", buf.write)
        return checked(json.loads(buf.getvalue()))
    except ValueError:
        return checked(None)
    except ftplib.error_perm as err:
        if not str(err).startswith("550"):
            raise
    if names_in(ftp) - {".ftpaccess", ".ftpquota"}:
        raise SystemExit(say("送り先が空ではなく、前に送った記録もありません。FTPアカウントの接続先を確かめてください。何も送っていません。", "The destination is not empty and has no record of an earlier upload. Check which folder the FTP account opens. Nothing was sent."))
    return {}


def upload(ftp: ftplib.FTP, name: str, data: bytes, made: set[str]) -> None:
    """別の名前で送ってから付け替える。途中で切れても、表示中のページは壊れない。"""
    parts = name.split("/")[:-1]
    for i in range(1, len(parts) + 1):
        folder = "/".join(parts[:i])
        if folder not in made:
            try:
                ftp.mkd(folder)
            except ftplib.error_perm:  # もうある
                pass
            made.add(folder)
    ftp.storbinary(f"STOR {name}.uploading", io.BytesIO(data))
    ftp.rename(f"{name}.uploading", name)


def deploy(ftp: ftplib.FTP, dist: Path, dry: bool = False, allow_mass_delete: bool = False) -> tuple[int, int]:
    local, remote = local_files(dist), read_manifest(ftp)
    if not {"index.html", "404.html"} <= local.keys():
        raise SystemExit(say("dist/ にサイトがありません。先に python blog.py build を動かしてください。何も送っていません。", "There is no site in dist/. Run python blog.py build first. Nothing was sent."))
    send, drop = plan(local, remote)
    print(say(f"送る {len(send)}、消す {len(drop)}（全部で {len(local)}）", f"{len(send)} to send, {len(drop)} to delete ({len(local)} in total)"))
    print(*(say(f"  送る {f}", f"  send {f}") for f in send), *(say(f"  消す {f}", f"  delete {f}") for f in drop), sep="\n")
    if dry or not (send or drop):
        return len(send), len(drop)
    if len(drop) > len(remote) / 2 and not allow_mass_delete:
        raise SystemExit(say("前に送ったファイルの半分より多くが消えます。間違いでなければ --allow-mass-delete を付けてください。何も送っていません。", "This would delete more than half of the files sent before. If that is right, add --allow-mass-delete. Nothing was sent."))
    # 先に、消す前と後の両方を記録しておく。途中で止まっても、次の回に続きから片付く
    made: set[str] = set()
    upload(ftp, MANIFEST, json.dumps({**{f: "" for f in local}, **{f: "" if f in send else h for f, h in remote.items()}}).encode(), made)
    for f in send:
        upload(ftp, f, (dist / f).read_bytes(), made)
    left = []
    for f in drop:
        try:
            ftp.delete(f)
        except ftplib.error_perm:   # 550 は「ない」と「消す権限がない」の両方で返る
            if not surely_gone(ftp, f):
                left.append(f)
    # 消せなかったものは記録に残し、次の回にもう一度消す
    upload(ftp, MANIFEST, json.dumps({**local, **{f: remote[f] for f in left}}).encode(), made)
    if left:
        raise SystemExit(say("消せなかったか、消えたと確かめられなかったファイルがあります。まだ公開されているかもしれないので、サーバーの管理画面で確かめてください：", "Some files could not be deleted, or could not be confirmed as deleted. They may still be public, so check them in your host's control panel: ") + listing(left))
    return len(send), len(drop)


def main() -> None:
    use_blog(DIST.parent)
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--allow-mass-delete", action="store_true")
    args = ap.parse_args()
    keys = ("BLOG_FTP_HOST", "BLOG_FTP_USER", "BLOG_FTP_PASSWORD")
    missing = [k for k in keys if not os.environ.get(k)]
    if missing:
        raise SystemExit(say("設定がありません：", "Missing settings: ") + listing(missing))
    host, user, password = (os.environ[k] for k in keys)
    context = ssl.create_default_context(cafile=os.environ.get("BLOG_FTP_CA") or None)
    context.maximum_version = ssl.TLSVersion.TLSv1_2  # 1.3 は、データ用の接続への引き継ぎがうまくいかないことがある
    with FTPS(host, timeout=60, context=context, encoding="utf-8") as ftp:
        ftp.login(user, password)
        ftp.prot_p()
        if os.environ.get("BLOG_FTP_DIR"):
            ftp.cwd(os.environ["BLOG_FTP_DIR"])
        deploy(ftp, DIST, args.dry_run, args.allow_mass_delete)
    print(say("終わりました", "Done"))


if __name__ == "__main__":
    sys.exit(main())
