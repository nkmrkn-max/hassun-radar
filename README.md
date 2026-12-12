# はっすんレーダー（仮称）

なにわ男子・大橋和也さんの情報を **公開情報から自動で集めて**、スマホで一覧できる非公式ファンツールです。
テレビ・ラジオ・雑誌の出演予定、ライブやチケットの受付・発売日時、公式YouTube、ニュース記事をまとめて表示し、
締切が近づくと LINE で知らせます。

- 費用：**0円**（GitHub と LINE の無料枠だけで動きます。サーバー契約は不要）
- 対象：大橋和也さん・なにわ男子（設定ファイルを追加すれば他のタレントにも対応できます）
- 開発・運用の状況、未実装の機能、費用が発生しうる点は [STATUS.md](STATUS.md) にまとめています

## しくみ

```
 ┌─ GitHub Actions（1時間ごとに自動実行・無料） ─────────────────┐
 │  collector/main.py   公式サイト・YouTube・Googleニュースから収集   │
 │     ↓ 重複排除・分類・重要度判定・締切抽出                        │
 │  docs/data/*.json    結果を保存（リポジトリにコミット）             │
 │  collector/notify_line.py  新着の重要情報・締切リマインドをLINEへ │
 └──────────────────────────────────────────────────────┘
          ↓
 GitHub Pages（無料）で docs/ を公開 → スマホでアプリとして使う（PWA）
```

申込状態（申込済み／見送り）や手動追加した情報は **スマホの中だけ** に保存されます。サーバーには送られません。

## 画面

| タブ | 内容 |
|---|---|
| 🆕 新着 | 集めた情報を新しい順に。重要・本人・チケット応募・公式のみ などで絞り込み、キーワード検索 |
| 📅 予定 | 今日以降の出演・掲載・公演を日付ごとに |
| ⏰ 締切 | 受付・発売・注文受付の日時が近い順。「未／申込済／見送り」を記録。SNSで見つけた情報の手動追加 |
| ⚙️ 状態 | 情報源ごとの取得状況、エラー、自動取得していない情報源とその理由 |

各カードには「公式／報道／未確認」の区別、情報元の名前とリンク、取得日時が付きます。

## はじめての設定（約30分）

> 以下の作業はすべて無料です。有料プランへの申し込みは不要です。

### 1. GitHub にリポジトリを作る
1. https://github.com でアカウントを作成（無料）
2. 右上「＋」→「New repository」→ 名前を `hassun-radar` などにして **Public** で作成
   - Private でも動きますが、GitHub Pages（画面の公開）は無料プランでは Public のみです
3. このフォルダの中身をアップロード（「uploading an existing file」からドラッグ＆ドロップでも可）

### 2. 画面を公開する（GitHub Pages）
1. リポジトリの「Settings」→「Pages」
2. 「Branch」を `main`、フォルダを `/docs` にして「Save」
3. 数分後に `https://ユーザー名.github.io/hassun-radar/` で開けるようになります
4. スマホのブラウザで開き、「ホーム画面に追加」するとアプリのように使えます

### 3. 自動収集を動かす（GitHub Actions）
1. 「Actions」タブ → 「I understand my workflows, go ahead and enable them」
2. 左の「collect」→「Run workflow」で一度手動実行
3. 緑のチェックが付けば成功。以後は1時間ごとに自動で動きます
4. （任意）「Settings」→「Secrets and variables」→「Actions」→「Variables」に
   `APP_URL` = 手順2のURL を登録すると、LINE通知にアプリのリンクが付きます

### 4. LINE 通知（任意）
1. https://developers.line.biz/ に LINE アカウントでログインし、プロバイダーを作成
2. 「Messaging API」チャネルを作成（LINE公式アカウントが無料の「コミュニケーションプラン」で作られます）
3. チャネル設定の「Messaging API設定」で **チャネルアクセストークン（長期）** を発行
4. 「チャネル基本設定」の一番下にある **あなたのユーザーID**（`U` から始まる文字列）を控える
5. 作った公式アカウントを自分のLINEで友だち追加
6. GitHub の「Settings」→「Secrets and variables」→「Actions」→「Secrets」に登録
   - `LINE_CHANNEL_ACCESS_TOKEN` … 手順3のトークン
   - `LINE_TO` … 手順4のユーザーID
7. 「Run workflow」で手動実行して確認（初回は過去分を送らず、次回以降の新着から通知します）

> トークンは他人に見せないでください。GitHub の Secrets に入れれば、画面にもログにも表示されません。

#### 通知の内容
- 🆕 新着の重要情報（重要度4以上：チケット・応募・観覧募集・主演決定など）
- ⏰ 受付締切・発売開始の **72時間前・24時間前・3時間前**
- 📺 毎朝、その日の出演・掲載予定のまとめ
- 無料プランの月200通を超えないよう、1回の送信にまとめ、1日6通・月180通で止まります

## 日々の運用
- 基本は何もしなくてOK。スマホでアプリを開くだけです
- 「状態」タブで赤い「エラー」が続いていたら、情報源のページ構造が変わった可能性があります（[STATUS.md](STATUS.md) の対処方法を参照）
- 通知の基準は `config/talents/ohashi.json` の `notify` で変えられます（GitHub上で編集→Commit）

## 自分のパソコンで動かす（開発者向け）
Python 3.11 以上があれば、追加インストールは不要です。

```bash
python -m collector.main
```

```bash
python -m collector.notify_line --dry-run
```

```bash
python -m unittest discover -s tests
```

```bash
python -m http.server -d docs 8000
```

最後のコマンドのあと http://localhost:8000 を開くと画面を確認できます。

## 他のタレントに広げるには
1. `config/talents/ohashi.json` をコピーして `config/talents/新しいID.json` を作る
2. 名前・キーワード・STARTO のアーティストコード（`https://starto.jp/s/p/artist/番号` の番号）・YouTubeのチャンネルIDを書き換える
3. `.github/workflows/collect.yml` の `python -m collector.main` に `--talent 新しいID` を付ける

情報源の種類は `collector/sources/` に1ファイルずつ追加でき、設定ファイルの `sources` で組み合わせます。
（現状は1タレント＝1つのデータ置き場です。複数を同時に表示するには `docs/data/` をタレント別に分ける改修が必要です）

## 注意事項
- 非公式ツールです。STARTO ENTERTAINMENT、番組・各社とは関係ありません
- 日時は文章から自動で読み取っています。**申し込み前に必ず情報元で確認してください**
- 情報の捏造はしません。取得できなかった情報は「取得できなかった」と表示します
- ファンクラブ会員ページ・ログインが必要なページには一切アクセスしません。ログイン情報も預かりません
- 相手のサーバーに負担をかけないよう、1時間に1回・同じサイトへは間隔を空けてアクセスします
