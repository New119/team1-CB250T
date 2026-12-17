-- 問い合わせ関連テーブルを先に削除する
DROP TABLE IF EXISTS inquiry_notifications;
DROP TABLE IF EXISTS inquiry_messages;
DROP TABLE IF EXISTS inquiries;

-- 落とし物テーブル
DROP TABLE IF EXISTS notifications;
DROP TABLE IF EXISTS wanted;
DROP TABLE IF EXISTS items;
DROP TABLE IF EXISTS users;

CREATE TABLE items (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL,              -- 落とし物の名前（例: 黒い財布）
    category    TEXT,                       -- カテゴリー（例: 財布、文房具）
    place       TEXT,                       -- 拾った場所
    found_date  TEXT,                       -- 拾った日
    description TEXT,                       -- 詳細・特徴
    image       TEXT NOT NULL,              -- 写真のファイル名（必須）
    status      TEXT NOT NULL DEFAULT '保管中', -- 保管中 / 返却済み
    registrant_token_hash TEXT,             -- 登録ブラウザーの owner_token ハッシュ
    created_at  TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- 探している物（通知の条件）テーブル
-- ログイン機能が無いため、登録したブラウザを owner_token（推測できないランダム文字列）で見分ける

CREATE TABLE wanted (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    owner_token TEXT NOT NULL,              -- 登録したブラウザの ID（Cookie に保存）
    category    TEXT NOT NULL,              -- 探している物のカテゴリー
    keyword     TEXT NOT NULL DEFAULT '',   -- キーワード（空ならカテゴリーだけで照合）
    created_at  TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- 通知テーブル（落とし物が登録されたとき、条件が合う「探している物」ごとに1件作る）
CREATE TABLE notifications (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    wanted_id   INTEGER NOT NULL REFERENCES wanted(id),
    item_id     INTEGER NOT NULL REFERENCES items(id),
    is_read     INTEGER NOT NULL DEFAULT 0, -- 0: 未読 / 1: 既読
    created_at  TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- 問い合わせスレッド。問い合わせたブラウザーの owner_token ハッシュを保存する。
CREATE TABLE inquiries (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id             INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    inquirer_token_hash TEXT NOT NULL,
    created_at          TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- 問い合わせ本文と返信
CREATE TABLE inquiry_messages (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    inquiry_id  INTEGER NOT NULL REFERENCES inquiries(id) ON DELETE CASCADE,
    sender_role TEXT NOT NULL CHECK (sender_role IN ('registrant', 'inquirer')),
    message     TEXT NOT NULL CHECK (length(message) BETWEEN 1 AND 2000),
    created_at  TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

-- 問い合わせ・返信の相手側通知。PBI-06 の「探している物」通知テーブルとは分ける。
CREATE TABLE inquiry_notifications (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    inquiry_id     INTEGER NOT NULL REFERENCES inquiries(id) ON DELETE CASCADE,
    recipient_role TEXT NOT NULL CHECK (recipient_role IN ('registrant', 'inquirer')),
    message        TEXT NOT NULL,
    is_read        INTEGER NOT NULL DEFAULT 0 CHECK (is_read IN (0, 1)),
    created_at     TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);

CREATE INDEX idx_inquiries_item_id ON inquiries(item_id);
CREATE INDEX idx_inquiry_messages_inquiry_id ON inquiry_messages(inquiry_id, id);
CREATE INDEX idx_inquiry_notifications_recipient
    ON inquiry_notifications(recipient_role, is_read, created_at);

-- 利用者（PBI-09 本人確認）。ID は学籍番号（重複不可）。パスワードはハッシュだけを保存する。
-- owner_token … 「探している物」「問い合わせ」などで本人を見分ける値。ログイン中はこれを使う
CREATE TABLE users (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    login_id      TEXT NOT NULL UNIQUE COLLATE NOCASE, -- 学籍番号
    password_hash TEXT NOT NULL,
    owner_token   TEXT NOT NULL UNIQUE,
    created_at    TEXT NOT NULL DEFAULT (datetime('now', 'localtime'))
);
