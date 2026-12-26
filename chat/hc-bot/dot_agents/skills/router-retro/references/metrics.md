# 会话与审查指标口径

用[采集器](../scripts/collect_sessions.py)计数前，先按[采集说明](collection.md)核对覆盖范围。报告只列统计范围、结果和证据位置。

## 归属与时间

优先按会话 ID 关联。采集器读取 `~/.local/state/hc-bot/` 下的 `session-index.jsonl` 和 `dispatch-index.jsonl`，历史与索引均为只读。索引中不得写入提示词、命令、输出或错误正文。

首次派单可能早于窗口起点。agy 会话缺少索引时，结合父终端和已知角色，在首条输入前后 60 秒内找唯一候选。终端须在首条输入时或之前创建，派发回执可以稍晚。`terminal_inferred` 表示推定关联。有歧义时留空终端。

角色目录或派单中唯一的 `SOUL.md` 路径只能提示角色，不能确定终端。没有父终端的会话可能属于 Router。区分 `unknown` 和 `hc-unassigned`，不要按模型推断角色。`--include-subagents` 显示内部会话，统计外部任务时排除 `internal`。

`duration_s` 是窗口内首末事件的时间差。herdr 视图显示终端寿命与窗口重叠的时段。两者都不能当作实际工时。`first_message` 只记录派发状态，任务是否完成要另查。

## 模型、错误与审查

| 字段 | 如何解读 |
| --- | --- |
| `launch_model` | 启动时的模型信息。 |
| `model` | 窗口内 Pi 助手消息或 agy 步骤记录的模型标识。不能用 agy 数字反推后端名称。 |
| `model_switched` | 只表示观察到多个值。 |
| `errors` | Pi 合计工具错误和助手异常停止，agy 统计错误步骤。先查后续是否恢复，再判断任务是否失败。 |
| `user_turns` | 含转发，不能据此统计用户纠正次数。 |

`summary.reviews` 优先在派单的“任务边界”中识别首个审查动作，再看首次派单。分别统计 `blind`、`review`、`rereview`。只写“复核”时，结果仍可能是 `unknown`。混合任务要回查原件。

每个审查终端按最早可见的会话计一次。只统计收到的 `<hc from="…">` 消息正文开头的状态。合并各接收者的回执，按发送者和状态去重。`both` 表示既看到通过又看到打回，`unmatched` 表示未见回执，`unlinked_sessions` 表示会话未关联终端。这些记录不能用来计算返工率或失败率。
