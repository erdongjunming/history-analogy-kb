#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""去重：合并并行 worker 写入的重复事件（按 title_zh 完全一致 + 同 theme 判定）。
保留字段更完整者（behavioral_evidence 更长优先，其次 confidence 更高），删除重复行。
用法: python dedupe_events.py [--dry-run]
"""
import sqlite3
import sys

DB = r"E:\历史知识库\data\history.db"


def main():
    dry = "--dry-run" in sys.argv
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row

    # 找 title_zh 完全相同的组
    groups = {}
    for r in conn.execute("SELECT * FROM events"):
        key = (r["title_zh"].strip(), r["theme"])
        groups.setdefault(key, []).append(r)

    removed = 0
    for (title, theme), rows in groups.items():
        if len(rows) < 2:
            continue
        # 保留 behavioral_evidence 最长者；平手则 confidence 高者；再平手 id 小者
        rows.sort(key=lambda r: (
            len(r["behavioral_evidence"] or ""),
            r["confidence"] or 0,
            -r["id"],
        ), reverse=True)
        keep, dups = rows[0], rows[1:]
        for d in dups:
            print(f"  DUP: [{theme}] {title[:50]} keep_id={keep['id']} del_id={d['id']} "
                  f"(ev_len {len(d['behavioral_evidence'] or '')} vs {len(keep['behavioral_evidence'] or '')})")
            if not dry:
                conn.execute("DELETE FROM events WHERE id=?", (d["id"],))
            removed += 1

    conn.commit()
    total = conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]
    print(f"\n{'DRY-RUN' if dry else 'DONE'}: removed={removed}, total={total}")
    for r in conn.execute("SELECT theme, COUNT(*) c FROM events GROUP BY theme ORDER BY c DESC"):
        print(f"  {r['theme']:22} {r['c']}")


if __name__ == "__main__":
    main()
