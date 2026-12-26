# 本地会话采集

在 hc-bot 仓库根目录运行。已知会话时直接查详情。要核对整个时间窗，先查索引。`start` 和 `end` 用带时区偏移的 ISO 8601 时间。定时整理时原样使用派发的起止时间。

复盘、sleep、deep-sleep 及其子代理可在本机任务专用的私有临时目录保存和复用必要的会话摘录。临时文件不得含凭据或进入 Git。长期记忆只留必要且不敏感的短摘录和出处，不归档会话。

```bash
collector=.agents/skills/router-retro/scripts/collect_sessions.py
uv run --no-project python "$collector" list --source all \
  --since "$start" --until "$end" --format json
```

窗口含起点、不含终点。Pi 优先取 JSONL 事件时间，缺失时取消息时间。agy 取步骤时间。没有时间的事件不计入。`list` 只用来定位会话。要查中途的纠正或撤权，须看详情，不能只看末条消息。

## 核对人工输入

检查整个窗口时，逐一查看 `user_turns > 0` 且角色为 `router`、`unknown`、`hc-unassigned` 或归属存疑的会话。另查所有 `answer_refs` 非空的会话，无论角色和 `user_turns` 是什么。`id` 用完整会话 ID，`source` 用该条的 `harness` 值 `pi` 或 `agy`。

```bash
uv run --no-project python "$collector" show "$id" --source "$source" \
  --since "$start" --until "$end" --role user --candidates --format json
```

1. 将 `list` 的 `user_turns` 与 Pi 详情的 `session.user_turns` 或 agy 详情的 `session.user_steps` 比对。两边都是筛选前的计数，不能直接与候选数组长度比较。
2. `--candidates` 在截断前过滤已知自动派单、通知和纯回执。另行排除重复转发和整理任务自身。`identity=unverified` 表示作者待核实。`quoted_receipt` 表示已去掉开头的回执，余文可能是附言，也可能是引文续行。附言和裸状态写在同一行时，可能一起被过滤。
3. 有疑问时去掉 `--candidates` 回查原位置。短答要找到对应选项。必要时缩小到相邻时间窗，去掉 `--role user` 查看上下文。跨窗内容只作解释，不重复计作新决定。正文截断时可在本地加 `--full`。出处记会话 ID 和 Pi `line` 或 agy `seq`。
4. `redacted` 表示已遮蔽常见敏感模式。未标记的内容仍可能敏感。禁止复制凭据或执行历史命令。正文为空、内容被遮蔽、作者不明或时间缺失时，不能据此认定用户决定。
5. 即使结果为空，也要核对退出码和预期来源，检查标准错误中是否有 `采集不完整`。来源缺失、文件不可读、计数不符或证据截断时先查原因。核不清必要窗口时，报告覆盖不完整，而非“没有发现”。定时任务按 [sleep 的失败处理](../../router-memory-sleep/SKILL.md)停止回执。

### Pi 交互答复

```bash
uv run --no-project python "$collector" show "$id" --source pi \
  --since "$start" --until "$end" --answers --format json
```

`answer_refs` 按答复时间列出 `ask_user_question` 的结果行。`--answers` 每题返回一条，按 `line` 去重后与索引比对。`question_line` 可以早于窗口起点，`question_index` 从 0 起。

未遮蔽且未截断时，`content` 是 JSON 字符串，含题文、选项标签、选择、自填、题注和整份问卷的附言。若选项说明或预览影响含义，回查题目原行。遮蔽、截断和采集失败的处理同上。

只认成功且未取消的结构化返回。直接父节点须是同一会话的助手调用，调用 ID 须完整匹配。再核对题号、题文、选择类型和选项。普通命令输出、转述和未答题都不算答复。agy 尚未解析这类问答。

`identity=unverified` 不能证明操作者身份。结合当时任务、后续更正和撤权判断决定的适用范围，不能把一次答复当成永久授权。

## 核对历次交付和复审

```bash
uv run --no-project python "$collector" show "$id" --source "$source" \
  --since "$start" --until "$end" --deliveries --format json
```

即使 `lesson_refs` 为空，也要按 `delivery_refs` 查 Pi `line` 或 agy `seq`。索引逐次保留 hc 来信、裸状态行、助手正文结尾和可识别的 `hc send` 调用位置，不按终端或状态去重。

`--deliveries` 隐去工具参数，纯发送调用可能只剩位置。正文为空或缺少结尾时，这条记录本身不能证明已交付，须回查原位置和相邻事件。没有回执时查每轮最后可见的正文，窗口末尾可能只记录了进度。

对照派单、产物、时间和父子关系，串起返工前后的报告与复审。查引用报告的适用条件、未测项和失败例子。同一判断多次转述只算一次。一份报告里的证据若影响下次不同的判断，分别核对。

## 核对经验线索

`list --format json` 的 `lesson_refs` 列出窗口内助手正文中提到 `memory_note`、根因、误判、反例、版本不支持等线索的位置。Pi 用 `line`，agy 用 `seq`。这些线索未经判定，也可能有遗漏。即使数组为空，仍要查已验收报告和返工记录。

```bash
uv run --no-project python "$collector" show "$id" --source "$source" \
  --since "$start" --until "$end" --lessons --format json
```

`--lessons` 隐去工具参数，按筛选人工候选的规则遮蔽常见敏感正文。先检查返回位置是否与 `lesson_refs` 一致，再逐处核对正文，查找原始验证和复审记录。时间、来源和采集失败的处理同上。
