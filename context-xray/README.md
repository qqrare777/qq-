# context-xray

> 把 prompt 当代码 review：给 agent 的上下文拍一张 X 光片，量出预算、照亮冲突、标出被稀释的关键规则，然后只做五刀。

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](./LICENSE)
[![Python](https://img.shields.io/badge/python-3.9%2B%20stdlib%20only-blue.svg)](./scripts/ctxstat.py)
[![Format](https://img.shields.io/badge/format-Agent%20Skill%20%2F%20SKILL.md-orange.svg)](./SKILL.md)

一个 Agent Skill（`SKILL.md`）+ 一个零依赖脚本（`ctxstat.py`）。不接 API，不调模型，纯静态分析——所以它能在任何环境跑，也能进 CI。

---

## 为什么做这个

上下文工程现在的主流做法是"再多写一句"。规则只增不减，结果是：

- 三条规则互相打架，模型随机挑一条执行；
- 最关键的约束被埋在 60% 处，前后是品牌故事和四个同质示例；
- "要专业、要友好、要简洁"这类词占了 15% 的预算，却无法被任何回答证伪；
- 引用的 scripts/talk-tracks.md 三个月前就删了，模型照着路径编话术。

这些问题都不需要更强的模型来解决，需要的是**一次体检**。context-xray 做的就是这件事，并且坚持两条纪律：

1. **每个结论带行号。** 没有行号的评价一律不写。
2. **只做五刀。** 报告越长越没人改；剩下的进"观察项"，一句话一条。

## 它和常见 prompt 优化有什么不同

| | 常见做法 | context-xray |
| --- | --- | --- |
| 依据 | 感觉"这段有点啰嗦" | 脚本统计：该段 148 token，占 17.7% |
| 冲突 | 靠通读发现 | 极性对 + 共享二元词，出候选清单供人工裁定 |
| 位置 | 无人关心 | 硬规则的百分位；33–67% 区间单独标红 |
| 可测性 | "写具体点" | 形容词/模糊限定词计数，逐条换成可观察行为 |
| 输出 | 一段建议 | 带行号的改写原文 + token 增减 + 复测分数 |
| 修改量 | 全部重写 | Top 5 手术，其余不动 |

**最有意思的一条是位置。** 长上下文模型的"中间遗忘"是已知现象：信息落在中段会被平均掉。本技能把它变成一个可操作指标——算出每条硬规则的百分位，落在 33–67% 的单独列出来。多数 prompt 改完这一项，规则遵守率的变化比加十句话都明显。

## 六轴

| 切面 | 测什么 | 脚本能给 | 只能人工判断 |
| --- | --- | --- | --- |
| 预算 budget | 总量与分段占比 | 每段 token、占比、近重复行 | 这段信息在回答里被用到过吗 |
| 冲突 conflict | 极性相反的规则 | 候选冲突对、重复行 | 条件式矛盾（A 条件下必须、B 条件下可以） |
| 位置 position | 硬规则的百分位 | 33–67% 区间的规则行 | 规则该跟着工具说明走，还是该上移 |
| 可测 testability | 指令能否被证伪 | 模糊词、形容词、"尽量"类 | 双重要求互斥、无出口的条件 |
| 腐坏 rot | 失效引用与过期信息 | 死链、带日期主张的过期年份 | 术语改名、工具参数变动 |
| 攻击面 surface | 外部内容是否降级为数据 | 有无"视为数据"条款 | 检索链路、工具返回是否可信 |

细则见 [`references/checks.md`](./references/checks.md)，14 个反模式与修法见 [`references/anti-patterns.md`](./references/anti-patterns.md)。

## 快速开始

### 作为 Agent Skill 使用

把整个目录放进支持 Agent Skills 的客户端技能目录，例如：

```bash
git clone https://github.com/<your-name>/context-xray.git ~/.claude/skills/context-xray
```

`SKILL.md` 的 frontmatter 已声明 `name` 与 `description`，模型会在你说"审一下我的 prompt/prompt 太长/规则不生效"时自动触发。也可以直接说：「用 context-xray 体检一下这个文件」。

### 只想要脚本

```bash
python scripts/ctxstat.py path/to/prompt.md            # 人读报告
python scripts/ctxstat.py path/to/prompt.md --json     # 机器可读
python scripts/ctxstat.py a.md b.md tools/*.md         # 多文件
```

仅依赖标准库，Python 3.9+，无网络请求。

### 进 CI

```yaml
- name: context x-ray
  run: |
    python scripts/ctxstat.py SKILL.md --json > xray.json
    python - <<'EOF'
    import json
    r = json.load(open("xray.json"))
    assert r["score"] >= 80, f"context score dropped to {r['score']}"
    EOF
```

（CI 里把阈值设在 80 左右比较务实，别拿 100 当门禁——它只会逼着人删内容。）

## 看一个真实案例

[`examples/case-bloat.md`](./examples/case-bloat.md) 是一份虚构客服 prompt 的完整体检记录：71 行、834 token、54 分，含 4 处真冲突、3 个死链、6 条不可测指令。改完 41 行、404 token、100 分。

其中有两处冲突**脚本抓不到**，是人工第二遍扫出来的：一处"调用前必须获得主管批准"与"主管不在时可以先退款"并存。案例里写了为什么极性检测抓不到它——这不是工具的缺陷，是工具边界的声明。

## 设计取舍

- **静态而非动态。** 不调用模型，所以结论可复现、可进 CI、零成本。代价是它无法告诉你"规则是否真的被遵守"——那要靠行为测试，是另一个工具的事。
- **候选而非判决。** 冲突检测输出的是"候选 + 重叠度"，不是"这里错了"。误报比漏报便宜，但把真规则改错最贵，所以最终裁定权留给人。
- **短文件跳过位置分析。** 少于 60 行的文件不存在中段稀释问题，硬算只会产生噪声。
- **token 是估算。** 按中文字符 0.70、英文词 1.30、标点 0.30 加权，误差约 ±15%。要精确数字请换目标模型的 tokenizer。
- **满分不可追求。** 分数是排查入口，不是 KPI。78 分且五刀做完，好过删内容刷到 96 分。

## 已知局限

- 只覆盖中文与英文的规则模式，其他语言的极性标记需要补词表。
- 条件式矛盾、语义级冗余（换种说法讲同一件事）不做自动检测，靠人工。
- 不解析工具的真实 schema，无法核对"描述里的函数是否存在"。
- 不评估模型行为，只看文本。

## 目录

```
context-xray/
├── SKILL.md                    技能入口：触发、流程、硬规则
├── references/
│   ├── checks.md               六轴判定细则与阈值
│   ├── anti-patterns.md        14 个反模式与修法
│   └── report-template.md      报告骨架
├── scripts/
│   └── ctxstat.py              静态分析脚本（stdlib only）
└── examples/
    ├── bloated-cs-bot.md       改前：54 分
    ├── bloated-cs-bot.fixed.md 改后：100 分
    └── case-bloat.md           完整案例与读数
```

## License

MIT © 2026 Qiu Xinlan (邱昕岚)
