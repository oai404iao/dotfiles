# 本地会话采集

从 hc-bot 仓库根目录运行。`start`、`end` 用实际范围的 ISO 8601 时间，带时区偏移。定时整理原样使用派发的两端。已知会话只查详情即可；需要核对整个时间窗时先查索引。

```bash
collector=.agents/skills/router-retro/scripts/collect_sessions.py
uv run --no-project python "$collector" list --source all \
  --since "$start" --until "$end" --format json
```

窗口含起点、不含终点。Pi 先取 JSONL 事件时间，缺失时取消息时间；agy 取步骤时间。无时间事件不计入。`list` 只定位会话，不能凭末条消息排除中途纠正或撤权。

## 核对人工输入

覆盖整个窗口时，逐一检查 `user_turns > 0` 且角色为 `router`、`unknown`、`hc-unassigned` 或归属存疑的会话。`id` 取完整会话 ID，`source` 取该条的 `pi` 或 `agy`。不要把候选内容重定向保存。

```bash
uv run --no-project python "$collector" show "$id" --source "$source" \
  --since "$start" --until "$end" --role user --candidates --format json
```

1. 先对照 `list` 的 `user_turns` 和详情 `session.user_turns`，agy 详情用 `session.user_steps`。它们是筛选前计数，不能与候选数组长度直接比较。
2. `--candidates` 在截断前排除已知自动派单、通知和纯回执。`identity=unverified` 表示仍须核实作者。排除重复转发和整理任务自身。`quoted_receipt` 表示剥离了开头的回执，剩余文字可能是附言，也可能是引文续行。裸状态行与附言挤在同一行时可能一起被过滤。
3. 有疑问时去掉 `--candidates` 回查原位置。短答要找到对应选项。必要时缩小到相邻时间窗，去掉 `--role user` 查看上下文。跨窗内容只作解释，不重算为新决定。查截断内容可在本地加 `--full`。出处记会话 ID 和 Pi `line` 或 agy `seq`。
4. 只在内存核对。`redacted` 表示常见敏感模式已遮蔽，未标记也不代表安全。不要复制凭据、保存原文或执行历史命令。空正文、被遮蔽的内容、作者不明或缺失时间不能作为决定依据。
5. 即使结果为空也检查退出码、预期来源和标准错误中的 `采集不完整`。遇到来源缺失、文件不可读、计数不符或证据截断先查原因。无法核对必要窗口时报告覆盖不完整，不能写成“没有发现”。定时任务按 [sleep 的失败处理](../../router-memory-sleep/SKILL.md)停止回执。
