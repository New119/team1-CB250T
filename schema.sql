-- 落とし物テーブル
DROP TABLE IF EXISTS items;

CREATE TABLE items (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL,              -- 落とし物の名前（例: 黒い財布）
    category    TEXT,                       -- カテゴリー（例: 財布、文房具）
    place       TEXT,                       -- 拾った場所
    found_date  TEXT,                       -- 拾った日
    description TEXT,                       -- 詳細・特徴
    image       TEXT NOT NULL,              -- 写真のファイル名（必須）
    status      TEXT NOT NULL DEFAULT '保管中', -- 保管中 / 返却済み
    created_at  TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
