#!/usr/bin/env python3
"""初始化历史类比事件库：schema + FTS5 + 触发器"""
import sqlite3
import os

DB = r"E:\历史知识库\data\history.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT UNIQUE,
    title_zh TEXT NOT NULL,
    title_en TEXT,
    domain TEXT NOT NULL,              -- social / economic / political
    theme TEXT NOT NULL,               -- 主题簇 key
    start_year INTEGER,
    end_year INTEGER,
    country TEXT,
    region TEXT,
    trigger TEXT,                      -- 触发：什么变了
    actors TEXT,                       -- JSON array: 参与群体
    reaction_types TEXT,               -- JSON array: 请愿/罢工/抢购/挤兑/骚乱/逃亡/抵制/舆论发酵
    reaction_intensity INTEGER,        -- 1-5
    behavioral_evidence TEXT,          -- 可观测行为证据（具体做了什么）
    emotional_tone TEXT,               -- 情绪表达（愤怒/恐慌/希望/麻木...）
    who_recorded TEXT,                 -- 记载者：官方/媒体/亲历者/学术
    outcome TEXT,                      -- 结果：谁赢了、代价
    mechanism TEXT,                    -- 机制层：为什么群众这么反应
    causal_chain TEXT,                 -- JSON: {trigger, mechanism, reaction, outcome}
    sources TEXT,                      -- JSON array: [{url,title,type,credibility}]
    source_credibility TEXT,           -- 一手/二手/学术
    confidence REAL,                   -- 0-1
    embedding BLOB,                    -- float32 向量
    text_hash TEXT,
    created_at TEXT DEFAULT (datetime('now')),
    updated_at TEXT DEFAULT (datetime('now'))
);

CREATE VIRTUAL TABLE IF NOT EXISTS events_fts USING fts5(
    title_zh, title_en, trigger, behavioral_evidence, mechanism, outcome,
    content='events', content_rowid='id',
    tokenize='unicode61'
);

CREATE TRIGGER IF NOT EXISTS events_ai AFTER INSERT ON events BEGIN
    INSERT INTO events_fts(rowid, title_zh, title_en, trigger, behavioral_evidence, mechanism, outcome)
    VALUES (new.id, new.title_zh, new.title_en, new.trigger, new.behavioral_evidence, new.mechanism, new.outcome);
END;

CREATE TRIGGER IF NOT EXISTS events_ad AFTER DELETE ON events BEGIN
    INSERT INTO events_fts(events_fts, rowid, title_zh, title_en, trigger, behavioral_evidence, mechanism, outcome)
    VALUES ('delete', old.id, old.title_zh, old.title_en, old.trigger, old.behavioral_evidence, old.mechanism, old.outcome);
END;

CREATE TRIGGER IF NOT EXISTS events_au AFTER UPDATE ON events BEGIN
    INSERT INTO events_fts(events_fts, rowid, title_zh, title_en, trigger, behavioral_evidence, mechanism, outcome)
    VALUES ('delete', old.id, old.title_zh, old.title_en, old.trigger, old.behavioral_evidence, old.mechanism, old.outcome);
    INSERT INTO events_fts(rowid, title_zh, title_en, trigger, behavioral_evidence, mechanism, outcome)
    VALUES (new.id, new.title_zh, new.title_en, new.trigger, new.behavioral_evidence, new.mechanism, new.outcome);
END;

CREATE INDEX IF NOT EXISTS idx_events_theme ON events(theme);
CREATE INDEX IF NOT EXISTS idx_events_domain ON events(domain);
CREATE INDEX IF NOT EXISTS idx_events_year ON events(start_year);
"""

def main():
    os.makedirs(os.path.dirname(DB), exist_ok=True)
    conn = sqlite3.connect(DB)
    try:
        conn.executescript(SCHEMA)
        conn.commit()
        for row in conn.execute("SELECT name, type FROM sqlite_master WHERE type IN ('table','trigger') ORDER BY type, name"):
            print(f"{row[1]:8} {row[0]}")
        print(f"\nOK -> {DB}")
    finally:
        conn.close()

if __name__ == "__main__":
    main()
