"""落とし物マッチングアプリ（Flask）

起動方法:
    python init_db.py   # 最初の1回だけ（データベースを作る）
    python app.py       # アプリを起動 → http://127.0.0.1:5000
"""
import hashlib
import os
import secrets
import sqlite3
import uuid
from functools import wraps

from flask import (Flask, abort, flash, redirect, render_template, request,
                   session, url_for)
from werkzeug.utils import secure_filename

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024  # 写真は 5MB まで
# SECRET_KEY は環境変数で指定する。未指定のローカル開発時は起動ごとに安全な値を生成する。
# 再起動後もログイン状態を維持したい場合は、同じ SECRET_KEY を設定する。
app.secret_key = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
)

DATABASE = "lost_and_found.db"
UPLOAD_FOLDER = os.path.join("static", "uploads")
ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "gif", "webp"}  # 許可する拡張子
CATEGORIES = ["財布", "スマホ・電子機器", "鍵", "文房具", "教科書・ノート",
              "衣類", "傘", "水筒", "カード・定期券", "その他"]
STATUSES = ["保管中", "返却済み"]  # 落とし物の状態（schema.sql の status と合わせる）

# 管理者パスワードはソースコードに書かず、環境変数から読み込む。
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")


def get_db():
    """データベースに接続する（結果を辞書のように扱えるようにする）"""
    conn = sqlite3.connect(DATABASE)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row
    return conn


def ensure_inquiry_tables(conn):
    """問い合わせ機能のテーブルを作成する（既存 DB にも安全に追加できる）"""
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS inquiries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            item_id INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
            access_token_hash TEXT NOT NULL UNIQUE,
            created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
        );

        CREATE TABLE IF NOT EXISTS inquiry_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            inquiry_id INTEGER NOT NULL REFERENCES inquiries(id) ON DELETE CASCADE,
            sender_role TEXT NOT NULL CHECK (sender_role IN ('registrant', 'inquirer')),
            message TEXT NOT NULL CHECK (length(message) BETWEEN 1 AND 2000),
            created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
        );

        CREATE TABLE IF NOT EXISTS notifications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            inquiry_id INTEGER NOT NULL REFERENCES inquiries(id) ON DELETE CASCADE,
            recipient_role TEXT NOT NULL CHECK (recipient_role IN ('registrant', 'inquirer')),
            message TEXT NOT NULL,
            is_read INTEGER NOT NULL DEFAULT 0 CHECK (is_read IN (0, 1)),
            created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
        );

        CREATE INDEX IF NOT EXISTS idx_inquiries_item_id ON inquiries(item_id);
        CREATE INDEX IF NOT EXISTS idx_inquiry_messages_inquiry_id
            ON inquiry_messages(inquiry_id, id);
        CREATE INDEX IF NOT EXISTS idx_notifications_recipient
            ON notifications(recipient_role, is_read, created_at);
        """
    )


def hash_inquiry_token(token):
    """問い合わせ本人を識別するトークンをハッシュ化する"""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def get_authorized_inquiry(conn, inquiry_id):
    """問い合わせと閲覧者の権限を確認する。権限がなければ (None, None)"""
    ensure_inquiry_tables(conn)
    inquiry = conn.execute(
        "SELECT * FROM inquiries WHERE id = ?", (inquiry_id,)
    ).fetchone()
    if inquiry is None:
        return None, None

    # 現在のアプリでは落とし物の登録者を管理者アカウントとして扱う。
    if session.get("is_admin"):
        return inquiry, "registrant"

    tokens = session.get("inquiry_tokens", {})
    token = tokens.get(str(inquiry_id)) if isinstance(tokens, dict) else None
    if isinstance(token, str) and secrets.compare_digest(
        hash_inquiry_token(token), inquiry["access_token_hash"]
    ):
        return inquiry, "inquirer"

    # 存在の有無も知らせないよう、呼び出し元で 404 にする。
    return None, None


def load_item_inquiries(conn, item_id):
    """ログイン中の管理者、または本人の問い合わせスレッドだけを返す"""
    ensure_inquiry_tables(conn)
    authorized = []

    if session.get("is_admin"):
        authorized = conn.execute(
            "SELECT * FROM inquiries WHERE item_id = ? ORDER BY id DESC",
            (item_id,),
        ).fetchall()
        viewer_role = "registrant"
    else:
        viewer_role = "inquirer"
        tokens = session.get("inquiry_tokens", {})
        if isinstance(tokens, dict):
            for raw_id, token in tokens.items():
                if not isinstance(token, str):
                    continue
                try:
                    inquiry_id = int(raw_id)
                except (TypeError, ValueError):
                    continue
                inquiry = conn.execute(
                    "SELECT * FROM inquiries WHERE id = ? AND item_id = ?",
                    (inquiry_id, item_id),
                ).fetchone()
                if inquiry and secrets.compare_digest(
                    hash_inquiry_token(token), inquiry["access_token_hash"]
                ):
                    authorized.append(inquiry)

    threads = []
    for inquiry in authorized:
        messages = conn.execute(
            """SELECT id, sender_role, message, created_at
               FROM inquiry_messages WHERE inquiry_id = ? ORDER BY id""",
            (inquiry["id"],),
        ).fetchall()
        notifications = conn.execute(
            """SELECT id, message, is_read, created_at
               FROM notifications
               WHERE inquiry_id = ? AND recipient_role = ?
               ORDER BY id DESC""",
            (inquiry["id"], viewer_role),
        ).fetchall()

        threads.append({
            "id": inquiry["id"],
            "created_at": inquiry["created_at"],
            "messages": [dict(message) for message in messages],
            "notifications": [dict(notification) for notification in notifications],
        })

        # 詳細ページを開いた閲覧者側の通知を既読にする。
        conn.execute(
            """UPDATE notifications SET is_read = 1
               WHERE inquiry_id = ? AND recipient_role = ? AND is_read = 0""",
            (inquiry["id"], viewer_role),
        )

    return threads


def admin_required(view):
    """管理者以外が管理機能へアクセスすることを防ぐデコレーター"""
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("is_admin"):
            flash("この操作は管理者のみ利用できます。ログインしてください。")
            return redirect(url_for("admin_login"))
        return view(*args, **kwargs)
    return wrapped


@app.route("/")
def index():
    """トップページ：キーワード・カテゴリー・状態で絞り込み、新しい落とし物から順に一覧を表示する

    例）/?q=財布&category=財布&status=保管中
    """
    # URL の ?q=...&category=...&status=... から検索条件を取得する
    keyword = request.args.get("q", "").strip()
    category = request.args.get("category", "")
    status = request.args.get("status", "")

    # 決められた値以外（空・存在しないカテゴリーなど）は「指定なし」として扱う
    if category not in CATEGORIES:
        category = ""
    if status not in STATUSES:
        status = ""

    # 指定された条件だけを WHERE に AND でつなげていく
    conditions = []
    params = []
    if keyword:
        # 名前・特徴・場所を部分一致で検索する
        conditions.append("(name LIKE ? OR description LIKE ? OR place LIKE ?)")
        search_keyword = f"%{keyword}%"
        params.extend([search_keyword, search_keyword, search_keyword])
    if category:
        conditions.append("category = ?")
        params.append(category)
    if status:
        conditions.append("status = ?")
        params.append(status)

    sql = "SELECT * FROM items"
    if conditions:
        sql += " WHERE " + " AND ".join(conditions)

    # 検索時も通常一覧時も、新しい登録が先になるようにする
    sql += " ORDER BY created_at DESC, id DESC"

    conn = get_db()
    try:
        # SQL の値は ? にバインドし、文字列連結による SQL インジェクションを防ぐ
        items = conn.execute(sql, params).fetchall()
    finally:
        conn.close()

    # 選択肢と選んだ値も渡しておくと、画面で選択中を表示できる
    return render_template(
        "index.html",
        items=items,
        keyword=keyword,
        categories=CATEGORIES,
        statuses=STATUSES,
        selected_category=category,
        selected_status=status,
    )


def get_item(item_id):
    """id を指定して落とし物を1件取り出す（見つからなければ None）"""
    conn = get_db()
    try:
        return conn.execute(
            "SELECT * FROM items WHERE id = ?", (item_id,)
        ).fetchone()
    finally:
        conn.close()


@app.route("/items/<int:item_id>")
def item_detail(item_id):
    """落とし物の詳細ページ（受け取る側もログインなしで利用できる）"""
    item = get_item(item_id)
    if item is None:
        abort(404)  # 存在しない id → 404 ページ
    conn = get_db()
    try:
        inquiries = load_item_inquiries(conn, item_id)
        conn.commit()
    finally:
        conn.close()

    return render_template(
        "item_detail.html",
        item=item,
        inquiries=inquiries,
        can_inquire=not session.get("is_admin"),
    )


@app.route("/items/<int:item_id>/inquiry", methods=["POST"])
def item_inquiry(item_id):
    """落とし物への問い合わせを作成する。問い合わせ本人のトークンはセッションで管理する"""
    if session.get("is_admin"):
        abort(403)

    item = get_item(item_id)
    if item is None:
        abort(404)

    message = request.form.get("message", "").strip()
    if not message:
        flash("問い合わせ内容を入力してください。")
        return redirect(url_for("item_detail", item_id=item_id))
    if len(message) > 2000:
        flash("問い合わせは 2000 文字以内で入力してください。")
        return redirect(url_for("item_detail", item_id=item_id))

    # 推測困難なトークンを発行し、DB にはハッシュだけを保存する。
    access_token = secrets.token_urlsafe(32)
    conn = get_db()
    try:
        ensure_inquiry_tables(conn)
        cursor = conn.execute(
            "INSERT INTO inquiries (item_id, access_token_hash) VALUES (?, ?)",
            (item_id, hash_inquiry_token(access_token)),
        )
        inquiry_id = cursor.lastrowid
        conn.execute(
            """INSERT INTO inquiry_messages (inquiry_id, sender_role, message)
               VALUES (?, 'inquirer', ?)""",
            (inquiry_id, message),
        )
        conn.execute(
            """INSERT INTO notifications (inquiry_id, recipient_role, message)
               VALUES (?, 'registrant', ?)""",
            (inquiry_id, f"「{item['name']}」に新しい問い合わせが届きました。"),
        )
        conn.commit()
    finally:
        conn.close()

    tokens = session.get("inquiry_tokens", {})
    if not isinstance(tokens, dict):
        tokens = {}
    tokens[str(inquiry_id)] = access_token
    session["inquiry_tokens"] = tokens

    flash("問い合わせを送信しました。")
    return redirect(url_for("item_detail", item_id=item_id))


@app.route("/inquiries/<int:inquiry_id>/reply", methods=["POST"])
def inquiry_reply(inquiry_id):
    """問い合わせスレッドに返信する。管理者か問い合わせ本人だけが返信できる"""
    conn = get_db()
    try:
        inquiry, sender_role = get_authorized_inquiry(conn, inquiry_id)
        if inquiry is None:
            abort(404)

        item_id = inquiry["item_id"]
        message = request.form.get("message", "").strip()
        if not message:
            flash("返信内容を入力してください。")
            return redirect(url_for("item_detail", item_id=item_id))
        if len(message) > 2000:
            flash("返信は 2000 文字以内で入力してください。")
            return redirect(url_for("item_detail", item_id=item_id))

        item = conn.execute(
            "SELECT name FROM items WHERE id = ?", (item_id,)
        ).fetchone()
        if item is None:
            abort(404)

        recipient_role = (
            "inquirer" if sender_role == "registrant" else "registrant"
        )
        conn.execute(
            """INSERT INTO inquiry_messages (inquiry_id, sender_role, message)
               VALUES (?, ?, ?)""",
            (inquiry_id, sender_role, message),
        )
        notification_text = (
            f"「{item['name']}」に新しい返信が届きました。"
            if recipient_role == "inquirer"
            else f"「{item['name']}」に新しいメッセージが届きました。"
        )
        conn.execute(
            """INSERT INTO notifications (inquiry_id, recipient_role, message)
               VALUES (?, ?, ?)""",
            (inquiry_id, recipient_role, notification_text),
        )
        conn.commit()
    finally:
        conn.close()

    flash("返信を送信しました。")
    return redirect(url_for("item_detail", item_id=item_id))


@app.errorhandler(404)
def page_not_found(error):
    """ページや落とし物が見つからないとき"""
    return render_template("404.html"), 404


def allowed_file(file):
    """写真として受け付けてよいファイルか調べる（選ばれていない・拡張子が違う → False）"""
    if file is None or file.filename == "":
        return False
    # 拡張子（"photo.JPG" → "jpg"）を取り出してチェック
    if "." not in file.filename:
        return False
    ext = file.filename.rsplit(".", 1)[1].lower()
    return ext in ALLOWED_EXTENSIONS


def save_image(file):
    """写真を static/uploads に保存して、保存したファイル名を返す"""
    ext = file.filename.rsplit(".", 1)[1].lower()
    # 同じ名前の写真で上書きされないよう、ランダムな名前にする
    filename = secure_filename(f"{uuid.uuid4().hex}.{ext}")
    os.makedirs(UPLOAD_FOLDER, exist_ok=True)
    file.save(os.path.join(UPLOAD_FOLDER, filename))
    return filename


@app.route("/admin/items/new", methods=["GET", "POST"])
@admin_required
def item_new():
    """管理者専用の落とし物登録"""
    # GET：フォームを表示するだけ
    if request.method == "GET":
        return render_template("item_form.html", categories=CATEGORIES)

    # POST：フォームから送られてきた値を受け取る
    name = request.form.get("name", "").strip()
    category = request.form.get("category", "")
    place = request.form.get("place", "").strip()
    found_date = request.form.get("found_date", "")
    description = request.form.get("description", "").strip()

    # 必須チェック：足りないものを集めて画面に表示する
    errors = []
    if name == "":
        errors.append("名前を入力してください。")
    if category not in CATEGORIES:
        errors.append("カテゴリーを選んでください。")

    file = request.files.get("image")
    if not allowed_file(file):
        errors.append("写真を選んでください（png / jpg / gif / webp）。")

    if errors:
        # 入力した内容を消さずにフォームへ戻す
        return render_template("item_form.html", categories=CATEGORIES,
                               errors=errors, form=request.form), 400

    # チェックを全部通ったら写真を保存
    image = save_image(file)

    # データベースに保存する（値は ? で渡す → SQLインジェクション対策）
    conn = get_db()
    try:
        conn.execute(
            """INSERT INTO items (name, category, place, found_date, description, image)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (name, category, place, found_date, description, image),
        )
        conn.commit()  # ← これを忘れると保存されない！
    finally:
        conn.close()

    # 登録できたら管理者用一覧ページへ
    flash("落とし物を登録しました。")
    return redirect(url_for("admin_index"))


@app.errorhandler(413)
def file_too_large(error):
    """写真が 5MB を超えたとき"""
    return render_template("item_form.html", categories=CATEGORIES,
                           errors=["写真は 5MB 以下にしてください。"]), 413


# =====================================================================
# 管理者ログイン・管理画面・削除
# テンプレートとの約束：
#   ・管理者ログイン状態 … session["is_admin"] が True
#   ・admin/login.html には errors（文字列のリスト）を渡す
#   ・admin/index.html には items を渡す
#   ・処理結果は flash() で通知する
# =====================================================================

@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    """管理者ログイン。パスワードは環境変数 ADMIN_PASSWORD と照合する"""
    errors = []

    if session.get("is_admin"):
        return redirect(url_for("admin_index"))

    if request.method == "POST":
        submitted_password = request.form.get("password", "")

        if not ADMIN_PASSWORD:
            errors.append(
                "管理者パスワードが未設定です。環境変数 ADMIN_PASSWORD を設定してください。"
            )
        elif secrets.compare_digest(submitted_password.encode("utf-8"), ADMIN_PASSWORD.encode("utf-8")):
            # 古いセッション値を破棄してからログイン状態を設定する
            session.clear()
            session["is_admin"] = True
            flash("管理者としてログインしました。")
            return redirect(url_for("admin_index"))
        else:
            errors.append("パスワードが違います。")

    return render_template("admin/login.html", errors=errors)


@app.route("/admin/logout")
def admin_logout():
    """管理者ログアウト"""
    session.clear()
    flash("ログアウトしました。")
    return redirect(url_for("index"))


@app.route("/admin")
@admin_required
def admin_index():
    """管理者用の落とし物一覧"""
    conn = get_db()
    try:
        ensure_inquiry_tables(conn)
        items = conn.execute(
            "SELECT * FROM items ORDER BY created_at DESC, id DESC"
        ).fetchall()
        notifications = conn.execute(
            """SELECT n.id, n.inquiry_id, n.message, n.created_at,
                      i.item_id, items.name AS item_name
               FROM notifications AS n
               JOIN inquiries AS i ON i.id = n.inquiry_id
               JOIN items ON items.id = i.item_id
               WHERE n.recipient_role = 'registrant' AND n.is_read = 0
               ORDER BY n.id DESC LIMIT 20"""
        ).fetchall()
    finally:
        conn.close()
    return render_template(
        "admin/index.html", items=items, notifications=notifications
    )


@app.route("/admin/items/<int:item_id>/delete", methods=["POST"])
@admin_required
def admin_item_delete(item_id):
    """管理者専用の削除。存在しない ID は 404 を返す"""
    conn = get_db()
    try:
        cursor = conn.execute(
            "DELETE FROM items WHERE id = ?", (item_id,)
        )
        if cursor.rowcount == 0:
            conn.rollback()
            abort(404)
        conn.commit()
    finally:
        conn.close()

    # 画像ファイルの削除は親 Issue #37 で運用方針が未決定のため、ここでは行わない。
    flash("落とし物を削除しました。")
    return redirect(url_for("admin_index"))


if __name__ == "__main__":
    app.run(debug=True)
