-- 落とし物テーブル
DROP TABLE IF EXISTS notifications;
DROP TABLE IF EXISTS wanted;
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
