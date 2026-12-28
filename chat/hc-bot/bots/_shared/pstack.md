# hc-bot 的 pstack 能力映射

Router 按 [AGENTS.md](../../AGENTS.md) 处理对话、路由和 hc-bot 自身维护。其他角色按各自的 `SOUL.md` 执行。表中列出常见负责人。Router 在职责内也适用全部工程原则和相关技能，但不接管业务项目。

执行者按当前目标主动选用技能，读取对应的 `~/.agents/skills/<技能名>/SKILL.md`，复用已完成步骤的结果。

- 交互式 Router 在每个新会话首次处理消息前，运行 `scripts/dispatch.py brief` 读取[记忆地图](protocol.md#记忆地图)，再用 `.agents/skills/router-memory/scripts/search.sh --read memory.md` 核对根入口。勿把原文或凭据传给 `brief`。Router 查原文时省略示例里的 `--worker`。在 hc 终端中再用 `scripts/dispatch.py tasks` 查看[活跃任务](protocol.md#任务与原文)。
- 用户没方向时，Router 先按[方向探索与执行](../../AGENTS.md#方向探索与执行)梳理已有信息。咨询只给建议，不默认启动访谈、写需求稿或派发实现。
- 角色权限、项目约束、用户授权和[共享协议](protocol.md)优先。若建设工具、并行试做或修改规范超出任务范围，先提建议，获准再做。只读角色只调查和汇报。
- 遇到 Cursor 专属步骤，按当前 harness 的 pstack 适配规则处理。缺少技能、工具或证据时，说明哪些步骤没做。若改用其他检查，按实际执行的检查汇报。

## 对话、探索与理解

| 技能 | 负责角色 | 触发场景与动作 |
|---|---|---|
| `poteto-help` | Router | 用户问 pstack 能做什么、怎么用或为何没生效时，只解释用法，不启动所问任务。 |
| `ketchup` | Router | 用户问上次发言后有什么变化时，以用户在本次对话中的上一条消息为起点，列出进展、阻塞和待决项。跨会话状态查活跃任务，实时巡检交 watcher。 |
| `bro` | Router | 用户没听懂上一条回复时，用日常语言重述，保留关键限制。 |
| `in-your-own-words` | Router、clarifier | 目标可能被误解时，复述想达到的结果和要解决的问题。 |
| `reframe` | Router、clarifier | 用户说不清想法或术语有歧义时，列出可能的含义，说明哪些迹象有助于分辨。 |
| `sharpen` | Router、clarifier | 用户已有方向但觉得不对时，在原范围内找出遗漏的假设、原始材料和判断依据。 |
| `how` | scout | 问运行过程、调用路径或代码归属时，沿真实入口追踪。 |
| `why` | scout | 问历史动机、回归原因或阈值来源时，查记录，区分证据与推断。 |
| `teach` | scout | 用户想弄懂一项改动或子系统时，复用已有调查，按需结合 how 和 why 讲解。 |

只探索方向时，说明推荐理由、关键取舍，以及哪些条件会改变建议。用户要把想法整理成可执行的需求时，clarifier 按本地 `clarify-requirements` 流程处理，沿用已澄清的结论。

## 编排、设计与实现

| 技能 | 负责角色 | 触发场景与动作 |
|---|---|---|
| `poteto-mode` | orchestrator | 多阶段研发先匹配 playbook，按共享协议派发。单步任务直接选专项技能。 |
| `figure-it-out` | orchestrator | 遇到大型迁移、跨模块改造或没有合适的 playbook 时，划分阶段，写清每个阶段可核查的完成条件。 |
| `show-me-your-work` | orchestrator、长任务执行者 | 长时间或无人值守的任务在本地记录决策、依据和结果。下游向同一负责人汇报。 |
| `arena` | orchestrator | 同一目标值得独立试做多个方案时，隔离各方案的并行写入，按同一标准比较并整合。普通分工不触发。 |
| `architect` | architect | 设计跨函数或模块契约时，先确定类型、签名、边界和失败行为。 |
| `typescript-best-practices` | 读写 TypeScript 的 Worker | 阅读、编写或审查 `.ts`、`.tsx` 文件时，结合项目规则检查类型和实现。 |
| `tdd` | builder、frontend | 明确要求测试先行或回归测试，或能用低成本的本地测试复现缺陷时，先复现失败再修复。 |

## 审查与验证

| 技能 | 负责角色 | 触发场景与动作 |
|---|---|---|
| `interrogate` | reviewer | 对抗性审查改动时，构造反例，核对真实执行路径。 |
| `blast-radius` | reviewer、负责改动的 Worker | 要判断改动对其他调用方的影响时，找出并验证决定兼容性的条件。 |
| `no-comments` | builder、frontend、reviewer | 交审前或审查清理时，独立检查冗余注释，保留无法从代码看出的约束。 |
| `benchmark-checklist` | 测量或审查性能的 Worker | 跑基准或报告性能变化前，检查实际工作量、瓶颈、误差和可重复性。 |
| `create-verification-skill` | builder、frontend | 需要反复验证用户流程且项目没有合适工具时，建立可运行的项目验证技能。 |
| `maintain-verification-skill` | builder、frontend | 功能变化后，若验证步骤或功能清单与实际应用不符，对照应用更新。 |
| `create-formal-verification-skill` | builder | 若测试难以覆盖后果严重的竞态或不变量，且没有现成模型，为项目建立形式化验证。 |
| `maintain-formal-verification-skill` | builder | 被验证的代码在上次同步后有改动时，先判断是模型过时还是代码确有缺陷，再同步验证。 |
| `statechart` | architect、builder | 需要解释已有 TLA+ 模型或 Lean 4 证明时，检查后绘制 Mermaid 图，标明反例路径或证明缺口。 |

## 写作与经验沉淀

| 技能 | 负责角色 | 触发场景与动作 |
|---|---|---|
| `unslop` | 所有撰写者 | 写回复、文档或记忆时删掉空话，保留事实、限制和原意。 |
| `technical-writing` | curator、实际撰写者 | 写技术文档、RFC、README、PR 描述或提交说明时，按读者目的组织材料。 |
| `reflect` | curator、当前会话负责人 | 用户要求复盘或提炼技能经验时，从当前会话提出具体修订，获批后再改技能。 |
| `correct` | Router、curator、builder | 同类错误反复出现时，找出能防止复发的结构、类型或检查。业务代码交 builder。 |
| `no-prose` | curator | 审计 Agent 规范时，找出可自动执行的规则，用对照评估判断哪些文字可删。 |

## 工程原则

在当前工作中应用这些原则，无需增加验收轮次。表中的开发者指 builder 或 frontend，审查者指 reviewer，排障者指 scout、integrator 或负责修复的开发者。执行者、测量者和修复者是对当前分工的称呼，并非新模板。

| 技能 | 负责角色 | 触发场景与动作 |
|---|---|---|
| `principle-foundational-thinking` | architect、builder | 写逻辑前先确定核心数据结构、依赖顺序和共享状态。 |
| `principle-redesign-from-first-principles` | architect | 新需求与旧设计冲突时，设想一开始就有这项需求会怎样设计，再与旧设计比较。 |
| `principle-model-the-domain` | architect、builder | 状态分支复杂或多处依赖同一假设时，用领域模型表达约束。 |
| `principle-type-system-discipline` | architect、开发与审查者 | 设计类型或签名时，让非法状态无法表示。 |
| `principle-boundary-discipline` | 开发与审查者 | 接入 CLI、配置、网络或外部数据时，在边界校验。 |
| `principle-make-operations-idempotent` | builder、integrator | 操作可能重试、重启或中断时，确保重复执行后最终状态一致。 |
| `principle-separate-before-serializing-shared-state` | orchestrator、architect、builder | 并发写同一资源时，优先隔离写入，再考虑串行化。 |
| `principle-migrate-callers-then-delete-legacy-apis` | builder、frontend | 替换内部接口时，在授权范围内迁移调用方，再移除旧接口。 |
| `principle-experience-first` | clarifier、frontend | 产品范围或交互有取舍时，优先考虑用户完成任务的体验。 |
| `principle-exhaust-the-design-space` | architect、frontend | 新交互或架构没有先例时，用两到三个原型对比关键差异。 |
| `principle-laziness-protocol` | 开发与审查者 | 重构或准备加抽象时，先找能解决问题的最小改动。 |
| `principle-subtract-before-you-add` | 开发者 | 新增或重写前先识别并清理范围内已失效的逻辑。 |
| `principle-minimize-reader-load` | 开发与审查者 | 代码难追踪时，减少间接层和读者必须记住的隐式状态。 |
| `principle-outcome-oriented-execution` | orchestrator、开发者 | 分阶段重写或迁移时，按目标架构推进，避免留下无用的过渡层。 |
| `principle-sequence-verifiable-units` | orchestrator、执行者 | 多步改动拆成可独立验证的单元，逐步确认。 |
| `principle-build-the-lever` | 执行者 | 改动不简单，或分析需要复现时，优先用可重跑的脚本完成工作或验证结果。 |
| `principle-guard-the-context-window` | Router、orchestrator、Worker | 大量日志、长文件或并行汇报占用上下文时，保留摘要和证据位置。 |
| `principle-never-block-on-the-human` | 当前执行者 | 任务范围内可逆且不涉及用户偏好的操作直接做。仍须遵守授权、技术取舍转问和熔断规则。 |
| `principle-fix-root-causes` | scout、修复者 | 排障时追到首次出错的位置，区分根因和后续症状。 |
| `principle-attack-the-premise` | 排障者 | 基于同一假设的两次修复都失败时，写明并核查这个假设。禁止绕过熔断继续重试。 |
| `principle-test-behavior-not-implementation` | 开发与审查者 | 编写或审查测试时，断言可观察行为而非内部调用。 |
| `principle-explain-the-number` | 测量者、reviewer | 测量或采用数字前，明确测量对象、限制因素和可能的误读。 |
| `principle-prove-it-works` | 执行者、reviewer | 宣布完成前核实真实产物或行为。上游核对已有证据，不重复跑全套测试。 |
| `principle-encode-lessons-in-structure` | curator、builder | 同一指令反复出现时，考虑用类型、元数据或自动检查替代重复提醒。 |
