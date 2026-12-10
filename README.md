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
├── app.py            # アプリ本体（URLごとの処理を書く）
├── init_db.py        # データベースを作るスクリプト
├── schema.sql        # テーブルの定義
├── requirements.txt  # 必要な Python ライブラリ
├── templates/        # HTML ファイル
│   ├── base.html     #   全ページ共通のレイアウト
│   ├── index.html    #   トップページ（落とし物一覧）
│   ├── item_form.html   # 落とし物の登録フォーム
│   ├── item_detail.html # 落とし物の詳細
│   └── 404.html      #   見つからないときのページ
└── static/
    └── css/
        └── style.css # デザイン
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

```bash
python app.py
```

ブラウザで http://127.0.0.1:5000 を開くと表示されます。止めるときはターミナルで `Ctrl + C`。

※ 2回目以降は「仮想環境を有効にする」→「python app.py」だけでOKです。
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

