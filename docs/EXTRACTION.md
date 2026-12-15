# 从零开始提取数据

这份文档说明如何从正版游戏文件重新生成仓库里的三类产物：

- `P5R_对话脚本/`：按来源文件归档的纯文本剧本
- `reader/data/`：阅读器数据（场景、时间线、条件索引、条件摘要、标签说明）
- `_staging/tag_inference.json`、`_staging/condition_report.json`：标签与条件的逐条审计报告

仓库根目录就是项目根目录，所有命令都在根目录或文中注明的子目录执行。

---

## 1. 准备

| 需要 | 用途 | 获取方式 |
| --- | --- | --- |
| 正版 P5R 游戏文件 | 提取出 `P5RScript`（`.BF` / `.BMD` / `.MSG`） | 用 [CriFsV2Lib](https://github.com/Sewer56/CriFsV2Lib) 解包 CPK；步骤见 [Persona Modding Docs](https://animatedswine37.github.io/persona-modding-docs/docs/getting-started/extracting-files/) |
| [Atlus Script Tools](https://github.com/tge-was-taken/Atlus-Script-Tools) Release | 反编译 `.msg` / `.flow` | 自行下载；本仓库不重新分发（GPL） |
| .NET 8 SDK | 构建 `tools/batch_msg`、`tools/batch_flow` | 微软官方 |
| Python 3.11+ | 清洗、结构化、推断、测试（仅标准库） | python.org |
| Node.js 22+ | 阅读器逻辑测试、浏览器与发布校验（`verify_reader_ui.js` 用内置 WebSocket；只跑纯逻辑测试时 18+ 也可） | nodejs.org |
| Chrome 或 Edge | `tools/verify_reader_ui.js` 的真实浏览器验证 | 本机浏览器 |

把 Atlus Script Tools 解压到任意目录，然后修改两个文件里的 `toolDir`：

- `tools/batch_msg/Program.cs`
- `tools/batch_flow/Program.cs`

解包出的 `P5RScript` 目录里应包含游戏原始脚本（用户自备，仓库不包含）。

`samples/`、`tools/reference/`、`tools/upstream-source/` 是本地参考材料，不纳入 git：
`samples/` 放少量 `.BF` 与反编译样例，`tools/reference/` 放从 Atlus Script Tools 摘录的
格式文档与反编译源码；上游链接见 [SOURCES.md](../SOURCES.md)。

---

## 2. 反编译

### 2.1 对话（.msg / .msg.h）

```powershell
cd tools\batch_msg
dotnet build -c Release
.\bin\Release\net8.0\batch_msg.exe `
    "C:\path\to\P5RScript" `
    "..\..\_staging\decompiled" `
    P5R_CHS P5R
cd ..\..
```

`P5R_CHS` 是简体中文字符集（繁体用 `P5R_CHT`），`P5R` 是游戏库。
输出 `_staging/decompiled/`，目录结构与 `P5RScript` 对应。

### 2.2 流程脚本（.flow）

```powershell
cd tools\batch_flow
dotnet build -c Release
.\bin\Release\net8.0\batch_flow.exe `
    "C:\path\to\P5RScript" `
    "..\..\_staging\flow" `
    P5R
cd ..\..
```

输出 `_staging/flow/`。两个批量工具都通过反射调用 `AtlusScriptLibrary.dll`，
输出与官方 `AtlusScriptCompiler -Decompile -Library P5R -Encoding P5R_CHS` 逐字节一致，
但省去了逐文件启动进程的开销。

`.BF` 是 flow script 容器，内部带 `MessageScriptSection`，所以一个 `.BF` 会同时产出
`.flow`、`.msg`、`.msg.h`；`.BMD` / `.MSG` 是独立的 message script。

---

## 3. 生成纯文本剧本

```powershell
python tools\build_script.py
python tools\apply_corrections.py
```

- `build_script.py` 解析 `.msg`，清理排版/立绘/语音/颜色等标签，运行时变量按
  `tools/tag_infer.py` 的推断结果改写为 `〔金额〕`、`〔场次〕` 等可读文本，写入
  `P5R_对话脚本/` 与 `00_总目录.md`。
- `apply_corrections.py` 应用译名修正（「礼司」→「龙司」）并补回历史文件的
  「【译名修正】」顶部注记；幂等，可重复执行。

注意：`build_script.py` 与 `apply_corrections.py` 都依赖 `tools/build_script.py` 里的
`SPEAKER_FIXES` / `HISTORICAL_SPEAKER_FIXES` / `HISTORICAL_FIXED_FILES`，不要单独复制脚本运行。

---

## 4. 生成时间线与阅读器数据

```powershell
python tools\build_timeline.py
python tools\build_reader.py
python tools\fix_reader_name.py
```

顺序不能颠倒：

- `build_timeline.py` 从 `_staging/flow` 解析选项分支与汇合点，产出 `_staging/timeline.json`。
- `build_reader.py` 读取 `_staging/timeline.json` 生成 `reader/data/timeline/*.json`；
  若该文件不存在，阅读器会禁用时间线模式并提示。同时生成 `reader/data/index.json`、
  `reader/data/scenes/*.json` 以及标签推断统计。
- `fix_reader_name.py` 修正阅读器数据中的同一处译名错误，并校验 JSON 合法。

阅读器数据与原始 `.msg` 的对应关系、时间线对齐规则、条件折叠、能力条件视图等细节见
[阅读器与时间线实现](READER.md)。

---

## 5. 生成条件索引与标签/条件审计

```powershell
python tools\build_conditions.py          # reader/data/conditions.json + condition-terms.json
python tools\analyze_tags.py --write-report   # _staging/tag_inference.json
python tools\analyze_conditions.py --write-report  # _staging/condition_report.json（全量扫描 .flow，较慢）
```

- `build_conditions.py` 需要 `reader/data/`；其中「流程能力判定」还需要 `_staging/flow` 与
  `_staging/decompiled/*.msg.h`。缺少 `_staging/flow` 时仍会生成等级提示与条件摘要，
  但没有流程判定条目。
- 变量/标签推断依据与完整规则见 [变量与引擎标签说明](VARIABLES.md)。
- 条件语义、flag 位段与未解清单见 [流程条件语义](CONDITIONS.md)。

---

## 6. 自检

```powershell
python tools\test_tag_infer.py        # 标签推断 + 数据不变量（37 项）
python tools\test_conditions.py       # 条件推断 + 能力条件数据（91 项）
node tools\test_tag_render.js         # 前端占位标签渲染（17 项）
node tools\test_timeline_render.js    # 时间线渲染（96 项）
node tools\test_nav_toggle.js         # 导航逻辑（26 项）
node tools\test_scene_load.js         # mock DOM 下执行 boot()/openScene()（13 项）
node tools\verify_timeline_e2e.js     # 真实数据全量 e2e（条件默认隐藏、选项零隐藏）
node tools\verify_reader_ui.js        # 真实浏览器（Chrome/Edge 无头，66 项 + 截图）
```

`verify_reader_ui.js` 会起临时静态服务器，通过 Chrome DevTools Protocol 驱动真实浏览器，
并写截图到 `_staging/screenshots/`；不依赖 Playwright。

---

## 7. 数据格式与修正说明

### .msg 基本结构

```text
[msg 条目名 说话人]          ← 一条对话；说话人可省略，[0] 表示主角（可变名）
[s]第一行[n]第二行[w][e]      ← 每个 [s]...[e] 是一屏
```

- `[sel NAME top]`：选项菜单，其后的每个 `[s]...[e]` 是一个选项。
- 行内还有排版/立绘/语音/颜色/函数标签；有名字的函数标签会被反编译成 `[cut]`、`[coop]` 等。
- 原始文本保留在 `_staging/decompiled/`；阅读器数据里每条对话同时保留原文 `t` 与清洗文本 `c`。
- 运行时的 `[var N]`、`[stIcon]` 等标签如何推断与展示，见 [变量与引擎标签说明](VARIABLES.md)。

### 译名修正的审计

中文版数据把「坂本龙司」误写成「礼司」。`_staging` 修正后，`build_reader.py` 重建时
`dataFixes` 计数为 0（字段保留）；历史修正通过 `HISTORICAL_SPEAKER_FIXES` /
`HISTORICAL_FIXED_FILES` 记录在 `tools/build_script.py`，`apply_corrections.py` 会为受影响
文件补回顶部注记，`00_总目录.md` 保留修正说明。详见 [SOURCES.md](../SOURCES.md) 第 5 节。

### 未能反编译的文件

- 流程：1 个 —— `FIELD\MY_PALACE\HIT\MHIT_022_058.BF`，官方反编译器自身抛异常。
- 对话：16 个 —— 4 个纯文本 `.msg` 与 12 个 `TUTORIAL`；纯文本本身已可读，TUTORIAL 不纳入。

---

## 8. 已知边界

- 流程与文本编号并不总能对齐：阅读器会退回原序；规则见 [阅读器与时间线实现](READER.md)。
- 变量用途、条件语义都是**基于语料与代码的推断**，不是运行时真值；低置信度与未解项在各文档标注。
- `_staging` 是可重建的中间产物，不纳入 git；体积较大，重建需要游戏文件与上游工具。
- 游戏版本/语言不同可能导致消息函数表差异；本仓库只针对当前中文版数据。
