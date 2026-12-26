---
name: gtd-mindwtr
description: "用户明确要求管理个人 TODO、待办、GTD 或 Mindwtr 时使用。按 GTD 在 Mindwtr 中收集零散想法、拆解项目、整理和复盘阶段任务，或做每周回顾。会话内的临时执行清单（update_steps）不使用本技能。"
---

# GTD with Mindwtr

个人待办以 Mindwtr 为唯一依据。把想法拆成具体动作，执行时只看当前能推进的任务。

## 边界

- 只在用户明确要求管理个人 TODO、待办、GTD 或 Mindwtr 时启用。这包括在 Mindwtr 中录入、整理或复盘零散想法和阶段任务。`update_steps` 等临时清单留在会话内，禁止写入 Mindwtr。
- 批量修改、归档或删除前先向用户确认。若 `mcp_allow_delete = "false"` 阻止删除，向用户说明限制，禁止绕过。
- 写入后用 `mindwtr_*` 读回字段，或只读查询 `~/.local/share/mindwtr/mindwtr.db`。以实际存储的值为准，成功回执不能证明字段已生效。

## 执行入口（`agy` / `pi` 分工）

- 在 `pi` 会话中，直接调用 `mindwtr_*` MCP 工具读写。
- 在 `agy` 会话中，由 `agy` 分析、拆解任务，确定要写入的原文和字段。再派 `pi` Worker（如 `integrator`）调用 `mindwtr_*` 原样写入并核实结果。分工原因见 `memory.md`。

## GTD 五步映射

### 1. Capture（收集）

想法的归属、上下文或下一步动作还不明确时，按原意记入 `status: "inbox"`，留到理清时再分类。

### 2. Clarify（理清）

1. 有具体行动可做吗？如果没有，按用途丢弃、存为 `reference` 或放进 `someday`。如果有，继续下一问。
2. 需要几步？只有一步就直接建任务，设置对应状态。需要 2 步及以上时，必须用 `mindwtr_add_project` 建项目（Project），再在项目下列出具体步骤。

每条可执行任务的标题都要以具体动词开头，如“调研”“实现”“联系”“核对”。写清动作对象和完成标准，不能只写“ASR”或“数据库”这样的名词。

### 3. Organize（组织）

| GTD 概念 | Mindwtr 字段与取值 | 使用约束 |
|---|---|---|
| 收集箱 | `status: "inbox"` | 仅放未理清条目 |
| 下一步行动 | `status: "next"` | 现在就能做的具体动作 |
| 今日焦点 | `isFocusedToday: true` | 每天最多选 3 条核心 `next` 任务 |
| 等待中 | `status: "waiting"` | 等待他人回复、外部审批或前置条件满足 |
| 将来/也许 | `status: "someday"` | 近期不推进但保留的想法 |
| 参考资料 | `status: "reference"` | 不可执行、仅供查阅的条目 |
| 顺序项目 | `isSequential: true` | 各阶段必须依次执行时开启。让 `order` 随步骤递增，每一步都设为 `next`。Mindwtr 只显示第一个未完成的步骤。 |
| 并行项目 | `isSequential: false` | 各子任务相互独立、可同时推进时使用 |
| 责任领域 | `areaId` | 指定工作、健康、家庭等长期责任领域 |
| 执行情境 | `contexts` | 如 `["@computer"]`、`["@phone"]`、`["@home"]` |
| 时间边界 | `startTime` / `dueDate` | 到 `startTime` 才显示任务。`dueDate` 只填必须遵守的截止日期。 |

### 4. Reflect（每周回顾）

每周回顾时，按以下顺序逐项检查，包括空列表：

1. 清空 `inbox`。逐条转入 `next`、`waiting`、`someday` 或 `reference`。要删除的事项先向用户确认。
2. 检查所有 `waiting`，找出已超时或需要催办的事项。
3. 确认每个 `active` 项目至少有 1 条可执行的 `next`。顺序项目看第一个未完成步骤。
4. 清理或调整过期的 `isFocusedToday` 与 `someday`。

### 5. Engage（执行）

按当前情境 `contexts`、可用时间 `timeEstimate` 和精力 `energyLevel` 筛选 `next`，优先做今日焦点任务。

## 输出与确认

- 拆解或修改前，向用户展示项目名和是否按顺序执行（`isSequential`）。逐条列出以动词开头的任务标题、状态 `status`、顺序 `order` 和情境 `contexts`。
- 写入后，告诉用户核实过的 `projectId`、各任务 `id` 和当前可见的下一步行动。
