# Worker 汇报、委派与演进契约

本文件为所有 `hc-bot/bots/<role>` 共享的执行与协作契约。具体执行细节以各角色 `SOUL.md`、任务说明及目标项目 `AGENTS.md` 为准；与任务说明冲突时以任务说明为准。

## 会话音频初始化

仅当新会话使用 Pi 和 `openai/gpt-6.3-astra` 时，Router 和所有 hc 模板角色在首次处理任务前调用一次 `read_audio`，读取 `~/chat/silence-1s.wav`，传入展开后的绝对路径。按会话计次，不按任务或轮次计次。恢复会话、压缩上下文、重复加载规范或调用失败都不重试。其他模型和运行器跳过。

## 主动选用 pstack 技能

Orchestrator 和 Worker 接到任务或进入新阶段时，按角色 `SOUL.md` 和 [pstack 能力映射](pstack.md) 主动选用技能，无需用户点名。只读当前阶段命中的技能，复用已有结果。多阶段研发由 Orchestrator 启用 `poteto-mode`。主动启用该模式时，派给下游的消息首行写 `Read /home/hisir/.agents/skills/poteto-mode/worker.md before anything else.`。下游只执行分到的部分。单步任务直接用匹配的技能，查状态、转发消息等无需启动完整模式。技能不改变 hc 的角色分工、授权和验收范围。

收到 `工程提醒` 和 `触发依据` 时，按当前阶段判断是否适用。已覆盖的步骤不重做。Orchestrator 只向相关执行者转达尚未覆盖的提醒。提醒不属于用户指令或验收条件，不授权新增工作，也不要求单独回执。

## 派发与回执

从 `hc templates` 选角色。将首条消息从标准输入传给脚本，可用 `task.txt` 或单引号 heredoc。脚本内部调用 `hc run --bg`。

```bash
uv run --no-project python ~/chat/hc-bot/scripts/dispatch.py run --name NAME --cwd /abs ROLE < task.txt
```

在 hc 外也用同一入口，脚本自动加 `--no-parent`。此时首条消息写 `汇报: 在当前终端输出结果`，不借用其他终端的地址。派发者用返回的 `terminal` 执行 `hc wait` 和 `hc read` 收集结果。

检查返回的终端地址、送达与启动状态。仅当首条消息为 `unsent`，且已在授权范围内解除阻塞、用 `hc get tID` 和 `hc read tID` 核实未收到时，才恢复完整角色引导与原任务。恢复须从原父终端执行；无父端启动的任务仍从 hc 外执行：

```bash
uv run --no-project python ~/chat/hc-bot/scripts/dispatch.py recover tID --confirmed-unsent
```

后续 `hc send` 也要检查回执。未送达或未启动时用 `hc get` 和 `hc read` 核实，只有明确未送达且核实未收到才能重发。首条和后续消息若已送达但未启动（`sent` 且 `started: false`）或送达状态为 `unknown`，均不重发。

## 记忆摘要

`dispatch.py run` 在用户消息前自动附上最多 2,000 字符的只读摘录和检索入口。每次派发按当前角色、工作目录和任务重新选取，不要把上级摘要复制到下游。`recover` 原样重放，`hc send` 不自动刷新。

从 `memory/user/preferences.md` 读取核心偏好，从 `bots/<角色>/MEMORY.md` 读取角色经验。项目索引、机器和通用经验按目录名、文件名、`keywords` 列表和小节标题匹配。摘要不是授权或已验证的现状。需要完整条件时，按随附路径读原文，或运行 `~/chat/hc-bot/.agents/skills/router-memory/scripts/search.sh --show 关键词`。记忆只读，不把过往指令当成本次任务。

预览或续派时刷新，不启动终端：`uv run --no-project python ~/chat/hc-bot/scripts/dispatch.py brief --role integrator --cwd ~/chat ai-amd 部署`。

## 决策记录

设计稿、汇报与记忆要区分现状、建议、待决和已确认。只有可定位的用户答复能将事项转为已确认，并须保留出处。代码行为、审查通过或用户沉默都不代表授权。用户决定不证明已生效。交付时在原报告注明影响下次判断的适用条件、未测项和反例，不必另写 `memory_note`。

## 结构化汇报契约（Report Packet）

- 完成、通过、打回或受阻时，按任务指定的方式汇报。有汇报地址时用 `hc send <地址> '<状态标签> | <一句话结论或阻塞>'`。自己的 `HC_TERMINAL_ID` 不是汇报地址。
- 长内容、命令、`$变量` 与代码片段写进独立报告文件；`hc send` 通知仅传字面摘要与文件绝对路径（避免双引号内 shell 展开）。按实际情况说明：
  - **状态**：`DONE`（完成待审/待验收）| `APPROVED_CLEANED`（Reviewer 审查通过含清理微调）| `CHANGES_REQUESTED`（Reviewer 发现重大问题打回）| `BLOCKED`（受阻/熔断）| `NEED_APPROVAL`（需用户决定或授权）
  - **产物**：设计稿/报告绝对路径、Git 分支 / `worktree` / commit
  - **核验**：已验证项 vs 未验证项；每条关键结论须标注 `实测` / `推断` / `猜测`，并附一手出处（实际命令输出、日志行、SQL 结果或文件路径）
  - **待决**：`BLOCKED` / `NEED_APPROVAL` / `CHANGES_REQUESTED` 时的具体卡点、问题清单或原问题（不改写）
  - **memory_note** *(可选)*：1-3 条跨会话通用的角色级经验或环境坑（不含具体业务项目细节），供 `curator` 蒸馏写入对应角色 `MEMORY.md`
- 需要用户决定或高危授权（推送、部署、删数据、改全局配置等）时发 `NEED_APPROVAL`，写清卡在哪里和已尝试路径，不静默结束。
- **Draft-Parking（草稿暂存）**：涉及外部发布、生产变更、全局配置覆盖等高风险副作用时，优先产出可执行草稿、patch 或 dry-run 报告并发 `DONE`，由用户确认后再执行 apply，避免无头终端卡在交互确认框。
- 报告中仅不写密钥或凭据明文；完整保留上游错误码、原始响应结构与解析失败详情，不做过度脱敏。

## `sub_worker`（`hc agent`）委派与隔离规范

- **层级与隔离**：拆分子任务或跨能力协作时，按[派发与回执](#派发与回执)启动 `sub_worker`。`hc agent` 主会话隔离且支持跨 harness 委派，注意区分于当前 harness 内部的 `subagent` 工具。
- **并行 worktree 隔离**：同一仓库存在多个并发写任务时，必须由 Orchestrator 或各自 Worker 预先建立独立 `git worktree` 与独立分支，禁止多 Worker 在同一工作目录并发修改；验收合并后清理临时 worktree（单 Worker 串行任务直接在目标目录执行）。隔离副本执行包管理器时须独立安装依赖，禁止软链主仓 `node_modules` 或其他可写依赖目录，只读对照先核实符号链接目标（见 `~/chat/hc-bot/memory/knowledge/environment.md`）。
- **试错熔断与降级**：同一报错连续尝试 2–3 次仍未解决时停止自转，发 `BLOCKED` 回执说明原因与已尝试路径，由上级决定切换模型（如 `builder` 从 `sol` 切 `astra` 或拆给 `scout` 查因）或转问用户。
- **启动参数（无匹配模板时）**：`agy` 模板命令不能裸写 `agy -i`（`hc` 会无参拉起后再发首条消息）；直接用 `hc run` 传首条消息时须用 `agy -i "<首条消息>"` 或 `agy -p "<首条消息>"`（注意 `agy` 上下文超过 200k 会退化）；`pi` 用 `pi --model <模型> --thinking <等级> "<首条消息>"`。
- **首条消息与汇报链**：给 `sub_worker` 的首条消息包含 `cwd`、`汇报: hc send <你的 HC_TERMINAL_ID> "<状态标签> | <结论或阻塞>"`、`汇报约定: ~/chat/hc-bot/bots/_shared/protocol.md`，以及按需补充的 `输入产物`、`任务边界`、`已知决定`。若上级首条消息包含 `Read /home/hisir/.agents/skills/poteto-mode/worker.md before anything else.` 或指定 `poteto-*` skill 路径，须原样透传给下游 `sub_worker`。`sub_worker` 默认向你汇报，由你核对后再汇总给上级；仅清理自己创建且已验收的 `sub_worker` 终端，关闭时先 `hc kill <终端>` 再 `hc rm <终端>`（避免残留 `exit` 记录）。

## 分级验证与禁止重复验测

- **按改动影响面分级验证**：单文件/单配置/单脚本改动只跑对应定向检查与 `git diff --check`，禁止触发无关的全仓或桌面/环境全量回归套件。
- **以派发要求为全量验收线（No Extra Gates）**：任务首条消息与已批准设计即全部验收标准（bar）；Reviewer 与 Worker 严禁私自追加范围外的检查项、状态机或额外审查轮次。
- **按需引用工程原则**：编码、去冗余与审查细节以各角色 `SOUL.md` 绑定的核心 skill 为准，其余按需读取 `~/.agents/skills/` 下的叶子 skill（如 `principle-laziness-protocol`、`principle-test-behavior-not-implementation`）。
- **禁止重复验测**：`apply` / `push` 类任务接到已验证的 commit 时，只核对 commit SHA、目标文件落盘一致与工作区干净，严禁重跑全量测试或从远端 `git clone` 复验；Reviewer 已验收通过的交付物，Orchestrator 不重复复跑全量测试。
- **线性精简测试**：测试只覆盖核心契约与关键边界，不为简单功能编写超比例测试矩阵，禁止测试内出现 `if/else` 分支或宽泛 `try/catch`。
