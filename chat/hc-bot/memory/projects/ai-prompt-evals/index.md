---
type: project
keywords:
- ai-prompt-evals
- ai_prompt_evals
- Promptfoo
- Prompt 评测
- Prompt 调优
- Prompt 回归
- ai_service Prompt
- qwen4-35b-a3b
- deepseek-flash
- pnpm ui
verified: 2026-12-15
source: 用户决定；Router 核实的 t26q 报告（2026-12-15）
---

# ai-prompt-evals

## 定位与边界

- 本机 `/home/hisir/Dev/company/ai-prompt-evals`，独立的 Promptfoo Git 仓库，无远端。
- 用途：为 ai_service 各 LLM 请求做 Prompt 调优、正常与失败用例回归及对比。
- 通过 `pnpm sync-env` 从 [ai_service 本机开发配置](../../services/ai-service.md#本机开发服务) 同步模型网关与凭据到本地 `.env`，不入库。
- 启动 Web 界面用 `pnpm ui`，不用 `pnpm view`。

## 模型

- 主测与视觉：`qwen4-35b-a3b`。
- 评审：`deepseek-flash`，目前只配置为默认评审，尚无已评分结果。

## 覆盖与验收边界

- 68 个 ChatCompletion 套件已离线验证；未跑真实模型。
- 不在覆盖内：3 个 SystemOne 分类器。
- 设备调查、发票已有脱敏图片。
- 缺脱敏图片：`health_check.report_parse`，以及 `medical_report.v6.ocr_llm`、`medical_report.v8.ocr_llm`。
