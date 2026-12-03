"""落とし物マッチングアプリ（Flask）

起動方法:
    python init_db.py   # 最初の1回だけ（データベースを作る）
    python app.py       # アプリを起動 → http://127.0.0.1:5000
"""
import sqlite3

from flask import Flask, render_template

app = Flask(__name__)

DATABASE = "lost_and_found.db"


def get_db():
    """データベースに接続する（結果を辞書のように扱えるようにする）"""
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    return conn


@app.route("/")
def index():
    """トップページ：新しい落とし物から順に一覧を表示する"""
    conn = get_db()
    items = conn.execute(
        "SELECT * FROM items ORDER BY created_at DESC, id DESC"
    ).fetchall()
    conn.close()
    return render_template("index.html", items=items)


if __name__ == "__main__":
    app.run(debug=True)
