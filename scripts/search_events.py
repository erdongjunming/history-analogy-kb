#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""检索：输入案例描述，返回 top-k 相似历史事件（向量 + FTS5 混合），带三维启发式打分。

三维打分（1-5，启发式，供人格层最终判断参考）：
- 结构相似：trigger+mechanism+causal_chain 切片 vs 查询
- 情境相似：title+country+region+年代+actors 切片 vs 查询
- 反应相似：reaction_types+behavioral_evidence+emotional_tone 切片 vs 查询

闸门：任一维 <=2 或三维平均 <3 → 判定"无可靠类比"（提示不硬凑）。
用法:
  python search_events.py "案例描述"
  python search_events.py "案例描述" --top 10
  python search_events.py "案例描述" --json   # 机器可读输出
"""
import json
import re
import sqlite3
import struct
import sys
import urllib.request

DB = r"E:\历史知识库\data\history.db"
OLLAMA = "http://localhost:11435/api/embed"
MODEL = "bge-m3"

# 综合相似度闸门（低于此值直接提示"无可靠类比"）
SIM_GATE = 0.45


def embed_texts(texts):
    body = json.dumps({"model": MODEL, "input": texts}).encode()
    req = urllib.request.Request(OLLAMA, data=body, headers={"Content-Type": "application/json"})
    r = json.load(urllib.request.urlopen(req, timeout=120))
    return r["embeddings"]


def cosine(a, b):
    dot = sum(x * y for x, y in zip(a, b))
    na = sum(x * x for x in a) ** 0.5
    nb = sum(x * x for x in b) ** 0.5
    return dot / (na * nb + 1e-9)


def fts_search(conn, query, limit=20):
    terms = [t for t in re.split(r"[\s，。、；：,.;:]+", query) if len(t) >= 2]
    if not terms:
        return []
    terms = terms[:6]
    clause = " OR ".join(
        "(title_zh LIKE ? OR trigger LIKE ? OR behavioral_evidence LIKE ? OR mechanism LIKE ?)"
        for _ in terms
    )
    params = []
    for t in terms:
        params += [f"%{t}%"] * 4
    rows = conn.execute(f"SELECT id FROM events WHERE {clause} LIMIT {limit}", params).fetchall()
    return [r[0] for r in rows]


def slices_of(r):
    actors = json.loads(r["actors"] or "[]")
    rtypes = json.loads(r["reaction_types"] or "[]")
    chain = json.loads(r["causal_chain"] or "{}")
    struc = " ".join(filter(None, [
        r["theme"], r["trigger"], r["mechanism"],
        chain.get("trigger"), chain.get("mechanism"),
    ]))
    situ = " ".join(filter(None, [
        r["title_zh"], r["title_en"], r["domain"], r["country"], r["region"],
        str(r["start_year"] or ""), str(r["end_year"] or ""),
        " ".join(actors),
    ]))
    react = " ".join(filter(None, [
        " ".join(rtypes), r["behavioral_evidence"], r["emotional_tone"], r["who_recorded"],
        chain.get("reaction"), chain.get("outcome"), r["outcome"],
    ]))
    return struc[:3000], situ[:1500], react[:3000]


def to_score(cos):
    if cos < 0.35:
        return 1
    if cos < 0.45:
        return 2
    if cos < 0.55:
        return 3
    if cos < 0.65:
        return 4
    return 5


def verdict(struc, situ, react, sim):
    avg = (struc + situ + react) / 3.0
    if sim < SIM_GATE:
        return "无可靠类比"
    if struc <= 2 or situ <= 2 or react <= 2 or avg < 3:
        return "无可靠类比"
    if avg >= 4:
        return "可靠"
    return "存疑"


def main():
    args = sys.argv[1:]
    want_json = "--json" in args
    args = [a for a in args if a != "--json"]
    top_k = 5
    if "--top" in args:
        i = args.index("--top")
        top_k = int(args[i + 1])
        del args[i:i + 2]
    query = " ".join(args)
    if not query:
        print("用法: python search_events.py '案例描述' [--top N] [--json]")
        return 1

    qvec = embed_texts([query])[0]
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    rows = list(conn.execute("SELECT * FROM events WHERE embedding IS NOT NULL"))
    fts_ids = set(fts_search(conn, query))

    scored = []
    for r in rows:
        vec = list(struct.unpack(f"<{len(r['embedding']) // 4}f", r["embedding"]))
        sim = cosine(qvec, vec)
        boosted = sim + (0.05 if r["id"] in fts_ids else 0)
        scored.append((boosted, sim, r))
    scored.sort(key=lambda x: -x[0])

    candidates = scored[:20]
    # 三维切片嵌入：每个候选 3 个切片，按切片维度批量调 Ollama（3 次批调用）
    slice_scores = {}
    for dim, idx in (("struc", 0), ("situ", 1), ("react", 2)):
        texts = [slices_of(r)[idx] for _, _, r in candidates]
        vecs = embed_texts(texts)
        for (boosted, sim, r), v in zip(candidates, vecs):
            slice_scores.setdefault(r["id"], {})[dim] = cosine(qvec, v)

    out = []
    for rank, (boosted, sim, r) in enumerate(candidates[:top_k], 1):
        sc = slice_scores[r["id"]]
        s1, s2, s3 = to_score(sc["struc"]), to_score(sc["situ"]), to_score(sc["react"])
        out.append({
            "rank": rank, "id": r["id"], "slug": r["slug"],
            "title_zh": r["title_zh"], "year": r["start_year"], "theme": r["theme"],
            "sim": round(sim, 3), "boosted": round(boosted, 3),
            "struc": s1, "situ": s2, "react": s3,
            "avg3": round((s1 + s2 + s3) / 3, 2),
            "verdict": verdict(s1, s2, s3, sim),
            "trigger": (r["trigger"] or "")[:120],
            "behavior": (r["behavioral_evidence"] or "")[:150],
            "mechanism": (r["mechanism"] or "")[:120],
            "outcome": (r["outcome"] or "")[:120],
        })

    if want_json:
        print(json.dumps({"query": query, "top": out}, ensure_ascii=False, indent=2))
        return 0

    print(f"query: {query}\n" + "=" * 70)
    for o in out:
        print(f"\n[{o['rank']}] {o['title_zh']} ({o['year']})  theme={o['theme']}")
        print(f"  综合 sim={o['sim']}  结构={o['struc']}  情境={o['situ']}  反应={o['react']}  平均={o['avg3']}  -> {o['verdict']}")
        print(f"  触发: {o['trigger']}")
        print(f"  行为: {o['behavior']}")
        print(f"  机制: {o['mechanism']}")
        print(f"  结果: {o['outcome']}")
    if out and all(o["verdict"] == "无可靠类比" for o in out):
        print("\n" + "=" * 70)
        print("检索置信度不足：无可靠类比（勿硬凑）。可调整案例描述后重试，或直接说明维度不成立。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
