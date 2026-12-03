"""データベースを作成（初期化）するスクリプト

※ 実行すると既存のデータは消えます。
"""
import sqlite3

DATABASE = "lost_and_found.db"

with open("schema.sql", encoding="utf-8") as f:
    schema = f.read()

conn = sqlite3.connect(DATABASE)
conn.executescript(schema)
conn.commit()
conn.close()

print(f"データベース {DATABASE} を作成しました。")
