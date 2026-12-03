-- ============================================
-- 落とし物マッチングアプリ テーブル定義
-- ============================================
DROP TABLE IF EXISTS inquiries;
DROP TABLE IF EXISTS notifications;
DROP TABLE IF EXISTS wanted;
DROP TABLE IF EXISTS items;
DROP TABLE IF EXISTS users;

-- ユーザー（本人確認：学籍番号・職員番号などの ID で登録）
CREATE TABLE users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    login_id      TEXT NOT NULL UNIQUE,     -- 学籍番号 / 職員番号
    name          TEXT NOT NULL,            -- 名前
    password_hash TEXT NOT NULL,            -- パスワード（暗号化して保存）
    created_at    TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- 落とし物（拾った物）
CREATE TABLE items (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL,             -- 登録した人
    name        TEXT NOT NULL,                -- 落とし物の名前（例: 黒い財布）
    category    TEXT NOT NULL,                -- カテゴリー
    place       TEXT,                         -- 拾った場所
    found_date  TEXT,                         -- 拾った日
    description TEXT,                         -- 詳細・特徴
    image       TEXT,                         -- 画像ファイル名
    status      TEXT NOT NULL DEFAULT '保管中', -- 保管中 / 返却済み
    created_at  TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    FOREIGN KEY (user_id) REFERENCES users(id)
);

-- 探し物（なくした人が登録 → 条件に合う落とし物が出たら通知）
CREATE TABLE wanted (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL,
    keyword    TEXT,                         -- キーワード（例: 財布）
    category   TEXT,                         -- カテゴリー（空ならすべて）
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    FOREIGN KEY (user_id) REFERENCES users(id)
);

-- 通知
CREATE TABLE notifications (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL,             -- 通知を受け取る人
    item_id    INTEGER,                      -- 関係する落とし物
    message    TEXT NOT NULL,
    is_read    INTEGER NOT NULL DEFAULT 0,   -- 0: 未読 / 1: 既読
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    FOREIGN KEY (user_id) REFERENCES users(id),
    FOREIGN KEY (item_id) REFERENCES items(id)
);

-- 問い合わせ
CREATE TABLE inquiries (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id    INTEGER NOT NULL,
    user_id    INTEGER NOT NULL,             -- 問い合わせた人
    message    TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now', 'localtime')),
    FOREIGN KEY (item_id) REFERENCES items(id),
    FOREIGN KEY (user_id) REFERENCES users(id)
);
