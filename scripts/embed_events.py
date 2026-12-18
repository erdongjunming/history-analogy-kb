#!/usr/bin/env python3
"""为 events 表生成 bge-m3 嵌入向量（Ollama 11435）"""
import json
import sqlite3
import struct
import urllib.request

DB = r"E:\历史知识库\data\history.db"
OLLAMA = "http://localhost:11435/api/embed"
MODEL = "bge-m3"


def embed_texts(texts):
    body = json.dumps({"model": MODEL, "input": texts}).encode()
    req = urllib.request.Request(OLLAMA, data=body, headers={"Content-Type": "application/json"})
    r = json.load(urllib.request.urlopen(req, timeout=120))
    return r["embeddings"]


def build_text(row):
    parts = [
        row["title_zh"] or "",
        row["title_en"] or "",
        row["trigger"] or "",
        row["behavioral_evidence"] or "",
        row["mechanism"] or "",
        row["outcome"] or "",
    ]
    return "\n".join(p for p in parts if p)[:4000]


def main():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    rows = list(conn.execute("SELECT * FROM events WHERE embedding IS NULL"))
    if not rows:
        print("no pending events")
        return
    print(f"embedding {len(rows)} events...")
    texts = [build_text(r) for r in rows]
    # 批量，每批 8 条
    done = 0
    for i in range(0, len(texts), 8):
        batch = texts[i:i + 8]
        vecs = embed_texts(batch)
        for row, vec in zip(rows[i:i + 8], vecs):
            blob = struct.pack(f"<{len(vec)}f", *vec)
            conn.execute("UPDATE events SET embedding=?, updated_at=datetime('now') WHERE id=?", (blob, row["id"]))
            done += 1
        conn.commit()
        print(f"  {done}/{len(texts)}")
    conn.close()
    print(f"DONE embedded {done}")


if __name__ == "__main__":
    main()
