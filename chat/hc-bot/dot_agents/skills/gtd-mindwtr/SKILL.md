---
name: gtd-mindwtr
description: "按 GTD 规范梳理、拆解并管理 Mindwtr 个人待办、项目与每周回顾。用于用户明确提出管理个人 TODO/待办/GTD/Mindwtr，或要求将零散想法与阶段任务录入、整理、复盘到 Mindwtr 时。会话内临时执行清单（update_steps）不调用本 skill。"
---

# GTD with Mindwtr

把模糊想法变成可立即执行的物理动作，让 Mindwtr 成为个人待办的唯一事实源，且只把当前能推进的事放进视线。

## 边界

- 只在用户明确管理个人 TODO / 待办 / GTD / Mindwtr 时启用。会话内临时步骤清单（`update_steps`）绝不写入 Mindwtr。
- 批量修改、归档或删除前先向用户确认；删除类操作受 `mcp_allow_delete = "false"` 限制时直接说明，不绕过。
- 写盘后必须核实实际落库状态（`mindwtr_*` 读取或只读查询 `~/.local/share/mindwtr/mindwtr.db`），不凭成功回执假设字段已生效。

## 执行入口（`agy` / `pi` 分工）

- **`pi` 会话**：直接调用 `mindwtr_*` MCP 工具读写。
- **`agy` 会话**：因 `agy` 发送 `notifications/roots/list_changed` 会触发 `mindwtr-mcp` 返回 `400 Bad Request` 断连，`agy` 负责分析、拆解并拟定精确文本与字段，随后派 `pi` Worker（如 `integrator`）严格按给定文本调用 `mindwtr_*` 写入，并在完成后核实结果。

## GTD 五步映射

### 1. Capture（收集）

未确定归属、上下文或下一步动作的零散想法，先落入 `status: "inbox"`，保持原始意图，不在收集时强行分类。

### 2. Clarify（理清）

对每条待处理事项，先问两个问题：

1. **能不能行动？**
   - 不能行动 → 丢弃、存为 `reference`（参考）或放进 `someday`（将来/也许）。
   - 能行动 → 继续第 2 问。
2. **是一步完成还是多步推进？**
   - **2 步及以上** → 必须建 **Project**（`mindwtr_add_project`），并在项目下拆出具体步骤。
   - **单一动作** → 直接作为任务写入对应状态。

**任务命名规范：** 每条可执行任务必须以**具体动词**开头（如「调研…」「实现…」「联系…」「核对…」），写清动作对象与完成标准；禁止写「ASR」「数据库」这类名词堆砌。

### 3. Organize（组织）

| GTD 概念 | Mindwtr 字段与取值 | 使用约束 |
|---|---|---|
| 收集箱 | `status: "inbox"` | 仅放未理清条目 |
| 下一步行动 | `status: "next"` | 当前立即可动手的具体动作 |
| 今日焦点 | `isFocusedToday: true` | 每天最多选 3 条核心 `next` 任务 |
| 等待中 | `status: "waiting"` | 等待他人回复、外部审批或依赖解阻 |
| 将来/也许 | `status: "someday"` | 近期不推进但保留的想法 |
| 参考资料 | `status: "reference"` | 不可执行、仅供查阅的条目 |
| 顺序项目 | `isSequential: true` | 阶段之间有严格先后依赖时开启；各阶段按 `order` 递增、均设 `next`，由顺序项目自动只露出当前第 1 步 |
| 并行项目 | `isSequential: false` | 各子任务相互独立、可同时推进时使用 |
| 责任领域 | `areaId` | 对应长期板块（工作、健康、家庭等） |
| 执行情境 | `contexts` | 如 `["@computer"]`、`["@phone"]`、`["@home"]` |
| 时间边界 | `startTime` / `dueDate` | `startTime` 隐藏未到期的任务；`dueDate` 只标真实死线 |

### 4. Reflect（每周回顾）

每周回顾按固定顺序核查，不跳过空项：

1. 清空 `inbox`（每条必须明确去向：`next` / `waiting` / `someday` / `reference` / 删除）。
2. 审视所有 `waiting`，识别超时或需要催办的条目。
3. 核查所有 `active` 项目：每个活跃项目至少要有 1 条可执行的 `next`（顺序项目看当前首位未完成步骤）。
4. 清理或调整过期的 `isFocusedToday` 与 `someday`。

### 5. Engage（执行）

按当前所在情境（`contexts`）、可用时间（`timeEstimate`）与精力（`energyLevel`）过滤 `next` 列表，优先推进今日焦点。

## 输出与确认

- 拆解或修改前，向用户展示**项目名、是否顺序（`isSequential`）、每条任务的动词标题、状态（`status`）、`order` 与 `contexts`**。
- 写入完成后，回复核实过的 `projectId`、各任务 `id` 及当前可见的下一步行动。
