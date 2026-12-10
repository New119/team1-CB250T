"""落とし物マッチングアプリ（Flask）

起動方法:
    python init_db.py   # 最初の1回だけ（データベースを作る）
    python app.py       # アプリを起動 → http://127.0.0.1:5000
"""
import os
import sqlite3
import uuid

from flask import (Flask, abort, flash, redirect, render_template, request,
                   session, url_for)
from werkzeug.utils import secure_filename

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024  # 写真は 5MB まで
# ログイン状態（session）を使うための鍵。※ 仮の値。#39（バックエンド）で決め直す
app.secret_key = "dev-temporary-key"

DATABASE = "lost_and_found.db"
UPLOAD_FOLDER = os.path.join("static", "uploads")
ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "gif", "webp"}  # 許可する拡張子
CATEGORIES = ["財布", "スマホ・電子機器", "鍵", "文房具", "教科書・ノート",
              "衣類", "傘", "水筒", "カード・定期券", "その他"]


def get_db():
    """データベースに接続する（結果を辞書のように扱えるようにする）"""
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    return conn


@app.route("/")
def index():
    """トップページ：キーワードで検索し、新しい落とし物から順に一覧を表示する"""
    # URL の ?q=... から検索キーワードを取得する
    keyword = request.args.get("q", "").strip()

    # キーワードがある場合だけ、名前・特徴・場所を部分一致で検索する
    sql = "SELECT * FROM items"
    params = []
    if keyword:
        sql += " WHERE (name LIKE ? OR description LIKE ? OR place LIKE ?)"
        search_keyword = f"%{keyword}%"
        params.extend([search_keyword, search_keyword, search_keyword])

    # 検索時も通常一覧時も、新しい登録が先になるようにする
    sql += " ORDER BY created_at DESC, id DESC"

    conn = get_db()
    try:
        # SQL の値は ? にバインドし、文字列連結による SQL インジェクションを防ぐ
        items = conn.execute(sql, params).fetchall()
    finally:
        conn.close()

    # keyword も渡しておくと、検索フォームに入力値を表示できる
    return render_template("index.html", items=items, keyword=keyword)


def get_item(item_id):
    """id を指定して落とし物を1件取り出す（見つからなければ None）"""
    conn = get_db()
    item = conn.execute(
        "SELECT * FROM items WHERE id = ?", (item_id,)
    ).fetchone()
    conn.close()
    return item


@app.route("/items/<int:item_id>")
def item_detail(item_id):
    """落とし物の詳細ページ"""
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


@app.route("/items/new", methods=["GET", "POST"])
def item_new():
    """落とし物の登録"""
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
    conn.execute(
        """INSERT INTO items (name, category, place, found_date, description, image)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (name, category, place, found_date, description, image),
    )
    conn.commit()  # ← これを忘れると保存されない！
    conn.close()

    # 登録できたら一覧ページへ
    return redirect(url_for("index"))


@app.errorhandler(413)
def file_too_large(error):
    """写真が 5MB を超えたとき"""
    return render_template("item_form.html", categories=CATEGORIES,
                           errors=["写真は 5MB 以下にしてください。"]), 413


# =====================================================================
# ※ ここから下は、管理者画面（#38 フロントエンド）を確認するための「仮」の処理です。
#    本当のログイン・削除処理・アクセス制限は #39（バックエンド）で作り直してください。
#    テンプレート側との約束：
#      ・URL の名前 … admin_login / admin_logout / admin_index / admin_item_delete
#      ・管理者としてログイン中かどうか … session["is_admin"] が True
#      ・admin/login.html には errors（文字列のリスト）を渡す
#      ・admin/index.html には items を渡す
#      ・処理の結果は flash() で伝える（base.html で表示される）
# =====================================================================
ADMIN_PASSWORD = "admin"  # ※ 仮のパスワード


@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    """（仮）管理者ログイン"""
    errors = []
    if request.method == "POST":
        if request.form.get("password") == ADMIN_PASSWORD:
            session["is_admin"] = True
            flash("管理者としてログインしました。")
            return redirect(url_for("admin_index"))
        errors.append("パスワードが違います。")
    return render_template("admin/login.html", errors=errors)


@app.route("/admin/logout")
def admin_logout():
    """（仮）管理者ログアウト"""
    session.pop("is_admin", None)
    flash("ログアウトしました。")
    return redirect(url_for("index"))


@app.route("/admin")
def admin_index():
    """（仮）管理者用の一覧"""
    if not session.get("is_admin"):
        return redirect(url_for("admin_login"))
    conn = get_db()
    items = conn.execute(
        "SELECT * FROM items ORDER BY created_at DESC, id DESC"
    ).fetchall()
    conn.close()
    return render_template("admin/index.html", items=items)


@app.route("/admin/items/<int:item_id>/delete", methods=["POST"])
def admin_item_delete(item_id):
    """（仮）削除ボタンの送り先。まだ削除はせず、メッセージだけ出す"""
    flash(f"（仮）ID {item_id} の削除ボタンが押されました。実際の削除は #39 で実装します。")
    return redirect(url_for("admin_index"))


if __name__ == "__main__":
    app.run(debug=True)
