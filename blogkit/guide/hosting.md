# 公開する

どれも、GitHub の `main` に入ると公開される。`.github/workflows/deploy.yml` は、`--host` で選んだものが入っている。別の公開先に変えるときは、スキルの `assets/hosting/<公開先>/` から写し、`blog.yaml` の `url` を直す。

共通の準備：

1. GitHub にリポジトリを作って送る。初めは非公開がよい。下書きと、消した文の履歴も見えるため。**空のリポジトリに最初に送るブランチは `main` にする**（`git branch -M main` のあと `git push -u origin main`）。`BLOG_DEPLOY` がない間は、`main` に入れても公開されない。次からは別のブランチで直し、PRを出す。
   - `main` でないブランチを先に送ると、それが既定のブランチになり、`main` がないのでPRを作れない。そのときは利用者に、GitHub の Settings → General → Default branch の鉛筆のボタンで、名前を `main` に変えてもらう。手元では `git fetch origin` のあと、`origin/main` から新しいブランチを作って続ける。
2. 公開先ごとの Secrets を**利用者が**入れる。鍵は、チャットやファイルに貼らない。
   - 場所：GitHub でブログのリポジトリを開き、上の Settings → 左の Secrets and variables → Actions。直に開くなら `https://github.com/<持ち主>/<リポジトリ>/settings/secrets/actions`。利用者には、名前を入れたURLを渡す。
   - 入れ方：Secrets タブの「New repository secret」を押し、Name に下の公開先ごとの名前をそのまま、Secret に値を入れて「Add secret」。1つずつ入れる。入れた値は、あとから見られない。
   - 隣の Variables タブは、見えてもよい設定を入れる所。鍵はこちらに入れない。
3. **送り先を確かめる**：公開先のURLと、Cloudflare なら下の「名前を確かめる」、FTPS なら `--dry-run` の結果を利用者に見せ、公開してよいか了承を取る。
4. 了承のあとで、隣の Variables タブ（`https://github.com/<持ち主>/<リポジトリ>/settings/variables/actions`）の「New repository variable」で、`BLOG_DEPLOY` を `on` で作る。これがない間は、作れるかを確かめるだけで、何も公開しない。**`on` にすると、手で動かさなくても、次に `main` が変わったときか定時に公開される**ので、必ず最後にする。
5. Actions の「ブログを公開する / Publish the blog」を手で動かす。
6. 公開されたら、トップ・記事・検索・ないURL（404）・`/feed.xml`・`/sitemap.xml` を開いて確かめる。

先の日時にした記事のため、`BLOG_DEPLOY` が `on` の間は6時間ごとにも動く。非公開リポジトリでは、この実行も GitHub Actions の無料枠を使う。予約投稿を使わないなら、`deploy.yml` の `schedule` を消してよい。公開リポジトリで60日動きがないと、GitHub が定時の実行を止める。

## Cloudflare（おすすめ）

Workers の静的アセット（Workers Static Assets）として配る。Cloudflare Pages ではない。プログラムは動かさない。設定は `wrangler.jsonc`。

- **名前を確かめる**：`wrangler.jsonc` の `name` と同じ名前の Worker がアカウントにあると、**上書きされる**。初めて公開する前に、[Workers & Pages](https://dash.cloudflare.com/?to=/:account/workers-and-pages) の一覧にその名前がないことを利用者に見てもらう。あれば `name` を変える（作るときなら `--worker-name`）。
- Secrets：`CLOUDFLARE_ACCOUNT_ID` と `CLOUDFLARE_API_TOKEN`。トークンは、[Account API tokens](https://dash.cloudflare.com/?to=/:account/api-tokens) の Create Token で、Custom の一覧から「Edit Cloudflare Workers」を選んで作る。
   - 権限の画面には、Workers Scripts、Workers KV Storage、Workers Routes、Account Settings などが初めから入る。**権限は、足さずにそのままでよい。** ブログが使わないものも入っているが、Cloudflare の決まった組み合わせなので、そのままで公開できる。
   - 範囲は、使うアカウントだけにする。Workers Routes の範囲（ゾーン）は、独自ドメインを使うなら、そのドメインだけに絞る。`workers.dev` で出すなら使われない。
   - このトークンは同じアカウントのほかの Worker も変更できる。期限を付け、使わなくなったら消す。期限が切れると公開が止まるので、その前に作り直して Secrets を入れ替える。
   - 作ったあとの値は、1回しか表示されない。そのまま GitHub の Secrets に入れる。
- Account ID は [Workers & Pages](https://dash.cloudflare.com/?to=/:account/workers-and-pages) の Account Details にある。
- 独自ドメイン：ドメインを Cloudflare に入れたうえで、`wrangler.jsonc` の `routes` を有効にする。前のサイトが動いているドメインでは、この行を入れて送ると切り替わる。
- 独自ドメインなし：`https://<name>.<アカウントのサブドメイン>.workers.dev`。`<name>` は `wrangler.jsonc` の `name`。`blog.yaml` の `url` にも同じものを書く。
- 手元で本番と同じ動きを見る：`python blog.py build` のあと `npx wrangler@4.177.0 dev`。
- 上限：無料では1回に20,000ファイル、1ファイル25MiB、転送2,000件。`_redirects` は末尾の `/` の有無で2件ずつ使うので、転送は1,000件ほどまで。

出典：[静的アセット](https://developers.cloudflare.com/workers/static-assets/)、[GitHub Actions](https://developers.cloudflare.com/workers/ci-cd/external-cicd/github-actions/)、[トークンの権限](https://developers.cloudflare.com/fundamentals/api/reference/template/)、[上限](https://developers.cloudflare.com/workers/platform/limits/)

## レンタルサーバー（FTPS、実験的）

Apache（または `.htaccess` を読むサーバー）を想定。`dist/` の変わった分だけを送る。

- サーバーの管理画面で、**このブログのフォルダだけに届くFTPアカウント**を作る。サーバー全体に届くものは使わない。
- Secrets：`BLOG_FTP_HOST`・`BLOG_FTP_USER`・`BLOG_FTP_PASSWORD`。つないだ所と送り先が違うときだけ、Variables に `BLOG_FTP_DIR`。
- 初回は空のフォルダに送る。ファイルがあって前に送った記録がなければ、何も送らずに止まる。サーバーが初めから置く `index.html` は、中を見てから利用者が消す。
- `BLOG_DEPLOY` を `on` にする前に、手元で `python -m blogkit.ftp --dry-run` を動かすと、送るものと消すものが見られる（同じ名前の環境変数が要る）。
- 前に送ったファイルの半分より多くが消えるときも止まる。間違いでなければ、手元で `--allow-mass-delete` を付けて動かす。
- サーバーが削除を断ったか、消えたことを確かめられなかったら、失敗として終わり、そのファイルの名前を出す。まだ公開されているかもしれない。次に動いたときに、もう一度消す。

## GitHub Pages

- **GitHub Free では、公開リポジトリでしか使えない。** 下書き、元の写真（撮影場所の情報も残っている）、過去の変更も、誰でも見られるようになる。非公開で管理したいなら、Cloudflare などを選ぶ。
- `BLOG_DEPLOY` を `on` にする前に、Settings → Pages（`https://github.com/<持ち主>/<リポジトリ>/settings/pages`）の Source を「GitHub Actions」にする。Secrets は要らない。
- `https://名前.github.io/リポジトリ/` で出すときは、`blog.yaml` の `url` にリポジトリ名まで書く。リンクは自動でそろう。
- 転送の設定ができないので、転送用のページで代わりをする。PDFや画像のURLは転送できない。
- `/feed/` は中身はRSSのままだが、HTMLとして届く。読めないRSSリーダーがあるかもしれないので、登録には `/feed.xml` を案内する。
- リポジトリ名の付くURLでは、`robots.txt` と `static/.well-known/` がドメインの直下に来ないので、検索エンジンなどは見に来ない。サイトマップは Search Console に `/sitemap.xml` のURLを直に登録する。`.well-known` を使う確認が要るなら、独自ドメインにする。
- 独自ドメイン：Settings → Pages の Custom domain に先に入れて保存し、**そのあとで** DNS を設定する（逆にすると、他人にそのドメインを使われるおそれがある）。`CNAME` ファイルは要らない。`blog.yaml` の `url` も直す。独自ドメインでの公開は、まだ試していない。
- 前の版に戻すボタンはない。PRを「Revert」して公開し直す（`blogkit/guide/update-and-restore.md`）。
- 上限：公開するもの全部で1GB、通信は月100GBがめやす。ネット販売など、商売そのもののためのサイトには使えない。

出典：[独自ドメイン](https://docs.github.com/en/pages/configuring-a-custom-domain-for-your-github-pages-site/managing-a-custom-domain-for-your-github-pages-site)、[上限](https://docs.github.com/en/pages/getting-started-with-github-pages/github-pages-limits)

## そのほか

`dist/` の中身をそのまま置けば動く。`_redirects` と `_headers` を読む所（Netlify など）では転送も効く。読まない所では、GitHub Pages と同じく転送用のページが働く。

## 使っている部品を新しくする

`requirements.txt` の部品と、`deploy.yml` の Wrangler は、試した版に決めてある。月に1回、GitHub の Dependabot が部品の新しい版をPRで知らせる。PRの検査が通ったら、手元で `preview` を見てからマージする。Wrangler の版は `deploy.yml` を手で直す。
