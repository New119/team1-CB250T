# 落とし物マッチングアプリ

## 開発テーマ

落とし物マッチングアプリ

## 使用言語

| 言語 | 担当 | 使う場所 | 役割 |
| --- | --- | --- | --- |
| HTML | フロントエンド | `templates/*.html` | 画面の骨組み（文字・フォーム・ボタン） |
| CSS | フロントエンド | `static/css/style.css` | 画面のデザイン（色・配置・大きさ） |
| Python | バックエンド | `app.py`, `init_db.py` | サーバーの処理（登録・検索・ログインなど） |
| SQL | バックエンド | `schema.sql`, `app.py` の中 | データベースの操作（保存・取り出し） |

### フレームワーク・ツール

| 名前 | 説明 |
| --- | --- |
| [Flask](https://flask.palletsprojects.com/) | Python で Web アプリを作るためのライブラリ（Python 3.10 以上） |
| Jinja2 | HTML の中で `{{ }}` や `{% %}` を使って Python の値を表示する仕組み（Flask に付属） |
| SQLite | データベース。Python に標準で入っているので追加インストール不要 |
| Git / GitHub | ソースコードの共有・issue での作業管理 |

## チームメンバー・役割

| メンバー | 役割 |
| --- | --- |
| 遠入 | 開発者 + PO |
| 井上 | 開発者 + SM |
| 前村 | 開発者 |
| 富永 | 開発者 |

## プロダクトゴール

- 落とし物をした人と拾った人をつなぐ。
- 落とし物の情報を簡単に共有・検索できる環境を提供する。
- 持ち主が落とし物を発見し、手元に戻せる可能性を高める。

↓

**学校全体の生徒・教職員が、落とし物を簡単に探し、持ち主の元へ直ぐ戻せる環境を実現する。**

## 機能（重要性順）

1. 落とし物の登録を出来る
2. 落とし物の一覧表示できる
3. 落とし物の詳細表示
4. 落とし物の検索できる
5. カテゴリー別検索
6. 通知機能
7. 問い合わせ
8. 返却状況管理
9. 本人確認（指定IDの登録）

## フォルダ構成

```
.
├── app.py                # アプリ本体（URLごとの処理を書く）
├── init_db.py            # データベースを作るスクリプト
├── schema.sql            # テーブルの定義
├── requirements.txt      # 必要な Python ライブラリ
├── templates/
│   ├── base.html         # 全ページ共通のレイアウト
│   ├── index.html        # 受け取る側の一覧・検索
│   ├── item_form.html    # 管理者用の登録フォーム
│   ├── item_detail.html  # 落とし物の詳細
│   ├── 404.html          # 見つからないときのページ
│   ├── wanted_form.html  # 「探している物」の登録（通知の条件）
│   ├── mypage.html       # マイページ（通知の一覧）
│   └── admin/
│       ├── login.html    # 管理者ログイン
│       ├── index.html    # 管理者用一覧
│       └── _delete_button.html # 削除ボタン
└── static/
    └── css/
        └── style.css     # デザイン
```

## 環境構築（最初の1回だけ）

1. リポジトリをクローンしてフォルダに入る

   ```bash
   git clone https://github.com/new119/team1-cb250t.git
   cd team1-cb250t
   ```

2. 仮想環境を作って有効にする

   Mac / Linux:

   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   ```

   Windows（PowerShell）:

   ```powershell
   python -m venv .venv
   .venv\Scripts\Activate.ps1
   ```

3. ライブラリをインストールする

   ```bash
   pip install -r requirements.txt
   ```

4. データベースを作る

   ```bash
   python init_db.py
   ```

## アプリの起動

管理者ログインを使う場合は、起動前に環境変数を設定してください。パスワードや秘密鍵はソースコードや GitHub に書き込まないでください。

まず、秘密鍵を1回生成します。

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

表示された値を控え、次のように設定します（値は自分で決めたもの・生成したものに置き換えてください）。

Windows（PowerShell）:

```powershell
$env:ADMIN_PASSWORD = "管理者用のパスワード"
$env:SECRET_KEY = "生成した秘密鍵"
python app.py
```

Mac / Linux:

```bash
export ADMIN_PASSWORD="管理者用のパスワード"
export SECRET_KEY="生成した秘密鍵"
python app.py
```

- `ADMIN_PASSWORD`：管理者ログイン画面で使うパスワードです。アプリ起動時に読み込まれます。
- `SECRET_KEY`：ログイン状態を保持するセッションCookieの署名に使います。同じ値を継続して使ってください。
- `SECRET_KEY` が未設定の場合、起動時に一時的な秘密鍵を自動生成します。その場合、アプリを再起動するとログイン状態は無効になります。
- `ADMIN_PASSWORD` が未設定の場合、管理者ログインはできません。

ブラウザで http://127.0.0.1:5000 を開くと表示されます。止めるときはターミナルで `Ctrl + C`。

受け取る側は一覧・詳細・検索をログインなしで利用できます。管理者は画面下部の「管理者の方はこちら」からログインしてください。登録画面は `/admin/items/new`、管理画面は `/admin` で、どちらも管理者ログインが必要です。

### 利用者のログイン（PBI-09）

- 利用者は **学籍番号** とパスワードで新規登録（`/register`）・ログイン（`/login`）します。学籍番号は半角数字（桁数は `app.py` の `USER_ID_PATTERN` で変更）で、同じ番号は登録できません。
- パスワードはハッシュ化して保存し、元のパスワードは保存しません。学籍番号はほかの利用者には公開しません。
- 一覧・詳細・検索はログインなしで使えます。「探している物」の登録・マイページ・問い合わせの送信はログインが必要です。
- ログイン中は利用者ごとの情報で本人を見分けるので、別の端末からログインしても同じ通知・問い合わせが見られます。ログイン前にこのブラウザで登録した「探している物」や問い合わせは、新規登録したときにアカウントへ引き継がれます。
- 管理者ログイン（`ADMIN_PASSWORD`）は利用者のログインとは別の仕組みです。

問い合わせは `POST /items/<id>/inquiry` に `message` を送って作成し、`POST /inquiries/<inquiry_id>/reply` で返信します。本文は 2,000 文字以内です。問い合わせ本人は PBI-06 と共通のブラウザー Cookie `owner_token` で識別し、データベースには SHA-256 ハッシュのみを保存します。管理者は登録者側として全スレッドを確認できます。

問い合わせ・返信時の通知は専用テーブル `inquiry_notifications` に保存します。PBI-06 の「探している物」通知テーブル `notifications` とは分けてあり、既存の通知機能には影響しません。通知はアプリ内通知で、メール送信は行いません。問い合わせテーブルは既存DBにも自動作成するため、この機能の追加時に `python init_db.py` を再実行する必要はありません。

返却状況は `POST /items/<id>/status` で更新します。選択できる値は `保管中` と `返却済み` です。落とし物の登録時に、登録ブラウザーの Cookie `owner_token` をハッシュ化して記録し、そのブラウザーだけが状態を変更できます。更新時に `返却済み` へ変わった場合は、該当する問い合わせスレッドの問い合わせ本人へアプリ内通知を保存します。同じ状態への再送信では通知を重複作成しません。

既存データベースには `registrant_token_hash` 列を自動追加します。過去に登録され所有者情報がない落とし物に限り、管理者ログイン中のユーザーが状態を変更できます。既存の `notifications` テーブルとは別に、問い合わせ通知は `inquiry_notifications` に保存します。

※ 2回目以降は「仮想環境を有効にする」→「環境変数を設定する」→「python app.py」の順で起動します。
※ `schema.sql` を変更したら `python init_db.py` を再実行してください（データは消えます）。

## 開発の進め方

1. GitHub の issue（`frontend` / `backend` ラベル）から担当を選び、Assignees に自分を設定する
2. main から自分のブランチを作る

   ```bash
   git checkout main
   git pull
   git checkout -b feature/10-register-front
   ```

3. 実装して動作確認したら、コミットしてプッシュする
4. プルリクエストを作り、本文に `closes #10` のように issue 番号を書く
5. 他のメンバーに確認してもらってからマージする

> 💡 **答え合わせ用ブランチ**：全機能を実装した見本が `claude/relaxed-mayer-qpgi64` ブランチにあります。
> まずは自分で書いてみて、行き詰まったときや完成後の比較に使ってください（このブランチは main にマージしません）。
