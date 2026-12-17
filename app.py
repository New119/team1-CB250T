"""落とし物マッチングアプリ（Flask）

起動方法:
    python init_db.py   # 最初の1回だけ（データベースを作る）
    python app.py       # アプリを起動 → http://127.0.0.1:5000
"""
import hashlib
import os
import re
import secrets
import sqlite3
import uuid
from functools import wraps
from urllib.parse import urlparse

from flask import (Flask, abort, flash, g, redirect, render_template, request,
                   session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash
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

# 通知の受け取り手を見分けるための Cookie（ログイン機能ができるまでの仮の仕組み）
OWNER_COOKIE = "owner_token"
OWNER_COOKIE_MAX_AGE = 60 * 60 * 24 * 180  # 180日

# 管理者パスワードはソースコードに書かず、環境変数から読み込む。
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")

# 利用者の ID は「学籍番号」。形式（桁数など）を変えるときはここだけ直す
#   ※ 学校の学籍番号の桁数が決まったら、{5,10} を {7} のように合わせる
USER_ID_LABEL = "学籍番号"
USER_ID_PATTERN = re.compile(r"[0-9]{5,10}")
USER_ID_RULE = "半角数字 5〜10 桁"
PASSWORD_MIN_LENGTH = 8


def get_db():
    """データベースに接続する（結果を辞書のように扱えるようにする）"""
    conn = sqlite3.connect(DATABASE)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.row_factory = sqlite3.Row
    return conn



def ensure_inquiry_tables(conn):
    """既存データベースにも問い合わせ用テーブルを追加する"""
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS inquiries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            item_id INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
            inquirer_token_hash TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
        );

        CREATE TABLE IF NOT EXISTS inquiry_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            inquiry_id INTEGER NOT NULL REFERENCES inquiries(id) ON DELETE CASCADE,
            sender_role TEXT NOT NULL CHECK (sender_role IN ('registrant', 'inquirer')),
            message TEXT NOT NULL CHECK (length(message) BETWEEN 1 AND 2000),
            created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
        );

        CREATE TABLE IF NOT EXISTS inquiry_notifications (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            inquiry_id INTEGER NOT NULL REFERENCES inquiries(id) ON DELETE CASCADE,
            recipient_role TEXT NOT NULL CHECK (recipient_role IN ('registrant', 'inquirer')),
            message TEXT NOT NULL,
            is_read INTEGER NOT NULL DEFAULT 0 CHECK (is_read IN (0, 1)),
            created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
        );

        CREATE INDEX IF NOT EXISTS idx_inquiries_item_id
            ON inquiries(item_id);
        CREATE INDEX IF NOT EXISTS idx_inquiry_messages_inquiry_id
            ON inquiry_messages(inquiry_id, id);
        CREATE INDEX IF NOT EXISTS idx_inquiry_notifications_recipient
            ON inquiry_notifications(recipient_role, is_read, created_at);
        """
    )


def hash_owner_token(token):
    """ブラウザー識別用 owner_token を DB 保存用にハッシュ化する"""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def get_authorized_inquiry(conn, inquiry_id):
    """管理者または問い合わせを送信したブラウザーかを確認する"""
    ensure_inquiry_tables(conn)
    inquiry = conn.execute(
        "SELECT * FROM inquiries WHERE id = ?", (inquiry_id,)
    ).fetchone()
    if inquiry is None:
        return None, None

    if session.get("is_admin"):
        return inquiry, "registrant"

    token = get_owner_token()
    if token and secrets.compare_digest(
        hash_owner_token(token), inquiry["inquirer_token_hash"]
    ):
        return inquiry, "inquirer"

    # 他人の問い合わせは、存在することも分からないように扱う。
    return None, None


def load_item_inquiries(conn, item_id):
    """詳細ページに表示できる問い合わせだけを読み込み、通知を既読にする"""
    ensure_inquiry_tables(conn)

    if session.get("is_admin"):
        inquiries = conn.execute(
            "SELECT * FROM inquiries WHERE item_id = ? ORDER BY id DESC",
            (item_id,),
        ).fetchall()
        viewer_role = "registrant"
    else:
        token = get_owner_token()
        if not token:
            return []
        inquiries = conn.execute(
            """SELECT * FROM inquiries
               WHERE item_id = ? AND inquirer_token_hash = ?
               ORDER BY id DESC""",
            (item_id, hash_owner_token(token)),
        ).fetchall()
        viewer_role = "inquirer"

    threads = []
    for inquiry in inquiries:
        messages = conn.execute(
            """SELECT id, sender_role, message, created_at
               FROM inquiry_messages
               WHERE inquiry_id = ? ORDER BY id""",
            (inquiry["id"],),
        ).fetchall()
        notifications = conn.execute(
            """SELECT id, message, is_read, created_at
               FROM inquiry_notifications
               WHERE inquiry_id = ? AND recipient_role = ?
               ORDER BY id DESC""",
            (inquiry["id"], viewer_role),
        ).fetchall()

        threads.append({
            "id": inquiry["id"],
            "created_at": inquiry["created_at"],
            "messages": [dict(row) for row in messages],
            "notifications": [dict(row) for row in notifications],
        })

        conn.execute(
            """UPDATE inquiry_notifications SET is_read = 1
               WHERE inquiry_id = ? AND recipient_role = ? AND is_read = 0""",
            (inquiry["id"], viewer_role),
        )

    return threads



def ensure_item_owner_column(conn):
    """既存DBに登録者識別用のハッシュ列を追加する（データは初期化しない）"""
    columns = {
        row["name"] for row in conn.execute("PRAGMA table_info(items)").fetchall()
    }
    if "registrant_token_hash" not in columns:
        conn.execute("ALTER TABLE items ADD COLUMN registrant_token_hash TEXT")
        conn.commit()


def is_item_registrant(item):
    """現在のブラウザーが落とし物の登録者か確認する"""
    registrant_hash = item["registrant_token_hash"]
    if registrant_hash is None:
        # 既存DBの更新前データには所有者情報がないため、管理者だけを例外的に許可する。
        return bool(session.get("is_admin"))

    token = get_owner_token()
    return bool(
        token
        and secrets.compare_digest(hash_owner_token(token), registrant_hash)
    )


# =====================================================================
# 利用者の新規登録・ログイン（PBI-09 本人確認）
#   ・users テーブル … 学籍番号（login_id、重複不可）・パスワードのハッシュ・owner_token
#   ・ログイン中は session["user_id"] に users.id を入れる
#   ・ログインが必要なページは @login_required を付ける
#     （探している物の登録・削除、マイページ、問い合わせの送信）
#   ・管理者ログイン（ADMIN_PASSWORD）とは別の仕組み
# テンプレートとの約束：
#   ・全ページ … current_user（ログイン中なら {"login_id": ...}、未ログインなら None）
#   ・register.html / login.html … errors, form, next, id_label, id_rule を渡す
# =====================================================================

def ensure_users_table(conn):
    """利用者テーブルを作成する（既存 DB にも安全に追加できる）"""
    conn.execute(
        """CREATE TABLE IF NOT EXISTS users (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            login_id      TEXT NOT NULL UNIQUE COLLATE NOCASE,
            password_hash TEXT NOT NULL,
            owner_token   TEXT NOT NULL UNIQUE,
            created_at    TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
        )"""
    )


def get_current_user():
    """ログイン中の利用者（users の行）を返す。ログインしていなければ None"""
    if "current_user" in g:
        return g.current_user
    user = None
    user_id = session.get("user_id")
    if user_id is not None:
        conn = get_db()
        try:
            ensure_users_table(conn)
            user = conn.execute(
                "SELECT * FROM users WHERE id = ?", (user_id,)
            ).fetchone()
        finally:
            conn.close()
        if user is None:
            session.pop("user_id", None)  # 消えた利用者のログイン状態は捨てる
    g.current_user = user
    return user


def safe_next_url(target):
    """ログイン後に戻る先。自分のサイト内のパスだけを許可する（外部サイトへの転送を防ぐ）"""
    if not target:
        return None
    parsed = urlparse(target)
    if parsed.scheme or parsed.netloc:
        # 完全な URL（Referer など）は、同じサイトのものだけパス部分を使う
        if parsed.netloc != request.host:
            return None
    path = parsed.path or "/"
    if not path.startswith("/") or path.startswith("//") or "\\" in path:
        return None
    return path + (f"?{parsed.query}" if parsed.query else "")


def login_required(view):
    """ログインしていない利用者をログイン画面へ案内するデコレーター"""
    @wraps(view)
    def wrapped(*args, **kwargs):
        if get_current_user() is None:
            # GET はそのページへ、POST（フォーム送信）は送信元のページへ、ログイン後に戻す
            if request.method == "GET":
                next_url = request.full_path.rstrip("?")
            else:
                next_url = safe_next_url(request.referrer)
            flash("この機能を使うにはログインしてください。")
            return redirect(url_for("login", next=next_url))
        return view(*args, **kwargs)
    return wrapped


def validate_login_id(login_id):
    """学籍番号の入力チェック。問題があればエラーメッセージを返す"""
    if login_id == "":
        return f"{USER_ID_LABEL}を入力してください。"
    if not USER_ID_PATTERN.fullmatch(login_id):
        return f"{USER_ID_LABEL}は{USER_ID_RULE}で入力してください。"
    return None


def id_hint():
    """画面に表示する ID の名前とルール"""
    return {"id_label": USER_ID_LABEL, "id_rule": USER_ID_RULE}


@app.route("/register", methods=["GET", "POST"])
def register():
    """利用者の新規登録（学籍番号 ＋ パスワード）"""
    next_url = safe_next_url(request.values.get("next"))
    if get_current_user() is not None:
        return redirect(next_url or url_for("index"))
    if request.method == "GET":
        return render_template("register.html", next=next_url, **id_hint())

    login_id = request.form.get("login_id", "").strip()
    password = request.form.get("password", "")
    password_confirm = request.form.get("password_confirm", "")

    errors = []
    id_error = validate_login_id(login_id)
    if id_error:
        errors.append(id_error)
    if len(password) < PASSWORD_MIN_LENGTH:
        errors.append(f"パスワードは {PASSWORD_MIN_LENGTH} 文字以上で入力してください。")
    elif password != password_confirm:
        errors.append("確認用のパスワードが一致しません。")

    user_id = None
    if not errors:
        conn = get_db()
        try:
            ensure_users_table(conn)
            # このブラウザで使っていた owner_token があれば引き継ぐ
            # （ログイン前に登録した「探している物」や問い合わせを、そのまま使えるようにする）
            cookie_token = request.cookies.get(OWNER_COOKIE)
            adopt_cookie = bool(cookie_token) and conn.execute(
                "SELECT 1 FROM users WHERE owner_token = ?", (cookie_token,)
            ).fetchone() is None
            owner_token = cookie_token if adopt_cookie else secrets.token_urlsafe(32)
            try:
                cursor = conn.execute(
                    """INSERT INTO users (login_id, password_hash, owner_token)
                       VALUES (?, ?, ?)""",
                    (login_id, generate_password_hash(password), owner_token),
                )
                conn.commit()
                user_id = cursor.lastrowid
            except sqlite3.IntegrityError:
                errors.append(f"この{USER_ID_LABEL}はすでに登録されています。")
        finally:
            conn.close()

    if errors:
        # パスワードは画面に戻さない
        return render_template("register.html", errors=errors,
                               form={"login_id": login_id}, next=next_url,
                               **id_hint()), 400

    if adopt_cookie:
        g.clear_owner_cookie = True
    session["user_id"] = user_id
    g.pop("current_user", None)
    flash("登録しました。ログインしています。")
    return redirect(next_url or url_for("index"))


@app.route("/login", methods=["GET", "POST"])
def login():
    """利用者のログイン"""
    next_url = safe_next_url(request.values.get("next"))
    if get_current_user() is not None:
        return redirect(next_url or url_for("index"))
    if request.method == "GET":
        return render_template("login.html", next=next_url, **id_hint())

    login_id = request.form.get("login_id", "").strip()
    password = request.form.get("password", "")

    errors = []
    if login_id == "":
        errors.append(f"{USER_ID_LABEL}を入力してください。")
    if password == "":
        errors.append("パスワードを入力してください。")

    user = None
    if not errors:
        conn = get_db()
        try:
            ensure_users_table(conn)
            user = conn.execute(
                "SELECT * FROM users WHERE login_id = ?", (login_id,)
            ).fetchone()
        finally:
            conn.close()
        # 学籍番号が無いのか、パスワードが違うのかは区別せずに伝える（登録の有無を知られないように）
        if user is None or not check_password_hash(user["password_hash"], password):
            errors.append(f"{USER_ID_LABEL}またはパスワードが違います。")

    if errors:
        return render_template("login.html", errors=errors,
                               form={"login_id": login_id}, next=next_url,
                               **id_hint()), 400

    session["user_id"] = user["id"]
    g.pop("current_user", None)
    flash("ログインしました。")
    return redirect(next_url or url_for("index"))


@app.route("/logout")
def logout():
    """利用者のログアウト（管理者のログイン状態には触れない）"""
    session.pop("user_id", None)
    g.pop("current_user", None)
    flash("ログアウトしました。")
    return redirect(url_for("index"))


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
        ensure_item_owner_column(conn)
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
        conn.commit()  # 通知を既読にした結果を保存する
    finally:
        conn.close()

    return render_template(
        "item_detail.html",
        item=item,
        inquiries=inquiries,
        can_inquire=not session.get("is_admin"),
        can_update_status=is_item_registrant(item),
        statuses=STATUSES,
    )


@app.route("/items/<int:item_id>/inquiry", methods=["POST"])
@login_required
def item_inquiry(item_id):
    """落とし物についての問い合わせを作成する"""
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

    # PBI-06 と共通の owner_token を使い、問い合わせ本人をブラウザー単位で識別する。
    owner_token = get_or_create_owner_token()
    conn = get_db()
    try:
        ensure_inquiry_tables(conn)
        cursor = conn.execute(
            "INSERT INTO inquiries (item_id, inquirer_token_hash) VALUES (?, ?)",
            (item_id, hash_owner_token(owner_token)),
        )
        inquiry_id = cursor.lastrowid
        conn.execute(
            """INSERT INTO inquiry_messages (inquiry_id, sender_role, message)
               VALUES (?, 'inquirer', ?)""",
            (inquiry_id, message),
        )
        conn.execute(
            """INSERT INTO inquiry_notifications
               (inquiry_id, recipient_role, message)
               VALUES (?, 'registrant', ?)""",
            (inquiry_id, f"「{item['name']}」に新しい問い合わせが届きました。"),
        )
        conn.commit()
    finally:
        conn.close()

    flash("問い合わせを送信しました。")
    return redirect(url_for("item_detail", item_id=item_id))


@app.route("/items/<int:item_id>/status", methods=["POST"])
def item_status_update(item_id):
    """落とし物の登録者だけが返却状況を更新する"""
    requested_status = request.form.get("status", "")
    if requested_status not in STATUSES:
        flash("指定された返却状況は選択できません。")
        return redirect(url_for("item_detail", item_id=item_id))

    conn = get_db()
    try:
        ensure_item_owner_column(conn)
        item = conn.execute(
            "SELECT id, name, status, registrant_token_hash FROM items WHERE id = ?",
            (item_id,),
        ).fetchone()
        if item is None:
            abort(404)

        if not is_item_registrant(item):
            abort(403)

        current_status = item["status"]
        if current_status == requested_status:
            flash("返却状況に変更はありません。")
            return redirect(url_for("item_detail", item_id=item_id))

        conn.execute(
            "UPDATE items SET status = ? WHERE id = ?",
            (requested_status, item_id),
        )

        # 「保管中」から「返却済み」へ変わったときだけ、各問い合わせ本人へ通知する。
        if requested_status == "返却済み":
            ensure_inquiry_tables(conn)
            conn.execute(
                """INSERT INTO inquiry_notifications
                   (inquiry_id, recipient_role, message)
                   SELECT id, 'inquirer', ?
                     FROM inquiries
                    WHERE item_id = ?""",
                (f"「{item['name']}」が返却済みになりました。", item_id),
            )

        conn.commit()
    finally:
        conn.close()

    flash("返却状況を更新しました。")
    return redirect(url_for("item_detail", item_id=item_id))


@app.route("/inquiries/<int:inquiry_id>/reply", methods=["POST"])
def inquiry_reply(inquiry_id):
    """管理者または問い合わせ本人が返信する"""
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
            """INSERT INTO inquiry_notifications
               (inquiry_id, recipient_role, message)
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

    # 登録したブラウザーを識別する Cookie を発行し、ハッシュだけをDBへ保存する。
    registrant_token = get_or_create_owner_token()

    # データベースに保存する（値は ? で渡す → SQLインジェクション対策）
    conn = get_db()
    try:
        ensure_item_owner_column(conn)
        cursor = conn.execute(
            """INSERT INTO items
               (name, category, place, found_date, description, image, registrant_token_hash)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (name, category, place, found_date, description, image,
             hash_owner_token(registrant_token)),
        )
        # 条件が合う「探している物」を登録した人へ通知を作る
        create_notifications(conn, cursor.lastrowid)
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
        inquiry_notifications = conn.execute(
            """SELECT n.id, n.inquiry_id, n.message, n.created_at,
                      i.item_id, items.name AS item_name
               FROM inquiry_notifications AS n
               JOIN inquiries AS i ON i.id = n.inquiry_id
               JOIN items ON items.id = i.item_id
               WHERE n.recipient_role = 'registrant' AND n.is_read = 0
               ORDER BY n.id DESC LIMIT 20"""
        ).fetchall()
    finally:
        conn.close()
    return render_template(
        "admin/index.html",
        items=items,
        inquiry_notifications=inquiry_notifications,
    )


@app.route("/admin/items/<int:item_id>/delete", methods=["POST"])
@admin_required
def admin_item_delete(item_id):
    """管理者専用の削除。存在しない ID は 404 を返す"""
    conn = get_db()
    try:
        # 消した落とし物への通知が残ると、通知から 404 ページへ飛んでしまうので一緒に消す
        conn.execute("DELETE FROM notifications WHERE item_id = ?", (item_id,))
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


# =====================================================================
# 通知（PBI-06）
# 流れ：
#   1. 利用者が「探している物」（カテゴリー＋キーワード）を登録する … /wanted/new
#   2. 管理者が落とし物を登録すると、条件が合う「探している物」ごとに通知を作る
#   3. 利用者はマイページ（/mypage）で通知を確認する。開いた時点で既読になる
# 利用者の見分け方：
#   ログイン機能（PBI-09）が無いため、ブラウザの Cookie「owner_token」で見分ける。
#   同じブラウザなら、次に開いたときも自分の通知だけが見える。
# テンプレートとの約束：
#   ・全ページ … unread_count（未読の通知の数）を使える
#   ・wanted_form.html … categories, errors, form を渡す
#   ・mypage.html … notifications（新しい順。is_read で未読か分かる）, wanted_list を渡す
# =====================================================================

def get_owner_token():
    """本人を見分ける owner_token を返す（まだ無ければ None）

    ログイン中（PBI-09）は利用者ごとの owner_token を返すので、
    別の端末からログインしても同じ「探している物」「問い合わせ」が見える。
    ログインしていないときは、これまでどおりブラウザの Cookie の値を返す。
    """
    user = get_current_user()
    if user is not None:
        return user["owner_token"]
    return request.cookies.get(OWNER_COOKIE)


def get_or_create_owner_token():
    """owner_token を返す。無ければ新しく作り、レスポンスで Cookie に保存する"""
    token = get_owner_token()
    if token is None:
        token = secrets.token_urlsafe(32)  # 他人に推測されないランダムな文字列
        g.new_owner_token = token
    return token


@app.after_request
def save_owner_token(response):
    """新しく作った owner_token を Cookie に保存する"""
    if g.pop("clear_owner_cookie", False):
        # 新規登録でアカウントに引き継いだ Cookie は消す（ログアウト後に他人から見えないように）
        response.delete_cookie(OWNER_COOKIE)
    token = g.pop("new_owner_token", None)
    if token:
        response.set_cookie(OWNER_COOKIE, token, max_age=OWNER_COOKIE_MAX_AGE,
                            httponly=True, samesite="Lax")
    return response


def create_notifications(conn, item_id):
    """落とし物（item_id）に条件が合う「探している物」へ通知を作る

    条件：カテゴリーが同じ かつ キーワードが「名前・特徴・場所」のどれかに含まれる
          （キーワードが空ならカテゴリーが同じだけでOK）
    """
    conn.execute(
        """INSERT INTO notifications (wanted_id, item_id)
           SELECT w.id, i.id
             FROM wanted AS w
             JOIN items AS i ON i.category = w.category
            WHERE i.id = ?
              AND (w.keyword = ''
                   OR instr(i.name, w.keyword) > 0
                   OR instr(IFNULL(i.description, ''), w.keyword) > 0
                   OR instr(IFNULL(i.place, ''), w.keyword) > 0)""",
        (item_id,),
    )


@app.context_processor
def inject_unread_count():
    """全ページのテンプレートで unread_count（未読の通知の数）と current_user を使えるようにする"""
    user = get_current_user()
    # テンプレートには ID だけを渡す（パスワードのハッシュや owner_token は渡さない）
    current_user = {"login_id": user["login_id"]} if user else None
    token = get_owner_token()
    if token is None:
        return {"unread_count": 0, "current_user": current_user}
    conn = get_db()
    try:
        count = conn.execute(
            """SELECT COUNT(*) FROM notifications AS n
                 JOIN wanted AS w ON w.id = n.wanted_id
                WHERE w.owner_token = ? AND n.is_read = 0""",
            (token,),
        ).fetchone()[0]
    finally:
        conn.close()
    return {"unread_count": count, "current_user": current_user}


@app.route("/wanted/new", methods=["GET", "POST"])
@login_required
def wanted_new():
    """「探している物」の登録（似た落とし物が登録されたら通知する）"""
    if request.method == "GET":
        return render_template("wanted_form.html", categories=CATEGORIES)

    category = request.form.get("category", "")
    keyword = request.form.get("keyword", "").strip()

    errors = []
    if category not in CATEGORIES:
        errors.append("カテゴリーを選んでください。")
    if len(keyword) > 50:
        errors.append("キーワードは 50 文字以内にしてください。")

    if errors:
        return render_template("wanted_form.html", categories=CATEGORIES,
                               errors=errors, form=request.form), 400

    token = get_or_create_owner_token()
    conn = get_db()
    try:
        conn.execute(
            "INSERT INTO wanted (owner_token, category, keyword) VALUES (?, ?, ?)",
            (token, category, keyword),
        )
        conn.commit()
    finally:
        conn.close()

    flash("探している物を登録しました。似た落とし物が登録されたらマイページでお知らせします。")
    return redirect(url_for("mypage"))


@app.route("/mypage")
@login_required
def mypage():
    """マイページ：通知の一覧と、登録した「探している物」を表示する。表示した通知は既読にする"""
    token = get_owner_token()
    notifications = []
    wanted_list = []
    if token is not None:
        conn = get_db()
        try:
            # 既読にする前に取り出すので、テンプレートでは is_read = 0 を「新着」として表示できる
            notifications = conn.execute(
                """SELECT n.id, n.is_read, n.created_at,
                          w.category AS wanted_category, w.keyword AS wanted_keyword,
                          i.id AS item_id, i.name AS item_name, i.image AS item_image,
                          i.place AS item_place, i.found_date AS item_found_date,
                          i.status AS item_status
                     FROM notifications AS n
                     JOIN wanted AS w ON w.id = n.wanted_id
                     JOIN items AS i ON i.id = n.item_id
                    WHERE w.owner_token = ?
                    ORDER BY n.created_at DESC, n.id DESC""",
                (token,),
            ).fetchall()
            wanted_list = conn.execute(
                """SELECT * FROM wanted WHERE owner_token = ?
                    ORDER BY created_at DESC, id DESC""",
                (token,),
            ).fetchall()
            # マイページを開いたら、自分の通知をすべて既読にする
            conn.execute(
                """UPDATE notifications SET is_read = 1
                    WHERE is_read = 0
                      AND wanted_id IN (SELECT id FROM wanted WHERE owner_token = ?)""",
                (token,),
            )
            conn.commit()
        finally:
            conn.close()

    # 既読にしたので、このページのヘッダーでは未読数を 0 にする
    return render_template("mypage.html", notifications=notifications,
                           wanted_list=wanted_list, unread_count=0)


@app.route("/wanted/<int:wanted_id>/delete", methods=["POST"])
@login_required
def wanted_delete(wanted_id):
    """「探している物」の登録をやめる（自分が登録したものだけ消せる）"""
    token = get_owner_token()
    conn = get_db()
    try:
        row = conn.execute(
            "SELECT id FROM wanted WHERE id = ? AND owner_token = ?",
            (wanted_id, token),
        ).fetchone()
        if row is None:
            abort(404)  # 存在しない、または他の人の登録
        conn.execute("DELETE FROM notifications WHERE wanted_id = ?", (wanted_id,))
        conn.execute("DELETE FROM wanted WHERE id = ?", (wanted_id,))
        conn.commit()
    finally:
        conn.close()

    flash("探している物の登録をやめました。")
    return redirect(url_for("mypage"))


if __name__ == "__main__":
    app.run(debug=True)
