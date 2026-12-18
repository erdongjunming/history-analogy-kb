#!/usr/bin/env python3
"""为每个主题生成事件候选清单（排除库中已有事件）"""
import json
import os
import sqlite3
import sys
import time
import urllib.request
import urllib.error

ENV = r"D:\Hermes Agent\home\.env"
DB = r"E:\历史知识库\data\history.db"
THEMES = r"E:\历史知识库\data\themes.json"
OUT = r"E:\历史知识库\data\manifest.json"

PROMPT = """为"{theme_name}"（{theme_en}）主题生成 {n} 个近现代（1800 年后）真实历史事件，用于历史类比分析。

硬性要求：
1. 每个事件必须有明确年份、地点、参与群体、可观测的群众反应记录（请愿/罢工/抢购/挤兑/骚乱/抵制/抗议/集会/逃亡/囤积等）
2. 真实发生的事件，禁止虚构。中国或全球均可
3. 不要与以下已有事件重复：{existing}
4. 优先选择材料充足、因果链清晰的标志性事件
5. 排除“委员会成立”“研究报告发布”“法案通过”这类无群众行为的政策/学术事件——必须是群众有可观测行为反应的事件

输出 JSON 对象，格式：
{{"events": [{{"title_zh": "中文事件名", "title_en": "英文事件名或null", "year": 年份整数, "country": "国家", "query": "用于搜索的查询词，格式：年份 + 事件名 + 群众反应关键词"}}]}}

只输出 JSON，不要解释。"""


def load_env():
    keys = {}
    for line in open(ENV, encoding="utf-8", errors="ignore"):
        if "=" in line and not line.strip().startswith("#"):
            k, v = line.strip().split("=", 1)
            keys[k] = v
    return keys


def call(keys, prompt):
    req = urllib.request.Request(
        keys.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com/v1").rstrip("/") + "/chat/completions",
        data=json.dumps({
            "model": "deepseek-v4-flash",
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.4,
            "max_tokens": 16000,
            "response_format": {"type": "json_object"},
        }).encode(),
        headers={"Authorization": "Bearer " + keys["DEEPSEEK_API_KEY"], "Content-Type": "application/json"},
    )
    for attempt in range(3):
        try:
            r = json.load(urllib.request.urlopen(req, timeout=120))
            return r["choices"][0]["message"]["content"]
        except urllib.error.HTTPError as e:
            print(f"  HTTP {e.code}: {e.read().decode()[:150]}", file=sys.stderr)
            time.sleep(3)
        except Exception as e:
            print(f"  {type(e).__name__}: {str(e)[:150]}", file=sys.stderr)
            time.sleep(3)
    return None


def parse(text):
    if not text:
        return []
    import re
    m = re.search(r"\[.*\]", text, re.S)
    if not m:
        # 模型有时包成 {"events":[...]}
        m = re.search(r"\{.*\}", text, re.S)
        if not m:
            return []
        try:
            d = json.loads(m.group(0))
            for v in d.values():
                if isinstance(v, list):
                    return v
        except Exception:
            return []
    try:
        return json.loads(m.group(0))
    except Exception:
        return []


def main():
    conn = sqlite3.connect(DB)
    existing = [r[0] for r in conn.execute("SELECT title_zh FROM events")]
    conn.close()
    existing_str = "、".join(existing)
    themes = json.load(open(THEMES, encoding="utf-8"))["themes"]
    keys = load_env()

    only = set(sys.argv[1:]) if len(sys.argv) > 1 else None
    if only:
        themes = [t for t in themes if t["key"] in only]
        print(f"only themes: {only}")

    result = []
    for t in themes:
        print(f"GEN {t['key']} ...", flush=True)
        raw = call(keys, PROMPT.format(
            theme_name=t["name_zh"], theme_en=t["name_en"], n=18,
            existing=existing_str,
        ))
        evs = parse(raw)
        for e in evs:
            e["theme"] = t["key"]
        result.extend(evs)
        print(f"  -> {len(evs)} events", flush=True)
        time.sleep(1)

    if only and os.path.exists(OUT):
        old = json.load(open(OUT, encoding="utf-8"))
        old = [e for e in old if e.get("theme") not in only]
        result = old + result
    json.dump(result, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"\nDONE total={len(result)} -> {OUT}")


if __name__ == "__main__":
    main()
