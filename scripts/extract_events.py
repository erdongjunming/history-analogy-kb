#!/usr/bin/env python3
"""从搜索结果抽取结构化事件并入库。
用法: python extract_events.py <search_json> [--theme-map 文件]
输入 search_json: [{"query":..., "theme":..., "results":[{title,url,desc}]}]
"""
import json
import os
import re
import sqlite3
import sys
import time
import urllib.request
import urllib.error

ENV = r"D:\Hermes Agent\home\.env"
DB = r"E:\历史知识库\data\history.db"
THEMES = r"E:\历史知识库\data\themes.json"

PROMPT = """你是历史事件结构化抽取器。根据给定材料，抽取一个历史事件的结构化字段。只输出一个 JSON 对象，不要任何解释。

主题簇列表（theme 必须从里面选一个 key）：
{themes}

材料：
{text}

输出 JSON schema：
{{
  "title_zh": "中文事件名",
  "title_en": "英文事件名或null",
  "domain": "social|economic|political",
  "theme": "主题簇key",
  "start_year": 整数,
  "end_year": 整数或null,
  "country": "国家",
  "region": "地区或null",
  "trigger": "触发事件：什么变了（一句话，具体）",
  "actors": ["参与群体1", "参与群体2"],
  "reaction_types": ["从这些里选：请愿,罢工,抢购,挤兑,骚乱,逃亡,抵制,舆论发酵,投票,囤积,抗议,迁徙,罢市,集会"],
  "reaction_intensity": 1到5的整数,
  "behavioral_evidence": "可观测行为的具体描述，引用材料里的细节（谁做了什么、规模、持续时间）",
  "emotional_tone": "情绪：愤怒/恐慌/希望/麻木/不信任/焦虑等，可多个",
  "who_recorded": "官方|媒体|亲历者|学术|混合",
  "outcome": "结果：谁赢了、代价是什么",
  "mechanism": "机制层：为什么群众会这么反应（利益受损/信息不对称/组织成本低/情绪传染/生存威胁），选最主要的并解释",
  "causal_chain": {{"trigger": "...", "mechanism": "...", "reaction": "...", "outcome": "..."}},
  "source_credibility": "一手|二手|学术",
  "confidence": 0.0到1.0,
  "notes": "材料不足或不确定的地方"
}}

规则：
- 材料没提到的字段填 null，绝对不要编造。
- behavioral_evidence 必须来自材料里的具体描述，不能是概括。
- reaction_intensity: 1=零星个体, 2=小范围, 3=地区性, 4=全国性, 5=跨地区大规模且引发制度变化。
"""


def load_env():
    keys = {}
    with open(ENV, encoding="utf-8", errors="ignore") as f:
        for line in f:
            if "=" in line and not line.strip().startswith("#"):
                k, v = line.strip().split("=", 1)
                keys[k] = v
    return keys


def load_themes():
    with open(THEMES, encoding="utf-8") as f:
        return json.load(f)["themes"]


def call_deepseek(keys, prompt):
    key = keys["DEEPSEEK_API_KEY"]
    base = keys.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com/v1").rstrip("/")
    body = {
        "model": "deepseek-v4-flash",
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.1,
        "max_tokens": 3000,
        "response_format": {"type": "json_object"},
    }
    req = urllib.request.Request(
        base + "/chat/completions",
        data=json.dumps(body).encode(),
        headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"},
    )
    for attempt in range(3):
        try:
            r = json.load(urllib.request.urlopen(req, timeout=90))
            return r["choices"][0]["message"]["content"]
        except urllib.error.HTTPError as e:
            print(f"  HTTP {e.code}: {e.read().decode()[:200]}", file=sys.stderr)
            time.sleep(3)
        except Exception as e:
            print(f"  {type(e).__name__}: {str(e)[:200]}", file=sys.stderr)
            time.sleep(3)
    return None


def parse_json(text):
    if not text:
        return None
    text = text.strip()
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError:
        return None


def make_slug(ev, used):
    base = (ev.get("title_en") or ev.get("title_zh") or "event")
    base = re.sub(r"[^a-z0-9]+", "-", base.lower()).strip("-") or "event"
    base = base[:40]
    slug = f"{base}-{ev.get('start_year') or 'x'}"
    n = 2
    while slug in used:
        slug = f"{base}-{ev.get('start_year') or 'x'}-{n}"
        n += 1
    used.add(slug)
    return slug


def to_str(v):
    """LLM 偶尔把字符串字段返回成 list，统一归一化"""
    if v is None:
        return None
    if isinstance(v, list):
        return "、".join(str(x) for x in v)
    return str(v)


def main():
    search_path = sys.argv[1]
    with open(search_path, encoding="utf-8") as f:
        items = json.load(f)
    keys = load_env()
    themes = load_themes()
    theme_desc = "\n".join(f"- {t['key']}: {t['name_zh']}（{t['name_en']}）" for t in themes)
    theme_keys = {t["key"] for t in themes}

    conn = sqlite3.connect(DB)
    used = {r[0] for r in conn.execute("SELECT slug FROM events")}
    ok = fail = 0

    for item in items:
        query = item["query"]
        theme_hint = item.get("theme")
        results = item.get("results", [])
        material = "\n\n".join(
            f"[{i+1}] {r.get('title')}\n{r.get('desc')}" for i, r in enumerate(results)
        )[:6000]
        if len(material) < 150:
            print(f"SKIP (material too short): {query}")
            continue
        print(f"EXTRACT: {query} ({len(material)} chars)")
        raw = call_deepseek(keys, PROMPT.format(themes=theme_desc, text=material))
        ev = parse_json(raw)
        if not ev:
            print("  FAIL: no valid JSON")
            fail += 1
            continue
        if ev.get("theme") not in theme_keys:
            ev["theme"] = theme_hint or "trust_collapse"
        if not ev.get("title_zh"):
            print("  FAIL: no title")
            fail += 1
            continue
        ev["slug"] = make_slug(ev, used)
        sources = [{"title": r.get("title"), "url": r.get("url"), "type": "web"} for r in results]
        conn.execute(
            """INSERT INTO events (slug,title_zh,title_en,domain,theme,start_year,end_year,country,region,
            trigger,actors,reaction_types,reaction_intensity,behavioral_evidence,emotional_tone,who_recorded,
            outcome,mechanism,causal_chain,sources,source_credibility,confidence)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                ev["slug"], to_str(ev["title_zh"]), to_str(ev.get("title_en")), to_str(ev.get("domain", "social")), to_str(ev["theme"]),
                ev.get("start_year"), ev.get("end_year"), to_str(ev.get("country")), to_str(ev.get("region")),
                to_str(ev.get("trigger")), json.dumps(ev.get("actors") or [], ensure_ascii=False),
                json.dumps(ev.get("reaction_types") or [], ensure_ascii=False),
                ev.get("reaction_intensity"), to_str(ev.get("behavioral_evidence")), to_str(ev.get("emotional_tone")),
                to_str(ev.get("who_recorded")), to_str(ev.get("outcome")), to_str(ev.get("mechanism")),
                json.dumps(ev.get("causal_chain") or {}, ensure_ascii=False),
                json.dumps(sources, ensure_ascii=False), to_str(ev.get("source_credibility")), ev.get("confidence"),
            ),
        )
        conn.commit()
        ok += 1
        print(f"  OK: {ev['title_zh']} | {ev.get('theme')} | {ev.get('start_year')} | intensity={ev.get('reaction_intensity')}")
        time.sleep(1)

    conn.close()
    print(f"\nDONE ok={ok} fail={fail}")


if __name__ == "__main__":
    main()
