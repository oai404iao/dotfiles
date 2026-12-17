# 会话与审查指标口径

用[采集器](../scripts/collect_sessions.py)做计数，报告只列统计范围、结果及证据位置。先按[采集说明](collection.md)核对覆盖范围。

## 归属与时间

- 会话 ID 优先。采集器读取 `~/.local/state/hc-bot/` 下的 `session-index.jsonl` 和 `dispatch-index.jsonl`，不写历史或索引。不要把提示词、命令、输出或错误正文写入索引。
- 首次派单可以早于窗口起点。无索引的 agy 会话按父终端、已知角色和首条输入前后 60 秒内的唯一候选关联。终端不能晚于首条输入创建，派发回执可以稍晚。`terminal_inferred` 表示推定，歧义时不指定终端。
- 角色目录或派单中唯一的 `SOUL.md` 路径可提示角色，但不能确定终端。无父终端只说明可能是 Router。区分 `unknown` 与 `hc-unassigned`，不从模型推角色。`--include-subagents` 显示内部会话，统计外部任务时排除 `internal`。
- `duration_s` 是窗口内首末事件跨度。herdr 视图表示终端寿命与窗口重叠。两者都不是实际工时。`first_message` 只说明派发状态，不能证明完成。

## 模型、错误与审查

- `launch_model` 是启动信息。`model` 来自窗口内 Pi 助手消息或 agy 步骤的模型标识。`model_switched` 只表示观察到多个值，不能用 agy 数字反推后端名称。
- Pi 的 `errors` 合计工具错误与助手异常停止，agy 统计错误步骤。查看后续是否恢复再判定失败。`user_turns` 包含转发，不能当作用户纠正次数。
- `summary.reviews` 优先从派单的“任务边界”识别首个审查动作，再看首次派单。分开统计 `blind`、`review`、`rereview`。只写“复核”可能仍是 `unknown`，混合任务要回查。
- 每个审查终端按最早可见会话计一次。只统计收到的 `<hc from="…">` 消息正文开头的状态，跨接收者按发送者和状态去重。`both` 表示既看到通过又看到打回，`unmatched` 表示未见回执，`unlinked_sessions` 表示未关联终端。不能据此计算返工率或失败率。
