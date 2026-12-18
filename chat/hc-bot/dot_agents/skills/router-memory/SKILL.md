---
name: router-memory
description: 维护 hc-bot Router 的长期记忆与本机历史 Journal：结构、元数据、检索、写入判断与更新。用于记录偏好、机器与服务、项目、研究、维护信息，以及用户纠正或“更新记忆”。活跃任务用 router-active-tasks；sleep 与 deep-sleep 整合用 router-memory-sleep。仅处理本工作区的记忆，不整理业务项目的实现知识。
---

# Router 长期记忆

记忆保留影响下次派发、授权判断或避免重犯的稳定事实。实现过程留在报告。

## 结构

工作区根目录为本 skill 目录的 `../../..`。

| 位置 | 内容 | 纳入检索 |
| --- | --- | --- |
| `memory.md` | 常用约束与授权边界 | `--all` |
| `memory/infrastructure/` | 机器 `machines.md`、共享服务、网络与系统维护 | 是 |
| `memory/projects/<id>/` | `index.md` 定位，专题页区分开发、部署、回退与证据 | 是 |
| `memory/knowledge/` | 跨项目工具、排障与研究 | 是 |
| `memory/user/` | 偏好、反馈、背景及适用范围 | 是 |
| `.local/journal/YYYY-MM-DD.md` | 当时的选择和缘由 | 仅 `--journal` |
| `.local/tasks/` | 活跃任务（短期），见 [router-active-tasks](../router-active-tasks/SKILL.md) | 是（短期） |
| `~/.local/share/hc-bot/reports/<任务目录名>/` | 已验收报告归档（不含二进制、构建产物、凭据） | 不在仓库 |

角色职责与契约见 [AGENTS.md](../../../AGENTS.md)、[protocol.md](../../../bots/_shared/protocol.md)；各角色 `MEMORY.md` 由 `curator` 维护。

- 按派发单元划分主题，不强求一项目一目录；仅在维护入口、回退或授权边界独立且合记妨碍定位时拆页。
- 每项事实仅保留一份主记录，其余位置链接过去并说明关系；有关联不代表共享配置、授权或已联调。
- 所有长记忆按主题分段归并存放，不按时间逐条追加，正文不写加入日期。
- 不预建空目录，不为单次任务建项目；报告引用指向 `reports/`，临时报告的迁移只提草案。

## 主题文件元数据

```markdown
---
type: infrastructure | project | knowledge | user
keywords:
- 用户可能用到的名称
- 常用别名、简称
verified: 2026-11-23
source: hc 查询 / 用户确认 / Worker 报告经 Router 阅读 等
---
```

- 四个字段固定，且只有这四个；字段名为英文，值可用中文。`type` 与所在目录一致。
- `keywords` 只列常用名称和别名，每项都是字符串。数字等易被 YAML 转型的词加引号。
- `verified` 为核实日期 `YYYY-MM-DD`；未核实写 `null`，原因放进 `source`。只在复核整页后更新页级日期。拆页未独立复核时写 `null`，原页日期保留在 `source`。局部纠正把来源和适用范围写在相关句旁，不替其他条目背书。

## 定位

```bash
s=.agents/skills/router-memory/scripts/search.sh
$s Langfuse
$s --project ai-service --show 'Task 归组'
$s --all 旧称 新称
$s --journal --since 2026-12-17 --until 2026-12-18 --show 搁置
```

- 查事实用名称、别名或判断词。每次从 Markdown 重建小节，多个词取并集，不解析整句。默认按命中行列小节，短期任务单列，每项一次。`--show` 展开相关小节及页级出处，任务详情用 `tasks.sh show`。页级日期不替代条目时间；仅文件名或别名命中只能定位，换具体词读正文和边界。
- `--project` 限项目目录。`--all` 补子串和出处反查（仅定位），未限范围时还查根入口、角色和已结束任务，不含 Journal 和草案。`memory/environment/` 旧文件是只读兼容链接。脚本不可用时 `rg -e 关键词 memory/`，另查任务。
- 接续先用 [tasks.sh](../router-active-tasks/SKILL.md) 按稳定 ID、Router、Worker 查；只说“昨天”时先列未结束任务，跨 Router 消歧。按本机日历界定日期，再用历史或[会话时间窗](../router-retro/references/collection.md)核对原始事件。不要用文件修改时间、页级核实日或最近一条猜任务。多项可能时问项目或任务名。终端状态用 `hc machine ls`、`hc ls`、`hc get` 核实，业务状态交 Worker。

## 本机历史 Journal

用户问当时为什么这样决定时，按新加坡日期查 `--journal`，含起日、不含止日。没有记录不表示没发生。去掉日期查同一对象或回查原会话，说明实际日期与缺口，引用日文件、小节和原会话行号。历史命令不执行，旧决定不证明现状、授权或任务仍在办。撤权、忘记规则同样适用。

白天负责 Router 在用户明确转向、搁置或纠正且理由值得回查时，按原事件日手动追加。先按对象和出处查重，按下方快照流程用 `mode=journal`、`path=.local/journal/YYYY-MM-DD.md`。新文件首行 `# YYYY-MM-DD（新加坡时间）`，保留已有全文并另起 `## 对象与取舍`，写事件时间、当时理由和未证实之处，另起 `出处：` 写会话及行号或步骤、必要的任务 ID 或报告位置。冲突重读，改口另记并指回原条。不存敏感信息、原始对话或工作进度。仅本机使用，目录 0700、文件 0600，不提交、不同步。定时流程不写 Journal。

## 写入判断

收到纠正、决定或交付时就问：下次遇到什么条件，该怎么做，依据在哪？白天、复盘和夜间都按**下次能独立做出的判断**逐条取舍。一次实测也可以入选。已核实的局部事实不用等整项验收。

1. 沿任务核对原始要求、纠正、交付和复审，查引用报告的例外、未测项和失败样例。同一报告里的入口、决定和验证陷阱分别看。例如样本回读要精确比对，不代表已经记过评测输入要排除标注。只记有证据、会改变下次做法的部分，不凑数。
2. 写明对象、环境或版本、做法、原始时间和出处。定位到会话与步骤、现场查询或稳定报告。可直接保留有价值且不敏感的必要短摘录及来源，不归档对话，不留凭据、隐私或无关上下文。转发时间不能代替原始时间。
3. 区分用户决定和实际生效。短答回查选项，交互问答按[采集说明](../router-retro/references/collection.md)核对原题、答复、附言和后续改口。一次选择只管本次，长期决定也只适用于指定范围。助手解释和 Router 自拟要求不能当用户决定。业务状态由对应 Worker 核实，DONE 不证明验收、上线或授权。
4. 用 `search.sh --all 旧称 新称` 查主记录和已结束任务。按对象、环境和判断查重，不按报告链接或终端号。执行、复审和汇总重复提到同一事实只记一次。先逐条判定，再把同页改动合写。进度、待决和未决分歧留在任务里，必要时标 `[待核实：属性]`。旧摘要不能推翻明确纠正。只在当前动作依赖未明权限时问用户。

简单明确的单条由 Router 在既有权限内处理，常用偏好归根入口。跨主题或有争议的交独立复核，Pi 用 `agent_type: "memory-curator"`、`fork_turns: "none"`，agy 派 `curator`。仅角色使用的经验交 curator。每页只由一方写。手动可按本次许可原位纠正，不改历史证据。删除、迁移、全局规则和正式授权变更只列差异、理由和出处。

### 纠正、忘记与撤回

用户要求忘记时立即停用，列出受影响的入口与候选，不声称已物理删除。获准移除后只留不含旧值的出处和失效范围，不从早期材料重建。时间推移、报告失联不证明授权或禁令失效。

用户明确撤权时立即停止依赖旧许可。即使没有派发任务，接收消息的 Router 也要登记 `blocked`。只记对象、失效范围、原会话和步骤、待处理原文的位置，不复制敏感旧值。以下为虚构示例：

```bash
TASKS=.agents/skills/router-active-tasks/scripts/tasks.sh
$TASKS block --router t1 --object 蓝图 --scope 测试环境代确认 --source S18:42 --target 'memory.md#测试'
$TASKS search --status blocked
```

相同对象和出处用统一写法，脚本复用同一 ID，不换负责人。重复登记内容有冲突时先核对。每次沿用旧授权或代确认前，跨 Router 查上面全部 `blocked`，不加负责人或关键词过滤。命中同范围撤回或无法核实时不依旧许可行动；只有后续明确的新决定才能恢复。不得把待决撤回随完成任务清掉。夜间发现漏记只报阻塞，交负责 Router 补登记，交接未成功不得回执。

### 落盘与核对

在仓库根目录按目标检查 `git status --short -- 路径`、`git diff --cached -- 路径` 和 `git diff -- 路径`。手动用 `manual`。定时只用 `night` 写主题，按以下边界判断：

- 已跟踪的有效主题允许无冲突的局部更新，包括已有未暂存改动的页面。基于工作稿拟写，保留用户改动和删除位置，不改用户纠正，不用追加相反说法绕过冲突。目标有暂存、合并冲突、正在编辑、差异重叠或语义不明时留草案。
- 独立项目的身份、入口和范围有充分证据，查重确认既无主记录也无删除意图，才可新建 `memory/projects/<id>/index.md`。目标在 HEAD、索引和磁盘均不存在且未被忽略。新页仍未跟踪，后续夜间不能续改。夜间不改根入口，不自动恢复已删页。

每个目标单独读写。`$snapshot`、`$candidate` 用本人独占临时目录下的不同文件。切换路径或模式重新读，保留清单自己的快照到最后。以下示例分两步执行：

```bash
umask 077
mw() { uv run --no-project --script scripts/memory_write.py "$@"; }
mode=night
path=memory/projects/example/index.md
mw "$path" --mode "$mode" --read > "$snapshot" || exit 1
version=$(uv run --no-project python -c 'import json,sys; print(json.load(sys.stdin)["version"])' < "$snapshot") || exit 1
```

依据 JSON 的 `content` 拟完整 UTF-8 候选，缺页为 `null`。新建也用返回的 `version`。复核来源、权限和候选差异后执行：

```bash
mw "$path" --mode "$mode" --expect "$version" < "$candidate" || exit 1
```

- 脚本按目标加短锁，核对版本并校验主题。夜间另查 HEAD、索引和工作稿行差异。锁不约束外部编辑器，无跨文件事务。脚本不判断语义、授权或隐私。写后核对实际内容、差异、来源、别名、链接和敏感信息，新页也要读回。失败可能已落盘，先停写，重读重判，不刷新版本套旧候选。
- 手动 Git 操作遵守当次授权，不夹带原暂存内容。夜间不暂存、不提交、不推送。
- 任务只用 [tasks.sh](../router-active-tasks/scripts/tasks.sh)。按稳定 ID 核对负责人和内容，不靠 Git 判断。根据先前读到的任务执行 `update`、`status` 或获准的 `delete` 时带 `--expect` 和原文件 SHA256。夜间只凭确定的收尾证据补记状态，不接管在办任务。

### 私有草案

两个定时任务共用 `.local/memory-drafts.md`，按上面的读写步骤用 `mode=drafts` 和该固定路径。仅本人读写，权限 0600，Git 忽略且未跟踪。清单正文不进事实检索、命令参数、日志或报告正文。白天 `search.sh --all` 找不到项目时可据清单回查来源，不凭草案行动。

只留已核实但暂不能写的目标、拟写句、原始出处和卡点。下轮先重查来源、撤回和主记录，再结合新材料判断。限制解除且本轮有权才写。已覆盖、被取代或明确否决的移出。重复、进度、猜测不入清单，忘记或撤权立即按上文处理，清单中相关内容也停用，不排队。没有新依据且不影响当前任务，不反复询问。

正式写入核实后，清单有变化才按最初读入版本写回完整清单，清空用空文件。清单冲突不覆盖。失败处理见 [router-memory-sleep](../router-memory-sleep/SKILL.md)。

## 汇报

分别说明任务验收和记忆落盘结果。列出改动路径和待核实项。仅有草案时说“尚未写入”，没有变化时说“无需更新记忆”。
