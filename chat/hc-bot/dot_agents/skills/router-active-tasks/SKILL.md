---
name: router-active-tasks
description: 用 tasks.sh 新增、检索、更新或清理 hc-bot Router 的活跃任务记录。索引 .local/tasks/ 记录任务地址、负责的 Worker、进度和阻塞。记录格式和命令用法以本技能为准。
---

# 活跃任务

Router 在 `.local/tasks/<id>.md` 维护任务的短期记忆。只补充 hc 查不到的信息：任务地址、负责的 Worker、用户要求要点、已核实的进度、阻塞和下一步。例如，记下哪些改动尚未提交、推送、部署或安装，哪些事项还在等联调或用户决定。实现结论和验收证据留在报告里。

本机只维护 `.local/tasks/`。Git 已忽略这个目录，任务记录不提交。迁移后，旧路径 `memory/active-tasks/` 只作兼容软链。若两处都是独立目录，先核对差异，禁止覆盖或合并。

`.local/tasks/` 不存在只表示本机尚无登记。要确认 hc 是否有任务、终端处于什么状态，查 `hc ls` 或 `hc get`。

在 hc 终端运行 `scripts/dispatch.py tasks` 查活跃任务 JSON，加 `--all` 查看已结束的记录。它合并登记信息、派发回执和 `hc ls`，不根据同一目录或终端推断任务关系。终端的实时状态不能证明任务已经交付。按[任务与原文](../../../bots/_shared/protocol.md#任务与原文)建立会话关联，不在任务正文粘贴对话。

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

- 脚本为每项任务生成唯一的 `id`，用它命名文件。`id` 与 hc 终端编号无关，交接时保持不变。
- 交接时更新 `router` 和 `workers`。`router` 填负责的 Router 地址，未指定时填 `null`。`workers` 列出 Worker 地址，没有 Worker 时填 `[]`。
- `status` 记录人工登记的任务进度，未核实时填 `unknown`。它不表示 hc 终端的实时状态。
- `keywords` 是 YAML 列表，格式与主题文件相同。
- `verified` 未核实时填 `null`。只有核实进度后才更新这个字段，单改记录时保留原值。
- `depends_on` 记录依赖的任务 ID，`artifacts` 记录可交接的产物路径。两者可省略，不写凭据或私有证据。依赖不自动合并两个任务的对话。

## 命令

用 `.agents/skills/router-active-tasks/scripts/tasks.sh` 管理记录。参数见 `--help`，写入规则与并发检查见 [router-memory](../router-memory/SKILL.md)。

```bash
TASKS=.agents/skills/router-active-tasks/scripts/tasks.sh
task=$($TASKS add --title '模型配置' --router "$HC_TERMINAL_ID" --keyword pi --body-file ./task.md)
$TASKS block --router t94 --object 蓝图 --scope 测试环境代确认 --source S18:42 --target 'memory.md#测试'
$TASKS search [--all] [--id <id>] [--router <addr>] [--worker <addr>] [--status <s>] [关键词...]
$TASKS show task-<编码>
$TASKS update task-<编码> --worker t127 --keyword pi --body-file ./progress.md --expect <sha256>
$TASKS status task-<编码> done --expect <sha256>
$TASKS delete task-<编码> --expect <sha256>
```

- 用 `add`、`update` 或 `status` 指定状态时，只能选 `pending`、`working`、`blocked`、`done`、`cancelled` 或 `unknown`。
- `add` 和 `update` 可重复指定 `--depends-on ID` 和 `--artifact 路径`。`update` 替换对应列表，用 `--clear-depends-on` 或 `--clear-artifacts` 清空。
- 普通待决事项用 `add --status blocked` 新建，已有任务用 `update <id> --status blocked`。在正文写明待决原因。
- `block` 专用于登记用户明确撤回的授权。即使没有任务也要登记。脚本按 `--object` 和 `--source` 生成稳定 ID，保留原负责人。同一 ID 的撤权范围冲突时，脚本会报错。
- `search` 默认排除 `done` 和 `cancelled`。查历史时加 `--all`，或指定 `--id` 或 `--status`。
- 沿用旧授权或代确认前，须执行 `$TASKS search --status blocked`，检查所有 Router 的记录。不得用 `--router` 或关键词缩小范围。
- 根据先前核对的记录执行 `update`、`status` 或 `delete` 时，传 `--expect <原文件 SHA256>`，防止覆盖他人的改动。
- `delete` 只删除指定 ID 的任务文件。hc 终端和项目文件保持原状。

## 清理

任务验收、取消或被替代后，先按 [router-memory](../router-memory/SKILL.md) 把仍有效的结论归入主题文件，再处理活跃记录。

清理时只列出本 Router 已验收的任务，不自动删文件或停终端。保留待决定、待联调、待验收的任务，以及登记撤权或待决事项的 `blocked` 记录。

任务收尾由原负责人处理，Sleep 不代为更新。

## 测试

```bash
cd .agents/skills/router-active-tasks/scripts && PYTHONDONTWRITEBYTECODE=1 uv run --with pyyaml --with pytest python -m pytest -q -p no:cacheprovider test_tasks.py
```
