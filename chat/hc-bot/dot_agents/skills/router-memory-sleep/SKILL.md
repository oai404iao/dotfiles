---
name: router-memory-sleep
description: hc-bot Router 记忆整合流程：sleep（活跃任务归入对应项目长记忆、报告迁移与清理）与 deep-sleep（批量全量检查并跨项目对照合并所有长记忆、AGENTS.md、memory.md 与 skills）。用户说“睡觉”“sleep”“deep-sleep”“整理记忆”时使用；单条更新用 router-memory。
---

# 记忆 sleep 与 deep-sleep 整合

写入规则、元数据格式与证据边界见 [router-memory](../router-memory/SKILL.md)；活跃任务的格式与删除规则见 [router-active-tasks](../router-active-tasks/SKILL.md)。

## 流程区分

- **sleep**：聚焦**活跃任务 → 对应项目/服务长记忆**的整合，以及近期变更文件的校对、报告迁移与测试残留清理。
- **deep-sleep**：在 `sleep` 的基础上，**批量全量查看与整理全部长记忆**，进行项目内合并整合与跨项目/跨主题对照，最终调整长记忆内容。

## sleep 流程

1. **盘点**：查看 Git 状态；查 `memory/active-tasks/`、`hc ls` 和近期交付报告，核对活跃任务负责人、终端状态与进度。
2. **活跃任务归位与 `memory_note` 蒸馏**：逐条复查活跃任务及近期汇报中的 `memory_note`：
   - 仍在进行的保留，按 `hc` 实际状态更新 `status`。
   - 已验收、取消或被替代的，将仍有效的耐久事实（机器与入口、服务状态与回退、项目决定、用户授权等）归入对应的项目或服务主题文件，再删除活跃记录；过程性进度不迁移。
   - 通用环境/工具坑归入 `memory/environment/`；角色级方法论与踩坑经验蒸馏进对应 `bots/<role>/MEMORY.md`。同一教训重复出现 `>= 2` 次时，在报告中提出 `SOUL.md` 修订建议待用户确认。
   - 待决定、待联调或待验收的保留。
3. **局部对照与复核**：对照本次受影响的项目/服务主题文件、`AGENTS.md`、`memory.md`，确认无重复、断链或遗漏；用 `git diff` 核对删改。
4. **迁移报告**：扫描 `memory/` 中指向 `~/.local/state/agents/`（含 `tmp/`）的报告或产物路径；对仍存在的目录移入 `~/.local/share/hc-bot/reports/<目录名>/` 并更新引用，路径已不存在的记为待核实。
5. **清理测试残留**：删除 `.agents/skills/*/.pytest_cache` 与 `__pycache__`。

## deep-sleep 流程

在完成上述 `sleep` 步骤后，对全部长期记忆执行批量审查与跨文件整合：

1. **批量读取长记忆**：全量扫描 `AGENTS.md`、`memory.md`、`bots/_shared/protocol.md`、`bots/*/SOUL.md`、`bots/*/MEMORY.md`、`memory/machines.md`、`memory/environment/`、`memory/services/`、`memory/projects/`、`memory/research/`、`memory/maintenance/`，以及 `.agents/skills/`、`.pi/agents/` 中的流程描述。
2. **单主题合并整合**：
   - 合并同主题内的分散条目与流水账，保留当前稳定状态与最近一步回退入口。
   - 移除正文中的加入日期标注与多余的防御性措辞（方法见全局 `clean-defensive-wording` skill）。
3. **跨项目/跨主题对照**：
   - 不同项目、服务、机器与调研之间相互对照（如共用数据库/认证、服务定位表与具体服务页、调研结论与实际部署状态、多处重复的流程或授权）。
   - 同一事实只保留一处主记录，其余位置改为链接；发现冲突时核对可查证据，证据不足标为待核实。
4. **全量复核**：检查常用关键词与项目入口能否追到主记录，核对元数据、`git diff` 与 `scripts/check_hc_bot.py`，确认无误删后汇报改动、未消解冲突与待核实项。
