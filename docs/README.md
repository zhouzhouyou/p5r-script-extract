# 文档索引

根 [README](../README.md) 只保留“项目是什么”和“怎么部署”；技术细节都在这里：

| 文档 | 内容 |
| --- | --- |
| [EXTRACTION.md](EXTRACTION.md) | 从正版游戏文件到纯文本/阅读器数据/条件索引的完整步骤、依赖与自检 |
| [VARIABLES.md](VARIABLES.md) | 运行时变量与引擎标签的用途推断、证据、低置信度与兜底 |
| [CONDITIONS.md](CONDITIONS.md) | flag 位段、日期/时间、进度/协助人/物品/任务/聊天条件、未解清单与外部核对 |
| [READER.md](READER.md) | 阅读器数据格式、时间线对齐与显示规则、能力条件视图、跳转与深链、测试 |
| [工具清单](../tools/README.md) | 每个脚本的作用、执行顺序、自检与发布验证 |
| [数据与工具出处](../SOURCES.md) | 上游工具、许可证、字符集与外部链接 |

数据与推断报告的中间产物在 `_staging/`（不纳入 git）：

- `_staging/tag_inference.json`：标签逐条审计（`python tools/analyze_tags.py --write-report`）
- `_staging/condition_report.json`：条件语义审计（`python tools/analyze_conditions.py --write-report`）
- `_staging/screenshots/`：真实浏览器验证截图（`node tools/verify_reader_ui.js`）
