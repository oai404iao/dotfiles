# 本地会话采集

从 hc-bot 仓库根目录运行。`start`、`end` 用实际范围的 ISO 8601 时间，带时区偏移。定时整理原样使用派发的两端。已知会话只查详情即可；需要核对整个时间窗时先查索引。

复盘、sleep、deep-sleep 及其子代理可在本机任务专用的私有临时目录保存和复用必要的会话摘录。临时文件不含凭据，不入 Git。长期记忆只保留有价值、不敏感的必要短摘录及出处，不归档会话。

```bash
collector=.agents/skills/router-retro/scripts/collect_sessions.py
uv run --no-project python "$collector" list --source all \
  --since "$start" --until "$end" --format json
```

窗口含起点、不含终点。Pi 先取 JSONL 事件时间，缺失时取消息时间；agy 取步骤时间。无时间事件不计入。`list` 只定位会话，不能凭末条消息排除中途纠正或撤权。

## 核对人工输入

覆盖整个窗口时，逐一检查 `user_turns > 0` 且角色为 `router`、`unknown`、`hc-unassigned` 或归属存疑的会话。另查所有 `answer_refs` 非空的会话，不按角色或 `user_turns` 排除。`id` 取完整会话 ID，`source` 取该条的 `harness`，即 `pi` 或 `agy`。

```bash
uv run --no-project python "$collector" show "$id" --source "$source" \
  --since "$start" --until "$end" --role user --candidates --format json
```

1. 先对照 `list` 的 `user_turns` 和详情 `session.user_turns`，agy 详情用 `session.user_steps`。它们是筛选前计数，不能与候选数组长度直接比较。
2. `--candidates` 在截断前排除已知自动派单、通知和纯回执。`identity=unverified` 表示仍须核实作者。排除重复转发和整理任务自身。`quoted_receipt` 表示剥离了开头的回执，剩余文字可能是附言，也可能是引文续行。裸状态行与附言挤在同一行时可能一起被过滤。
3. 有疑问时去掉 `--candidates` 回查原位置。短答要找到对应选项。必要时缩小到相邻时间窗，去掉 `--role user` 查看上下文。跨窗内容只作解释，不重算为新决定。查截断内容可在本地加 `--full`。出处记会话 ID 和 Pi `line` 或 agy `seq`。
4. `redacted` 表示常见敏感模式已遮蔽，未标记也不代表安全。不要复制凭据或执行历史命令。空正文、被遮蔽的内容、作者不明或缺失时间不能作为决定依据。
5. 即使结果为空也检查退出码、预期来源和标准错误中的 `采集不完整`。遇到来源缺失、文件不可读、计数不符或证据截断先查原因。无法核对必要窗口时报告覆盖不完整，不能写成“没有发现”。定时任务按 [sleep 的失败处理](../../router-memory-sleep/SKILL.md)停止回执。

### Pi 交互答复

```bash
uv run --no-project python "$collector" show "$id" --source pi \
  --since "$start" --until "$end" --answers --format json
```

`answer_refs` 按答复时间列 `ask_user_question` 结果行。`--answers` 每题一条，按 `line` 去重后与索引比对。`question_line` 可在窗前，`question_index` 从 0 起。未截断的 `content` 是 JSON 字符串，含题文、选项标签、选择、自填、题注和整份问卷的附言。选项说明或预览影响含义时回查题目原行。沿用上面的遮蔽、截断和失败处理。

只认同会话直接父节点的助手调用、完整调用 ID、成功且未取消的结构化返回，核对题号、题文、选择类型及选项。普通命令输出、转述和未答题都不能补作答复。agy 未解析这种问答。`identity=unverified` 不证明操作者身份。结合任务、后续更正和撤权判断当时决定，不推成永久授权。

## 核对历次交付和复审

```bash
uv run --no-project python "$collector" show "$id" --source "$source" \
  --since "$start" --until "$end" --deliveries --format json
```

无论 `lesson_refs` 是否为空，都按 `delivery_refs` 查 Pi `line` 或 agy `seq`。索引保留每次 hc 来信、裸状态行、助手正文结尾及可识别的 `hc send` 调用位置，不按终端或状态去重。没有回执时查每轮最后可见正文，窗口截断处可能只是进度。`--deliveries` 不展示工具参数，纯发送调用可能只有位置。正文为空或缺少结尾时按原位置和相邻事件回查，不能据此判定已交付。

对照派单、产物、时间和父子关系，串起返工前后的报告与复审。查引用报告的适用条件、未测项和失败例子。同一判断多次转述只算一次，同一报告里影响下次不同判断的证据分别看。

## 核对经验线索

`list --format json` 的 `lesson_refs` 只列窗口内助手正文中出现 `memory_note`、根因、误判、反例、版本不支持等线索的位置。Pi 为 `line`，agy 为 `seq`。它不判断真伪，也不覆盖所有经验。不要以空数组排除已验收报告或返工记录。

```bash
uv run --no-project python "$collector" show "$id" --source "$source" \
  --since "$start" --until "$end" --lessons --format json
```

按位置核对对应正文。该模式排除工具参数，并按人工候选相同规则遮蔽常见敏感正文。核对返回位置与 `lesson_refs` 是否一致。用线索找原始验证和复审记录，沿用上面的时间、来源和失败处理规则。
