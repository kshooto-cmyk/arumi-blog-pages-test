# このブログで作業するAIへ

このブログは [arumi-blog](https://github.com/kshooto-cmyk/arumi-blog) で作った。前のAIとの会話は引き継がれない。知っておくことは、このファイルと `blogkit/guide/` に全部ある。

始める前に、頼まれたことに合う手順書を読む：

- 記事を書く・直す：`blogkit/guide/writing.md`
- 見た目や設定を変える：`blogkit/guide/customize.md`
- 公開する、公開先を変える：`blogkit/guide/hosting.md`
- 仕組みを新しくする、前の状態に戻す、控えを取る：`blogkit/guide/update-and-restore.md`（文中の「このスキル」は、上の arumi-blog のリポジトリ。`git clone` で手元に持ってくる）

守ること：

- 記事は `posts/<URL名>/index.md`、固定ページは `pages/`、設定は `blog.yaml`、見た目は `theme/` にある。`dist/` と `preview/` は毎回作り直されるので、手で直さない
- `blogkit/` と `blog.py` は、サイトごとに書き換えない（仕組みを新しくするときに消える）
- 初めに `python -m pip install -r requirements.txt` を動かす（Python 3.11 以上）。直したら `python blog.py build` を動かす。止まったら、出た指摘を全部直す。検査をゆるめて通さない
- `main` に入れると公開される。作業は別のブランチで行い、公開してよいかは運営者に確かめる
- 公開する前に `python blog.py changes` で、`main` との違いを見る。消えるURLがあれば、運営者に伝える
- 公開したものを前に戻すときは、`git revert` で打ち消す変更を作ってPRにする。`git reset` や強制の push で記録を消さない
- `static/` に入れたものは、使っていなくても全部公開される。下書きの画像は記事のフォルダに置く
- パスワードやAPIキーを、ファイルや記事に書かない。GitHub の Secrets に入れる
- 運営者がしていない体験、確かめていない数字や出典を書かない。わからないところは `【要確認：…】` と書いて残す（残っている間は公開が止まる）
- 公開した記事の中身を直したら、先頭の欄の `updated` に直した日時を書く
- 公開した記事のURLは変えない。変えるときは `blog.yaml` の `redirects` に前のURLを書く

## このブログの決まり

運営者と決めたこと（文体、呼び方、書かないことなど）は、会話の中だけに残さず、ここに書き足す。

- 文体は「です・ます」でそろえる。
