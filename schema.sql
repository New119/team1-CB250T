-- 問い合わせ関連のテーブルを先に削除する（items の外部キー依存）
DROP TABLE IF EXISTS notifications;
DROP TABLE IF EXISTS inquiry_messages;
DROP TABLE IF EXISTS inquiries;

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

-- 問い合わせスレッド。認証トークンのハッシュのみを保存する。
CREATE TABLE inquiries (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id           INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    access_token_hash TEXT NOT NULL UNIQUE,
    created_at        TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- 問い合わせ・返信本文
CREATE TABLE inquiry_messages (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    inquiry_id  INTEGER NOT NULL REFERENCES inquiries(id) ON DELETE CASCADE,
    sender_role TEXT NOT NULL CHECK (sender_role IN ('registrant', 'inquirer')),
    message     TEXT NOT NULL CHECK (length(message) BETWEEN 1 AND 2000),
    created_at  TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- アプリ内通知。問い合わせ・返信の送信時に相手側の通知を保存する。
CREATE TABLE notifications (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    inquiry_id     INTEGER NOT NULL REFERENCES inquiries(id) ON DELETE CASCADE,
    recipient_role TEXT NOT NULL CHECK (recipient_role IN ('registrant', 'inquirer')),
    message        TEXT NOT NULL,
    is_read        INTEGER NOT NULL DEFAULT 0 CHECK (is_read IN (0, 1)),
    created_at     TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE INDEX idx_inquiries_item_id
    ON inquiries(item_id);
CREATE INDEX idx_inquiry_messages_inquiry_id
    ON inquiry_messages(inquiry_id, id);
CREATE INDEX idx_notifications_recipient
    ON notifications(recipient_role, is_read, created_at);
