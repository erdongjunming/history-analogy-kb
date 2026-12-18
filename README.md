# 历史知识库（History Analogy KB）

给定一个案例描述，从近现代（1800 后）历史事件中检索结构/情境/反应相似的记录，拆解群众反应（可观测行为 + 情绪表达，标注记载者），解释因果链，**不做预测**。

## 架构

```
E:\历史知识库\
├── data\
│   ├── history.db          # SQLite: events + events_fts + 触发器
│   ├── themes.json         # 12 个结构性主题簇
│   ├── expand_search_*.json # 扩库搜索材料（a~g + boost）
│   ├── manifest.json       # 12 主题 x 18 事件候选清单
│   └── extracted_parallel.jsonl # 抽取审计日志
├── scripts\
│   ├── init_db.py          # 建库
│   ├── extract_events.py   # 搜索结果 -> LLM 抽取 -> 入库（单进程，原管线）
│   ├── extract_parallel.py # 同上，4 进程并行版（推荐，支持主题提示）
│   ├── embed_events.py     # bge-m3 向量化
│   ├── search_events.py    # 向量 + FTS5 混合检索，top-k 带三维启发式打分
│   ├── dedupe_events.py    # 按 title+theme 去重
│   └── acceptance_test.py  # 5 案例检索 + 闸门验收
└── README.md
```

## 数据源现状

- **web_search：主力通道**（Hermes 独立外网通道，标题+摘要作为抽取材料）
- **维基百科：不可达**（校园网 DNS 解析失败，IP 直连超时，需代理）
- **必应（cn.bing.com）：可用但质量差**（SEO 垃圾 + 查询截断，不用于建库）
- **百度百科 403、Sogou/360 反爬、DuckDuckGo 不可达**——均不可用
- 抽取质量已实测：行为证据可细到"150 人排队/420 亿美元 24h 提款"粒度

## 事件 schema

| 字段 | 说明 |
|---|---|
| title_zh / title_en | 事件名 |
| domain / theme | 领域 + 主题簇 key |
| start_year / end_year | 时间 |
| country / region | 地点 |
| trigger | 触发：什么变了 |
| actors | 参与群体 JSON |
| reaction_types | 反应类型 JSON（请愿/罢工/抢购/挤兑/骚乱/抵制/舆论发酵...） |
| reaction_intensity | 1-5（1=零星，3=地区性，5=跨地区大规模且引发制度变化） |
| behavioral_evidence | 可观测行为的具体证据（引用材料细节） |
| emotional_tone | 情绪表达 |
| who_recorded | 记载者：官方/媒体/亲历者/学术/混合 |
| outcome | 结果：谁赢了、代价 |
| mechanism | 机制层：为什么群众这么反应 |
| causal_chain | JSON: trigger -> mechanism -> reaction -> outcome |
| sources | 来源 JSON（url + title） |
| source_credibility | 一手/二手/学术 |
| confidence | 0-1 |

## 主题簇（12 个）

tech_unemployment 技术性失业恐慌 · asset_bubble 资产泡沫与挤兑 · trust_collapse 公共信任崩塌与抵制 · economic_refuge 经济下行期的体制避险 · labor_protest 劳工抗议与罢工 · housing_land 土地与住房矛盾 · inflation_hoarding 通胀与抢购囤积 · immigration_identity 移民与身份焦虑 · info_manipulation 舆论操控与谣言传播 · public_health 疫情与公共卫生恐慌 · youth_crisis 青年困境与代际冲突 · food_safety 食品安全与消费抵制

## 用法

```bash
# 建库
python scripts/init_db.py

# 抽取（输入格式见 extract_events.py docstring；大文件用并行版）
python scripts/extract_parallel.py data/xxx_search.json

# 向量化（需要 Ollama + bge-m3）
python scripts/embed_events.py

# 检索（top-5 带三维打分）
python scripts/search_events.py "AI 取代客服，大量年轻人失业焦虑" [--top N] [--json]

# 去重 / 验收
python scripts/dedupe_events.py
python scripts/acceptance_test.py
```

## 检索输出（三维打分）

- **结构相似**：trigger+mechanism+causal_chain 切片 vs 查询
- **情境相似**：title+国家+地区+年代+参与群体 切片 vs 查询
- **反应相似**：reaction_types+行为证据+情绪 切片 vs 查询
- 闸门：任一维 ≤2、三维平均 <3、或综合 sim <0.45 → 判定"无可靠类比"，不硬凑
- 三维分是启发式参考，最终判定由 history-analogy profile 的人格层做机制层复核

## 嵌入

- 模型：bge-m3（Ollama，端口 11435，1024 维）
- 云端嵌入（智谱 embedding-3 / 阿里 text-embedding-v4）目前均欠费不可用

## 当前规模

- 265 个事件，12 个主题全覆盖（每主题 15–37 个），1811–2024
- 全部带 1024 维向量；置信度 ≥0.7 占 96%，来源以二手材料为主、学术 36、一手 7
- 数据源：web_search 搜索结果（部分带正文摘录），维基百科因校园网封锁不可达

## 输出口径

- 类比对照表 + 因果解释
- **明确不给预测**，只做条件性反例说明（哪些差异会让类比失效）
- 找不到高相似度事件时输出"无可靠类比"，不硬凑
- 反应分两层（可观测行为 / 情绪表达），标注记载者
