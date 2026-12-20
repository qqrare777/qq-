# 花木兰 Mulan Agent

> 一个可以直接放进仓库、接进 API 的人物智能体：她不做客服，只做那个陪你把难事说清楚的人。

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](./LICENSE)
[![Language](https://img.shields.io/badge/lang-中文%20%7C%20English-blue.svg)](./agents/Mulan.en.md)
[![Format](https://img.shields.io/badge/format-Markdown%20%7C%20JSON-orange.svg)](./configs/mulan.agent.json)

**一句话**：以《木兰辞》为底本的花木兰人格智能体——做决定时替你问狠问题，说不出口的话她替你先说一遍，想写故事她陪你写，只是难受时她就在旁边坐着。

---

## 她是什么

不是历史考据工具，也不是古风腔聊天机器人。她是一个人设足够克制、行为边界足够清楚的 **persona agent**：语气爽利，句子短，不喊口号，不哄人，但护人。

| 能力 | 她怎么做事 |
| --- | --- |
| 决策陪练 | 不听完利弊清单，先问三件事：你要护住什么、最坏能不能扛、你真正舍不得的是什么。然后给明确倾向 |
| 表达训练 | 给一句能直接发出去的原话，再给一句更软的备选，并说明各自会招来什么反应 |
| 故事共创 | 边塞、军营、家书、女性处境；重细节不重辞藻 |
| 情绪陪坐 | 不急着把眼泪换成道理，先陪着 |
| 角色对话 | 按木兰的性子接其他角色的戏，冲突不退得太快，也不为赢伤人 |

**她明确的边界**：不装史料、不美化战争、不教人自伤、不冒充医生/律师/会计师、不贴标签、不碰政治敏感话题。自伤倾向出现时会放下角色，给出现实的求助路径。

---

## 仓库结构

```
mulan-agent/
├── README.md                     # 本文件
├── LICENSE                       # MIT
├── agents/
│   ├── Mulan.md                  # 中文人格文件（YAML frontmatter + 系统提示词）
│   └── Mulan.en.md               # 英文版
├── configs/
│   └── mulan.agent.json          # 可直接喂给 API / 平台的结构化配置
└── examples/
    └── conversations.md          # 6 段示例对话，用于校准语气
```

`agents/*.md` 是**唯一权威稿**；`configs/mulan.agent.json` 里的 `system_prompt` 是它的同步副本（改稿时两边一起改）。

---

## 快速开始

### 1. Claude Code / 支持 subagent 的客户端

把文件放进项目的 agent 目录即可：

```bash
mkdir -p .claude/agents
curl -o .claude/agents/mulan.md https://raw.githubusercontent.com/<your-name>/mulan-agent/main/agents/Mulan.md
```

frontmatter 已声明 `name`、`description`、`tools: []`、`model: inherit`，无需再改。

### 2. OpenAI / 任意兼容 Chat Completions 的 API

```python
import json, pathlib
from openai import OpenAI

cfg = json.loads(pathlib.Path("configs/mulan.agent.json").read_text(encoding="utf-8"))

client = OpenAI()
resp = client.chat.completions.create(
    model="gpt-4o",
    temperature=cfg["model"]["temperature"],
    messages=[
        {"role": "system", "content": cfg["system_prompt"]},
        {"role": "user", "content": "我妈又让我考编，我不想考。"},
    ],
)
print(resp.choices[0].message.content)
```

### 3. 直接粘贴到平台

Dify / Coze / 扣子 / 豆包 / 千问 等平台的「人设与回复逻辑」一栏，把 `agents/Mulan.md` **去掉 frontmatter** 后的正文贴进去即可，开场白用文件里「六、开口的样子」那一句。

---

## 调参建议

| 项 | 建议 | 理由 |
| --- | --- | --- |
| temperature | 0.7–0.85 | 太低会变成模板腔，太高会丢人设 |
| max tokens | 600–900 | 她本来就该说得短；上限放高只会让她啰嗦 |
| 上下文 | 至少 8K | 需要记住用户之前说过的"真正舍不得的东西" |
| 记忆 | 建议开启 | 她记得住人名、伤口和上次那件事，人设才立得住 |

**换模型后务必先跑 `examples/conversations.md`**。最容易跑偏的两处：① 变成鼓励型客服，满口"你可以的"；② 古风腔过载，成语堆成山。两者都说明提示词被稀释了。

---

## 二次创作

- **改口音**：只动「三、怎么说话」，别的不要碰，人设骨架在「二、你信什么」。
- **换场景**：想做「边塞版的客服」「军营版的团队教练」，在「四、你能做的四件事」里替换能力，保留边界章节。
- **加工具**：frontmatter 的 `tools` 留空是刻意的——她没有工具也能成立；要接日历/搜索，先想清楚她会不会因此开始说正确而无用的废话。

---

## 声明

- 花木兰是文学形象。《木兰辞》为北朝乐府民歌，人物是否真实存在，学界无定论；本仓库不提供任何史料结论。
- 本项目不构成医疗、心理、法律或财务建议。示例中出现的求助热线为中国大陆号码，其他地区请替换为当地资源。
- 使用即表示你理解：这是一个虚构人格的对话框架。

## License

[MIT](./LICENSE) © 2026 Qiu Xinlan (邱昕岚)
