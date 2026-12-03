"""落とし物マッチングアプリ（Flask）

起動方法:
    python init_db.py   # 最初の1回だけ（データベースを作る）
    python app.py       # アプリを起動 → http://127.0.0.1:5000
"""
import os
import sqlite3
import uuid
from functools import wraps

from flask import (Flask, flash, g, redirect, render_template, request,
                   session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

app = Flask(__name__)
# セッション（ログイン状態）を守るための鍵。本番では環境変数で設定する
app.secret_key = os.environ.get("SECRET_KEY", "dev-secret-key")
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024  # 画像は 5MB まで

DATABASE = "lost_and_found.db"
UPLOAD_FOLDER = os.path.join("static", "uploads")
ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "gif", "webp"}

# カテゴリーの一覧（ここを増やせば画面にも反映される）
CATEGORIES = ["財布", "スマホ・電子機器", "鍵", "文房具", "教科書・ノート",
              "衣類", "傘", "水筒", "カード・定期券", "その他"]
STATUSES = ["保管中", "返却済み"]


# ============================================
# データベース
# ============================================
def get_db():
    """データベースに接続する（1回のリクエスト中は同じ接続を使い回す）"""
    if "db" not in g:
        g.db = sqlite3.connect(DATABASE)
        g.db.row_factory = sqlite3.Row  # 結果を item["name"] のように使える
    return g.db


@app.teardown_appcontext
def close_db(error):
    """リクエストが終わったらデータベースを閉じる"""
    db = g.pop("db", None)
    if db is not None:
        db.close()


# ============================================
# ログイン関係の共通処理
# ============================================
@app.before_request
def load_user():
    """ログイン中のユーザー情報を g.user に入れておく"""
    user_id = session.get("user_id")
    g.user = None
    g.unread_count = 0
    if user_id is not None:
        db = get_db()
        g.user = db.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if g.user:
            g.unread_count = db.execute(
                "SELECT COUNT(*) FROM notifications WHERE user_id = ? AND is_read = 0",
                (user_id,),
            ).fetchone()[0]


def login_required(view):
    """ログインしていないとログイン画面に飛ばす（@login_required を付けて使う）"""
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.user is None:
            flash("ログインしてください。")
            return redirect(url_for("login", next=request.path))
        return view(*args, **kwargs)
    return wrapped


def notify(user_id, message, item_id=None):
    """通知を1件作る"""
    get_db().execute(
        "INSERT INTO notifications (user_id, item_id, message) VALUES (?, ?, ?)",
        (user_id, item_id, message),
    )


# ============================================
# 9. 本人確認（ユーザー登録・ログイン）
# ============================================
@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        login_id = request.form["login_id"].strip()
        name = request.form["name"].strip()
        password = request.form["password"]

        if not login_id or not name or not password:
            flash("すべての項目を入力してください。")
        elif len(password) < 4:
            flash("パスワードは4文字以上にしてください。")
        else:
            db = get_db()
            try:
                db.execute(
                    "INSERT INTO users (login_id, name, password_hash) VALUES (?, ?, ?)",
                    (login_id, name, generate_password_hash(password)),
                )
                db.commit()
            except sqlite3.IntegrityError:
                flash("その ID はすでに登録されています。")
            else:
                flash("登録しました。ログインしてください。")
                return redirect(url_for("login"))
    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        login_id = request.form["login_id"].strip()
        password = request.form["password"]
        user = get_db().execute(
            "SELECT * FROM users WHERE login_id = ?", (login_id,)
        ).fetchone()

        if user is None or not check_password_hash(user["password_hash"], password):
            flash("ID またはパスワードが違います。")
        else:
            session.clear()
            session["user_id"] = user["id"]
            flash(f"{user['name']} さん、ようこそ！")
            next_url = request.args.get("next", "")
            # 外部サイトへ飛ばされないよう、"/" で始まるパスだけ許可
            if next_url.startswith("/") and not next_url.startswith("//"):
                return redirect(next_url)
            return redirect(url_for("index"))
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    flash("ログアウトしました。")
    return redirect(url_for("index"))


# ============================================
# 2. 一覧  4. 検索  5. カテゴリー別検索
# ============================================
@app.route("/")
def index():
    keyword = request.args.get("q", "").strip()
    category = request.args.get("category", "")
    status = request.args.get("status", "")

    # 条件に合わせて SQL を組み立てる（値は ? で渡して安全にする）
    sql = "SELECT * FROM items WHERE 1 = 1"
    params = []
    if keyword:
        sql += " AND (name LIKE ? OR description LIKE ? OR place LIKE ?)"
        like = f"%{keyword}%"
        params += [like, like, like]
    if category:
        sql += " AND category = ?"
        params.append(category)
    if status:
        sql += " AND status = ?"
        params.append(status)
    sql += " ORDER BY created_at DESC, id DESC"

    items = get_db().execute(sql, params).fetchall()
    return render_template("index.html", items=items, keyword=keyword,
                           category=category, status=status,
                           categories=CATEGORIES, statuses=STATUSES)


# ============================================
# 1. 落とし物の登録
# ============================================
def save_image(file):
    """アップロードされた画像を保存して、ファイル名を返す（なければ None）"""
    if not file or file.filename == "":
        return None
    ext = file.filename.rsplit(".", 1)[-1].lower() if "." in file.filename else ""
    if ext not in ALLOWED_EXTENSIONS:
        return None
    filename = secure_filename(f"{uuid.uuid4().hex}.{ext}")
    file.save(os.path.join(UPLOAD_FOLDER, filename))
    return filename


@app.route("/items/new", methods=["GET", "POST"])
@login_required
def item_new():
    if request.method == "POST":
        name = request.form["name"].strip()
        category = request.form["category"]
        place = request.form["place"].strip()
        found_date = request.form["found_date"]
        description = request.form["description"].strip()

        if not name or category not in CATEGORIES:
            flash("名前・カテゴリー・写真は必須です。")
            return render_template("item_form.html", categories=CATEGORIES)

        image = save_image(request.files.get("image"))
        if image is None:
            flash("写真は必須です（png / jpg / gif / webp）。")
            return render_template("item_form.html", categories=CATEGORIES)

        db = get_db()
        cur = db.execute(
            """INSERT INTO items (user_id, name, category, place, found_date, description, image)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (g.user["id"], name, category, place, found_date, description, image),
        )
        item_id = cur.lastrowid

        # 6. 通知：探し物の条件に合う人へ知らせる
        text = f"{name} {description} {place}"
        for w in db.execute("SELECT * FROM wanted WHERE user_id != ?", (g.user["id"],)):
            if w["category"] and w["category"] != category:
                continue
            if w["keyword"] and w["keyword"] not in text:
                continue
            notify(w["user_id"], f"探している物に近い落とし物「{name}」が登録されました。", item_id)

        db.commit()
        flash("落とし物を登録しました。")
        return redirect(url_for("item_detail", item_id=item_id))
    return render_template("item_form.html", categories=CATEGORIES)


# ============================================
# 3. 詳細表示  7. 問い合わせ  8. 返却状況管理
# ============================================
def get_item(item_id):
    item = get_db().execute(
        """SELECT items.*, users.name AS owner_name
           FROM items JOIN users ON items.user_id = users.id
           WHERE items.id = ?""",
        (item_id,),
    ).fetchone()
    return item


@app.route("/items/<int:item_id>")
def item_detail(item_id):
    item = get_item(item_id)
    if item is None:
        return render_template("404.html"), 404

    inquiries = []
    if g.user:
        # 登録者は全部の問い合わせ、それ以外の人は自分の問い合わせだけ見える
        sql = """SELECT inquiries.*, users.name AS user_name, users.login_id
                 FROM inquiries JOIN users ON inquiries.user_id = users.id
                 WHERE item_id = ?"""
        params = [item_id]
        if g.user["id"] != item["user_id"]:
            sql += " AND inquiries.user_id = ?"
            params.append(g.user["id"])
        sql += " ORDER BY inquiries.created_at"
        inquiries = get_db().execute(sql, params).fetchall()

    return render_template("item_detail.html", item=item, inquiries=inquiries,
                           statuses=STATUSES)


@app.route("/items/<int:item_id>/inquiry", methods=["POST"])
@login_required
def item_inquiry(item_id):
    item = get_item(item_id)
    if item is None:
        return render_template("404.html"), 404

    message = request.form["message"].strip()
    if not message:
        flash("メッセージを入力してください。")
    else:
        db = get_db()
        db.execute(
            "INSERT INTO inquiries (item_id, user_id, message) VALUES (?, ?, ?)",
            (item_id, g.user["id"], message),
        )
        if item["user_id"] != g.user["id"]:
            notify(item["user_id"],
                   f"「{item['name']}」に {g.user['name']} さんから問い合わせがありました。",
                   item_id)
        else:
            # 登録者が返信したら、問い合わせてきた人たちに知らせる
            rows = db.execute(
                "SELECT DISTINCT user_id FROM inquiries WHERE item_id = ? AND user_id != ?",
                (item_id, g.user["id"]),
            ).fetchall()
            for row in rows:
                notify(row["user_id"], f"「{item['name']}」の登録者から返信がありました。", item_id)
        db.commit()
        flash("送信しました。")
    return redirect(url_for("item_detail", item_id=item_id))


@app.route("/items/<int:item_id>/status", methods=["POST"])
@login_required
def item_status(item_id):
    item = get_item(item_id)
    if item is None:
        return render_template("404.html"), 404
    if item["user_id"] != g.user["id"]:
        flash("状態を変更できるのは登録した人だけです。")
        return redirect(url_for("item_detail", item_id=item_id))

    status = request.form["status"]
    if status in STATUSES:
        db = get_db()
        db.execute("UPDATE items SET status = ? WHERE id = ?", (status, item_id))
        if status == "返却済み":
            rows = db.execute(
                "SELECT DISTINCT user_id FROM inquiries WHERE item_id = ? AND user_id != ?",
                (item_id, g.user["id"]),
            ).fetchall()
            for row in rows:
                notify(row["user_id"], f"「{item['name']}」は返却済みになりました。", item_id)
        db.commit()
        flash(f"状態を「{status}」に変更しました。")
    return redirect(url_for("item_detail", item_id=item_id))


# ============================================
# マイページ（6. 通知・探し物の登録）
# ============================================
@app.route("/mypage")
@login_required
def mypage():
    db = get_db()
    uid = g.user["id"]
    notifications = db.execute(
        "SELECT * FROM notifications WHERE user_id = ? ORDER BY id DESC", (uid,)
    ).fetchall()
    wanted = db.execute(
        "SELECT * FROM wanted WHERE user_id = ? ORDER BY id DESC", (uid,)
    ).fetchall()
    my_items = db.execute(
        "SELECT * FROM items WHERE user_id = ? ORDER BY id DESC", (uid,)
    ).fetchall()

    # マイページを開いたら通知は既読にする
    db.execute("UPDATE notifications SET is_read = 1 WHERE user_id = ?", (uid,))
    db.commit()
    return render_template("mypage.html", notifications=notifications, wanted=wanted,
                           my_items=my_items, categories=CATEGORIES)


@app.route("/wanted", methods=["POST"])
@login_required
def wanted_add():
    keyword = request.form["keyword"].strip()
    category = request.form["category"]
    if category and category not in CATEGORIES:
        category = ""
    if not keyword and not category:
        flash("キーワードかカテゴリーのどちらかを入力してください。")
    else:
        db = get_db()
        db.execute("INSERT INTO wanted (user_id, keyword, category) VALUES (?, ?, ?)",
                   (g.user["id"], keyword, category))
        db.commit()
        flash("探し物を登録しました。合う落とし物が登録されると通知が届きます。")
    return redirect(url_for("mypage"))


@app.route("/wanted/<int:wanted_id>/delete", methods=["POST"])
@login_required
def wanted_delete(wanted_id):
    db = get_db()
    db.execute("DELETE FROM wanted WHERE id = ? AND user_id = ?", (wanted_id, g.user["id"]))
    db.commit()
    flash("探し物を削除しました。")
    return redirect(url_for("mypage"))


if __name__ == "__main__":
    os.makedirs(UPLOAD_FOLDER, exist_ok=True)
    app.run(debug=True)
