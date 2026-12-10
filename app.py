"""落とし物マッチングアプリ（Flask）

起動方法:
    python init_db.py   # 最初の1回だけ（データベースを作る）
    python app.py       # アプリを起動 → http://127.0.0.1:5000
"""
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
    conn.row_factory = sqlite3.Row
    return conn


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
    return render_template("item_detail.html", item=item)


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
        items = conn.execute(
            "SELECT * FROM items ORDER BY created_at DESC, id DESC"
        ).fetchall()
    finally:
        conn.close()
    return render_template("admin/index.html", items=items)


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
