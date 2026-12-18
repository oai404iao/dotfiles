---
name: router-active-tasks
description: 维护 hc-bot Router 的活跃任务索引 .local/tasks/（派发任务的地址、负责 Worker、进度与阻塞）。用于新增、检索、更新、清理活跃任务记录；记录格式与 tasks.sh 命令以本 skill 为准。
---

# 活跃任务

`.local/tasks/<id>.md` 是短期记忆，记录会变化的进度：未提交、未推送、未部署、未安装、待联调、待用户决定。只记 hc 查不到的任务地址、负责 Worker、用户要求要点、已核实进度、阻塞与下一步；不记实现结论与验收证据（报告里有）。终端状态以 `hc ls` / `hc get` 为准。Router 直接维护，不提交（目录已被 Git 忽略）。

本机只维护 `.local/tasks/` 一份。迁移后 `memory/active-tasks/` 是兼容软链，不在旧路径另建目录。若两处各有独立目录，先核对差异，不覆盖或合并。

## 记录格式

```markdown
---
id: task-<唯一编码>
type: active
router: t94
workers:
- t126
status: working
keywords:
- pi
- 模型配置
verified: null
source: 用户消息、Worker 汇报
---
# Pi 模型配置

- 用户要求：<用户原话要点，不加范围与验收>
- 工作目录：<绝对路径>
- 进展与下一步：<事实、阻塞与报告链接>
```

- `id` 是脚本生成的稳定唯一编码，与 hc 终端编号无关，文件名与 ID 一致。
- `router` 为负责 Router 地址，未指定时为 `null`；`workers` 是 Worker 地址列表，无 Worker 时为 `[]`。换人或接手时更新这些字段，不改 ID。
- `status` 是人工登记的任务进度：`pending`、`working`、`blocked`、`done`、`cancelled`；未核实用 `unknown`，不等同于 hc 终端实时状态。
- `keywords` 为 YAML 列表，与主题文件同一格式。`verified` 只在真实核实时更新，未核实为 `null`；改记录本身不代表重新核实。

## 命令

通过 `.agents/skills/router-active-tasks/scripts/tasks.sh`（参数见 `--help`）管理；写入规则与并发检查见 [router-memory](../router-memory/SKILL.md)：

```bash
TASKS=.agents/skills/router-active-tasks/scripts/tasks.sh
$TASKS add --title '模型配置' --router t94 --worker t126 --keyword pi --body-file ./task.md
$TASKS block --router t94 --object 蓝图 --scope 测试环境代确认 --source S18:42 --target 'memory.md#测试'
$TASKS search [--all] [--id <id>] [--router <addr>] [--worker <addr>] [--status <s>] [关键词...]
$TASKS show task-<编码>
$TASKS update task-<编码> --worker t127 --keyword pi --body-file ./progress.md --expect <sha256>
$TASKS status task-<编码> done --expect <sha256>
$TASKS delete task-<编码> --expect <sha256>
```

- `add`、`update`、`status` 显式指定状态时仅接受 `pending`、`working`、`blocked`、`done`、`cancelled`、`unknown`。
- 普通待决用 `add --status blocked` 新建记录，或用 `update <id> --status blocked` 更新已有任务，并在正文写明待决原因。
- `block` 只登记用户明确撤回的授权，即使没有任务也要登记。它按 `--object` 与 `--source` 生成稳定 ID；同 ID 范围冲突时报错，不接管原负责人。
- `search` 默认排除 `done` 与 `cancelled`；查历史加 `--all`，或显式指定 `--id` / `--status`。沿用旧授权或代确认前，须跨 Router 执行 `$TASKS search --status blocked`（不加 `--router` 或关键词过滤）。
- 基于先前核对结果执行 `update`、`status`、`delete` 时，传 `--expect <原文件 SHA256>` 防并发覆盖。
- `delete` 仅删除指定 ID 的任务文件，不停止 hc 终端或删除项目文件。

## 清理

任务已验收、取消或被替代后，先把仍有效的结论按 [router-memory](../router-memory/SKILL.md) 归入主题文件，再处理活跃记录。待决定、待联调、待验收，以及撤权或待决 `blocked` 记录不得随完成任务清掉；清理只列本 Router 已验收项，不自动删文件或停终端。

夜间定时整理仅凭确定的收尾证据补记任务状态，不接管在办任务（详见 [router-memory](../router-memory/SKILL.md)）。活跃任务目录不存在表示本地尚无登记，不代表 hc 没有任务；实际会话状态仍以 `hc ls` / `hc get` 为准。

## 测试

```bash
cd .agents/skills/router-active-tasks/scripts && PYTHONDONTWRITEBYTECODE=1 uv run --with pyyaml --with pytest python -m pytest -q -p no:cacheprovider test_tasks.py
```
