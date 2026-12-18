#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""验收测试：5 个真实案例检索 + 1 个"无可靠类比"闸门案例。
用法: python acceptance_test.py
"""
import json
import subprocess
import sys

CASES = [
    # (描述, 期望主题, 期望命中关键词之一)
    ("AI 取代客服和文案岗位，大量年轻人担心失业，网上抗议声很大", "tech_unemployment", ["罢工", "机器", "AI", "自动化", "卢德"]),
    ("银行理财爆雷，储户连夜排队取钱，社交媒体恐慌扩散", "asset_bubble", ["挤兑", "银行", "存款", "恐慌"]),
    ("食品安全丑闻后，消费者集体抵制该品牌，销量暴跌", "food_safety", ["抵制", "召回", "奶粉", "丑闻"]),
    ("房价涨到年轻人买不起，躺平情绪蔓延，社会矛盾加剧", "housing_land", ["住房", "房价", "租金", "拆迁"]),
    ("大量移民涌入城市，本地人排外情绪上升，发生暴力冲突", "immigration_identity", ["骚乱", "移民", "排外", "排华"]),
]
GATE_CASE = "量子计算突然商业化，围棋选手集体改行做芯片设计"  # 库中无对应事件


def run(query):
    p = subprocess.run(
        [sys.executable, r"E:\历史知识库\scripts\search_events.py", query, "--top", "5", "--json"],
        capture_output=True, text=True, encoding="utf-8", timeout=300,
    )
    if p.returncode != 0:
        return {"error": p.stderr[-500:]}
    try:
        return json.loads(p.stdout)
    except json.JSONDecodeError:
        return {"error": "json parse fail: " + p.stdout[-300:]}


def main():
    print("=" * 70)
    print("验收测试：检索质量 + 三维打分 + 闸门")
    print("=" * 70)
    for query, expect_theme, keywords in CASES:
        r = run(query)
        top = r.get("top", [])
        if not top:
            print(f"\n[FAIL] {query[:30]}... -> 无结果")
            continue
        t1 = top[0]
        theme_ok = t1["theme"] == expect_theme or any(k in (t1["title_zh"] or "") for k in keywords)
        has3d = all(k in t1 for k in ("struc", "situ", "react", "verdict"))
        print(f"\n[{ 'PASS' if theme_ok and has3d else 'WARN'}] {query[:34]}")
        print(f"  #1: {t1['title_zh']} ({t1['year']}) theme={t1['theme']} sim={t1['sim']} "
              f"结构={t1['struc']} 情境={t1['situ']} 反应={t1['react']} -> {t1['verdict']}")
        for o in top[1:3]:
            print(f"  #{o['rank']}: {o['title_zh']} ({o['year']}) sim={o['sim']} -> {o['verdict']}")
    print("\n" + "=" * 70)
    print("闸门案例（应输出'无可靠类比'）")
    print("=" * 70)
    r = run(GATE_CASE)
    top = r.get("top", [])
    if not top:
        print(f"[FAIL] {GATE_CASE} -> 无结果")
        return 1
    t1 = top[0]
    print(f"  #1: {t1['title_zh']} ({t1['year']}) sim={t1['sim']} "
          f"结构={t1['struc']} 情境={t1['situ']} 反应={t1['react']} -> {t1['verdict']}")
    gate_ok = all(o["verdict"] == "无可靠类比" for o in top) or t1["sim"] < 0.40
    print(f"  闸门判定: {'PASS（不硬凑）' if gate_ok else 'WARN（top-1 sim 仍偏高，需人工复核）'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
