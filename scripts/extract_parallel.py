#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""并行抽取：multiprocessing Pool(4) 调 DeepSeek 抽取结构化事件，父进程统一入库。
用法: python extract_parallel.py data/expand_search_1.json [data/expand_search_2.json ...]
产物: data/extracted_parallel.jsonl（每次运行追加）
"""
import json
import multiprocessing as mp
import os
import sqlite3
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from extract_events import (  # noqa: E402
    DB, PROMPT, call_deepseek, load_env, load_themes, make_slug, parse_json, to_str,
)

OUT_JSONL = os.path.join(os.path.dirname(DB), "extracted_parallel.jsonl")
_G = {}


def _init(keys, theme_desc, theme_keys):
    _G["keys"] = keys
    _G["theme_desc"] = theme_desc
    _G["theme_keys"] = theme_keys


def work(item):
    query = item["query"]
    theme_hint = item.get("theme")
    material = "\n\n".join(
        f"[{i+1}] {r.get('title')}\n{r.get('desc')}" for i, r in enumerate(item.get("results", []))
    )[:6000]
    if len(material) < 150:
        return ("skip", query, None)
    prompt = PROMPT.format(themes=_G["theme_desc"], text=material)
    if theme_hint and theme_hint in _G["theme_keys"]:
        prompt += f"\n\n主题提示：如果材料与该主题一致，theme 字段直接填 \"{theme_hint}\"，不要选其他主题。"
    raw = call_deepseek(_G["keys"], prompt)
    ev = parse_json(raw)
    if not ev:
        return ("fail_json", query, raw)
    if ev.get("theme") not in _G["theme_keys"]:
        ev["theme"] = theme_hint or "trust_collapse"
    if not ev.get("title_zh"):
        return ("fail_title", query, raw)
    ev["sources"] = [{"title": r.get("title"), "url": r.get("url"), "type": "web"} for r in item.get("results", [])]
    ev["query"] = query
    return ("ok", query, ev)


def insert(conn, ev, used):
    slug = make_slug(ev, used)
    conn.execute(
        """INSERT INTO events (slug,title_zh,title_en,domain,theme,start_year,end_year,country,region,
        trigger,actors,reaction_types,reaction_intensity,behavioral_evidence,emotional_tone,who_recorded,
        outcome,mechanism,causal_chain,sources,source_credibility,confidence)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            slug, to_str(ev["title_zh"]), to_str(ev.get("title_en")), to_str(ev.get("domain", "social")), to_str(ev["theme"]),
            ev.get("start_year"), ev.get("end_year"), to_str(ev.get("country")), to_str(ev.get("region")),
            to_str(ev.get("trigger")), json.dumps(ev.get("actors") or [], ensure_ascii=False),
            json.dumps(ev.get("reaction_types") or [], ensure_ascii=False),
            ev.get("reaction_intensity"), to_str(ev.get("behavioral_evidence")), to_str(ev.get("emotional_tone")),
            to_str(ev.get("who_recorded")), to_str(ev.get("outcome")), to_str(ev.get("mechanism")),
            json.dumps(ev.get("causal_chain") or {}, ensure_ascii=False),
            json.dumps(ev.get("sources") or [], ensure_ascii=False), to_str(ev.get("source_credibility")), ev.get("confidence"),
        ),
    )
    return slug


def main():
    if len(sys.argv) < 2:
        print("用法: python extract_parallel.py <search_json> [...]")
        return 2
    items = []
    for path in sys.argv[1:]:
        with open(path, encoding="utf-8") as f:
            items += json.load(f)
    print(f"items: {len(items)}, workers: 4")

    keys = load_env()
    themes = load_themes()
    theme_desc = "\n".join(f"- {t['key']}: {t['name_zh']}（{t['name_en']}）" for t in themes)
    theme_keys = {t["key"] for t in themes}

    t0 = time.time()
    results = []
    with mp.Pool(4, initializer=_init, initargs=(keys, theme_desc, theme_keys)) as pool:
        for i, r in enumerate(pool.imap_unordered(work, items), 1):
            results.append(r)
            if i % 10 == 0:
                print(f"  extracted {i}/{len(items)} ({time.time()-t0:.0f}s)")

    conn = sqlite3.connect(DB)
    used = {r[0] for r in conn.execute("SELECT slug FROM events")}
    ok = fail = 0
    with open(OUT_JSONL, "a", encoding="utf-8") as out:
        for status, query, ev in sorted(results, key=lambda x: x[1] or ""):
            if status == "ok":
                try:
                    ev["slug"] = insert(conn, ev, used)
                    out.write(json.dumps(ev, ensure_ascii=False) + "\n")
                    ok += 1
                    print(f"  OK : {ev['title_zh']} | {ev['theme']} | {ev.get('start_year')} | i={ev.get('reaction_intensity')}")
                except Exception as e:
                    fail += 1
                    print(f"  ERR: {query} -> {type(e).__name__}: {e}")
            else:
                fail += 1
                detail = (ev or "")[:120].replace("\n", " ")
                print(f"  {status.upper():10}: {query[:50]} | {detail}")
    conn.commit()
    total = conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]
    conn.close()
    print(f"\nDONE ok={ok} fail={fail} total_in_db={total} elapsed={time.time()-t0:.0f}s")


if __name__ == "__main__":
    main()
