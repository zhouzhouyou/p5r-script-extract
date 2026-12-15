# P5R 对话脚本整理

把 Persona 5 Royal（中文版）的原始脚本反编译、清理、结构化，得到一份可检索、可连续阅读的中文剧本。

- **在线剧本阅读器**：<https://zhouzhouyou.github.io/p5r-script-extract/>
- **纯文本对话脚本**：`P5R_对话脚本/`（5,581 个文件，154,504 条）
- **可复现的整理工具**：`tools/`

原始输入是用 [CriFsV2Lib](https://github.com/Sewer56/CriFsV2Lib) 从正版游戏解包出的 `P5RScript`
目录（`.BF` / `.BMD` / `.MSG`），经 [Atlus Script Tools](https://github.com/tge-was-taken/Atlus-Script-Tools)
反编译后整理而成。本仓库不包含原始游戏文件。

---

## 仓库内容

| 路径 | 内容 |
| --- | --- |
| `reader/` | 在线阅读器本体与数据（`index.html` + `data/`），GitHub Pages 直接托管 |
| `P5R_对话脚本/` | 按来源文件归档的纯文本剧本与总目录 |
| `tools/` | 反编译封装、清洗、结构化、推断、测试与验证脚本 |
| `docs/` | 技术文档：提取流程、变量与标签、条件语义、阅读器实现 |
| `index.html` | 站点入口，重定向到 `reader/` |
| `SOURCES.md`、`LICENSE` | 数据/工具出处与许可证 |

`_staging/`（反编译中间产物）、`samples/`（格式样例）、`tools/reference/` 与
`tools/upstream-source/`（本地上游参考）不纳入 git；`_staging/` 可由工具重新生成，其余为本地参考/样例。

当前数据规模：2,648 个场景、158,903 条阅读器对话；纯文本 5,581 个文件；
标签与条件推断的统计、证据与未解项见对应文档。

---

## 部署

### GitHub Pages（当前方式）

1. 确认改动已提交并推送到 `main` 分支（仓库根目录就是站点根目录）。
2. 在 GitHub 仓库的 **Settings → Pages** 中选择 **Deploy from a branch**，
   分支选 `main`、目录选 `/ (root)`，保存。
3. 无需构建步骤：`reader/index.html` 与 `reader/data/` 已随仓库提供；根目录的
   `.nojekyll` 会关闭 Jekyll 处理，`index.html` 将访问者重定向到 `reader/`。
4. 等待 Pages 发布完成，访问：<https://zhouzhouyou.github.io/p5r-script-extract/>。

### 本地预览

浏览器不允许 `file://` 页面读取本地 JSON，所以需要起一个静态服务器（在仓库根目录执行）：

```powershell
python -m http.server 8777 --bind 127.0.0.1
# 打开 http://127.0.0.1:8777/ （会自动跳到 reader/）
```

---

## 文档

- [从零开始提取数据](docs/EXTRACTION.md) —— 解包、反编译、生成纯文本/阅读器/条件索引、校验
- [变量与引擎标签说明](docs/VARIABLES.md) —— `[var N]`、五维能力、芳泽名字、UI 标记等
- [流程条件语义](docs/CONDITIONS.md) —— flag 位段、日期/时间、进度/协助人/物品/任务/聊天与未解项
- [阅读器与时间线实现](docs/READER.md) —— 数据格式、时间线规则、能力条件视图与跳转、深链
- [工具与脚本清单](tools/README.md)
- [数据与工具出处](SOURCES.md)
- [文档索引](docs/README.md)

---

## 致谢与数据来源

本项目的脚本、flag 映射与核对资料来自以下来源（完整版本、许可与链接见 [SOURCES.md](SOURCES.md)）：

- **游戏原作**：Persona 5 Royal（中文版），版权归 **Atlus / SEGA** 所有；本项目仅作学习、检索与无障碍阅读之用。
- **解包与反编译**：[CriFsV2Lib](https://github.com/Sewer56/CriFsV2Lib)（Sewer56）用于解包，[Atlus Script Tools](https://github.com/tge-was-taken/Atlus-Script-Tools)（TGE）用于 `.BF`/`.BMD`/`.MSG` 反编译；提取步骤参考 [Persona Modding Docs](https://animatedswine37.github.io/persona-modding-docs/docs/getting-started/extracting-files/)；`tools/reference/` 保留其本地参考。
- **Flag 分区与社区命名**：[Amicitia Wiki — Persona 5/Flags](https://amicitia.miraheze.org/wiki/Persona_5/Flags)（CC BY-SA 4.0）；[ShrineFox/P5FlagComparer](https://github.com/ShrineFox/P5FlagComparer) v1.4（7,806 个 flag id / 4,941 个名字；已转存为 `tools/flag_names.json`，保留来源、版本与归属说明）；[ShrineFox/Persona-5-Mod-Menu](https://github.com/ShrineFox/Persona-5-Mod-Menu) 与 [Amicitia/Persona-5-Royal-Mod-Menu](https://github.com/Amicitia/Persona-5-Royal-Mod-Menu)（Section 起止、调试工具与少量人工命名）；[FearlessRevolution — P5R Cheat Table [Steam]](https://fearlessrevolution.com/viewtopic.php?t=21800)（Romance/Special 等命名与位序交叉验证）；[TCRF — Persona 5 Royal/Debug Scripts](https://tcrf.net/Persona_5_Royal/Debug_Scripts)（`/test/cv` flag 线索）。
- **函数签名核对**：[AnimatedSwine37/p5rpc.lib](https://github.com/AnimatedSwine37/p5rpc.lib)。

P5FlagComparer 仓库未另行声明许可证；本仓库按项目所有者授权转存其映射并署名，若原作者或 Amicitia Wiki 认为不妥，请提 issue，会立即移除并改回链接方式。

---

## 数据与范围

- 收录 P5R 中文版的剧情对话、协助人剧情、日常与城镇、战斗对白、设施对话与我的宫殿文本。
- 不纳入战斗 UI、教程、系统公告、存档/网络等非剧情文本。
- 流程脚本与文本编号对不上的场景会退回原序显示，不强行套用错误的时间线。
- 中文版把「坂本龙司」误写成「礼司」的数据错误已统一修正，修正记录保留在脚本与文档中。
- 更细的取舍与限制见 [阅读器与时间线实现](docs/READER.md) 与 [SOURCES.md](SOURCES.md)。

---

## 版权与免责

- 游戏脚本、角色名、台词等**版权归 Atlus / SEGA 所有**。本仓库对脚本的整理仅供
  **学习、检索与无障碍阅读**之用，不得用于商业用途。
- 本仓库自有的整理代码以 MIT 许可发布，详见 [LICENSE](LICENSE)；
  第三方工具与数据的出处、许可证见 [SOURCES.md](SOURCES.md)。

如果版权方认为本仓库有不当之处，请提 issue，会立即处理。
