# 流程条件语义

这份文档记录 `.flow` 流程脚本里**条件表达式**的语义梳理：哪些能从代码/文本证据推断，
哪些只是按调用点聚类，哪些仍未解。对应的数据与运行时逻辑：

- 推断与规则：`tools/condition_infer.py`（68 个已描述函数、23 条可读提示规则、6 个 flag 位段）
- 数据生成：`tools/build_conditions.py` → `reader/data/conditions.json`、`reader/data/condition-terms.json`
- 审计脚本：`tools/analyze_conditions.py --write-report` → `_staging/condition_report.json`
- 测试：`python tools/test_conditions.py`

> 阅读器始终保留**原始条件表达式**；可读摘要是附加在旁边的辅助（`⟶ ...`），不是替代。

---

## 1. 结论速览

| 类别 | 能否推断 | 依据 / 置信度 |
| --- | --- | --- |
| 条件里的局部变量（`var` / `sVar`） | 否（只保留原始表达式） | flow 局部状态；选项分支里的 `var` 已由结构化时间线还原为选项文字，其余无法全局赋值 |
| 全局 flag 位 `BIT_CHK((bank + offset))` | Section/全局编号已证实；单个位部分有社区名 | Section 0–5 起止来自 `sRoyalBits`/Amicitia；现成社区映射 P5FlagComparer 覆盖本地 2,255 个 bit id 中的 1,291 个；其余只显示 Section/全局编号 |
| 日期 `CHK_DAYS` / `CHK_DAYS_STARTEND` | 是 | 参数形状与游戏日历吻合；high |
| 时段 `GET_TIME()` | 只确认是 0–6 的编号 | 精确时段名未证明；提示只显示数值；low |
| `GET_MONTH` / `GET_DAY` / `GET_DAYOFWEEK` / `GET_TOTAL_DAY` | 是 | high |
| `GET_YASUMI_SET_DAYS(月, 日)` | 基本是：是否休息日/假期 | 函数名 YASUMI（休み）、参数为月/日、用于聊天与日程门槛；medium |
| `TBL_365_VALUE(n)` | 否 | 365 日日程表；参数 3/5/6/7/9，比较值多为 0/1；列义未解 |
| 五维能力 `GET_PC_PARAM_LV(1, N)` | 是 | 用 CORP002/003/012/005 的门槛文本交叉验证；high |
| 协助人 `CMM_GET_LV` / `CMM_EXIST` / `CMM_CHK_LVUP` | 是（编号表部分） | 16 个编号与 CORP 文件/coop 参数/E698 恋爱位配对对应；其余保持 `协助人#N` |
| 任务 `MISSION_GET_STATE` | 函数语义清楚，枚举未验证 | 常见比较值 5/0/1/2/3；提示只显示数值 |
| 物品 `GET_ITEM_NUM`、计数 `GET_COUNT` | 函数语义清楚 | 物品数量 / 全局计数器；具体 item/counter id 多数未解 |
| 聊天 `CHAT_CHECK_READ/SWITCH/ARRIVAL` | 是（方向明确） | 已读/开关/到达；`-1` 为整体检查；medium |
| 战斗 / 场景控制（`AI_*`、`BTL_*`、`MDL_*`、`FLD_CAMERA_*` 等） | 不强行翻译 | 语义非剧情；保持原文 |

---

## 2. 条件规模

数据来自 `reader/data/timeline/*.json` 与 `_staging/flow/**/*.flow`（2026-12 当前语料）：

| 指标 | 数量 |
| --- | ---: |
| 时间线分支节点 | 162,990 |
| 时间线 `tl.dyn` 条目 | 119,571 |
| 条件片段（按 ` / ` 拆分，含重复） | 557,877 |
| 唯一条件片段 | 23,512 |
| 带可读提示的唯一片段 | 6,821（29.0%） |
| 提示置信度（唯一片段） | high 1,897 / medium 4,549 / low 375 |
| flow 条件行 | 298,324 |
| 条件里出现的不同函数 | 194 |
| `BIT_ON/OFF/CHK` 调用总数 | 145,713 = 位段形式 123,339 + 直接 bit 504 + 动态 21,870 |

未被提示覆盖的主要是 `var`/`sVar` 等局部变量比较与复合表达式；这不代表它们“不可理解”，
而是它们属于某个 flow 的局部状态，离开所在函数后没有唯一含义。**不猜**是这里的原则。

可读提示分类（唯一片段）：

| 分类 | 片段数 | 典型内容 |
| --- | ---: | --- |
| 进度标志 | 3,369 | `BIT_CHK` 位段 |
| 日期/时间 | 951 | 日期、时段、月份、星期、假期、天气 |
| 计数/进度 | 804 | `GET_COUNT` |
| 混合 | 527 | 同时包含多种谓词 |
| 进度/协助人 | 320 | `CMM_*`、邀请位 |
| 任务/进度 | 319 | `MISSION_GET_STATE` |
| 物品/进度 | 241 | `GET_ITEM_NUM` |
| 进度/物品 | 149 | `CMM_BOOK_READ_END` |
| 能力 | 127 | `GET_PC_PARAM_LV` |
| 聊天/进度 | 14 | `CHAT_CHECK_*` |

按规则统计（唯一片段命中数）：`bit-flag` 5,476、`counter` 961、`date-range` 620、`date-exact` 496、
`mission-state` 406、`confidant-level` 371、`item-count` 286、`time-slot` 161、`book-read` 161、
`confidant-exist` 152、`stat-level` 148、`day` 97、`weather` 83、`month` 43、`weekday` 15、
`chat-read` 10、`confidant-lvup` 10、`holiday` 9、`chat-arrival` 9、`total-day` 9、`chat-switch` 8、
`invite-work` 6、`chat-hold` 2。

---

## 3. Flag 位、Section 与全局编号

### 3.1 编号结构（已证实）

`BIT_CHK((0x10000000 + 720)) == 1` 的参数是一个整数 bit id，写作 **(位段基准 base + 位偏移 offset)**。
`base` 的十六进制前缀表示 **Flag 分区 Section**；反编译器的注释会把最终全局编号算出来：

```text
// E698_001.BF.flow:1154
// bit id (268435456) + (720) = 3792
```

证据链：

- `tools/reference/FlowScriptDecompiler.cs:16`：`sRoyalBits = { 0, 3072, 6144, 11264, 11776, 12288 }`（本地保留的上游源码）。
- 同文件 `:399`：`sum = sRoyalBits[sum >> 28] + sum & 0x0fffffff;`，`:409` 生成 `// bit id {base} + {offset} = {sum}`。
- 因此 **Section = base >> 28**，**全局编号 = Section 起点 + offset**；`0x10000000+720` → Section 1 → 3072+720 = **3792**。
- 本地反编译注释还给出了其他基准的实例：`0x20000000+4058 = 10202`（6144+4058）、
  `0x30000000+310 = 11574`（11264+310）、`0x40000000+228 = 12004`（11776+228）、
  `0x50000000+75 = 12363`（12288+75）；`0` 基准的注释为 `(0) + (N) = N`。
- [Amicitia Wiki — Persona 5/Flags](https://amicitia.miraheze.org/wiki/Persona_5/Flags)：页面给出 P5 与 P5R 的 Section 表，
  P5R 区间为 `0–3071 / 3072–6143 / 6144–11263 / 11264–11775 / 11776–12287 / 12288–12799`，合计 **12,800**。
  注意：页面开头写的 8,960 是 P5 的数量（P5 表到 8959）；P5R 的 12,800 来自 P5R 表。
- [ShrineFox/Persona-5-Mod-Menu](https://github.com/ShrineFox/Persona-5-Mod-Menu) 的 `Builder/Classes/Flag.cs` 也写着
  `sRoyalBits = { 0, 3072, 6144, 11264, 11776, 12288, 12800 }`，`ModMenu.flow` 中 P5R 的 `gBitFlagAmount = 12800`。
- 上游 `Atlus-Script-Tools/.../Enums.json` 的 `Flag.Section1` 写作 **3702**，与上式、Amicitia 表、反编译注释（3792）都不一致，
  应是该枚举的笔误；本文以 `sRoyalBits`、Amicitia 表和反编译注释为准。

| Section | 前缀 | 全局范围 | 数量 |
| ---: | --- | --- | ---: |
| 0 | `0x00000000` | 0–3071 | 3072 |
| 1 | `0x10000000` | 3072–6143 | 3072 |
| 2 | `0x20000000` | 6144–11263 | 5120 |
| 3 | `0x30000000` | 11264–11775 | 512 |
| 4 | `0x40000000` | 11776–12287 | 512 |
| 5 | `0x50000000` | 12288–12799 | 512 |
| **合计** | | **0–12799** | **12,800** |

### 3.2 位段用途（结合社区命名重估）

位段用途仍不是官方定义；这里用「调用点分布 + 社区映射里的名字」交叉判断，medium/low 仅为推断置信度：

| 位段 | 调用数 | 偏移范围（不同偏移） | 社区命名样本 | 推断用途 / 置信度 |
| --- | ---: | --- | --- | --- |
| `0x00000000` | 17,042 | 0–2449（956） | 731 个命名：日期事件、藏身处、教程、Mementos/Palace 进度 | 剧情/日常事件标志 · medium |
| `0x10000000` | 39,800 | 1–2337（1425） | 782 个命名：协助人事件、3792–3802 恋爱/关系标志 | 事件/协助人/恋爱标志 · medium |
| `0x20000000` | 54,624 | 3–5119（3728） | 3032 个命名：地图/外出地点、队伍跟随、家具、疲劳（如 +195 吉祥寺、+2051 快速旅行相关） | 场景/日常/队伍标志 · medium |
| `0x30000000` | 4,120 | 0–473（232） | 123 个命名：导航员（+13 双叶）、Showtime、战斗事件 | 队伍/演出/战斗事件标志 · low |
| `0x40000000` | 6,934 | 3–511（117） | 94 个命名：队伍可用性、暂停菜单、天气覆盖、NG+、Black Mask（+272）、天鹅绒房间最终形态（+155） | 系统/队伍/特殊事件标志 · low |
| `0x50000000` | 818 | 10–341（72） | 179 个命名：日期事件、教程、Mementos/Palace 进度（全是通关记录名） | 剧情/教程/迷宫进度标志 · low |

调用点分布（旧证据，仍然有效）：`0x20000000` 集中在 FIELD/INIT、FIELD/HIT、CAMP/CHAT；
`0x10000000` 集中在 EVENT_DATA/SCRIPT、FIELD/NPC；`0x40000000` 与 `0x30000000` 偏 FIELD/BOX、BATTLE；
`0x50000000` 偏 FIELD/INIT、BATTLE/TALK。社区命名与这个分布大体吻合，因此对 3–5 段只给 low 置信度。

### 3.3 `0x10000000 + 720` 到底是什么

`0x10000000+720` 的全局编号是 **3792**。社区映射给出：**`[Wiki] Protag in romantic relationship with Makoto`**，
即 **「与真（新岛真）成为恋人」的恋爱关系 flag**。这不是只靠名字猜的，有四处交叉验证：

1. **社区映射**：`ShrineFox/P5FlagComparer` v1.4 的 `february2_flagnamesonly_wiki.json` 中，3792–3800 连续为
   Makoto / Haru / Ann / Futaba / Chihaya / Takemi / Kawakami / Ohya / Hifumi 的 “Protag in romantic relationship with …”。
2. **Cheat Table**：FearlessRevolution 的 P5R Cheat Table 把 Romance Flag 的 bit 0–8 依次标为
   Makoto、Haru、Ann、Futaba、Chihaya、Takemi、Kawakami、Ohya、Hifumi；与 3792–3800 的顺序完全一致。
3. **流程读点**：`E698_001.BF.flow:1141` 的过程名就是 `MAKOTO_RANKUP_INVITE_CHAT()`；它在 `var20 == 9` 时
   `if (BIT_CHK((0x10000000 + 720)) == 1) var21 = 410; else var21 = 409;`（`:1166–1176`），决定真 rank 9 的邀请聊天。
4. **流程写点**：`CAMP/CHAT/SCRIPTCHAT_401.BF.flow:604–610` 在 `var13 == 9` 且
   `BIT_CHK((0x10000000 + 729)) == 1`、`BIT_CHK((0x10000000 + 720)) == 0` 时 `BIT_ON(720)` 并 `TROPHY_REQUEST(117,0)`；
   其中 729 = 全局 3801，对应映射里的 `Protag in romantic relationship with Makoto (Triggered Immediately with dialogue option)`。
   同类写入还出现在 `SCRIPTCHAT_402..410` 等聊天脚本。

3792–3802 的社区名字（本地只把一小部分写入提示，见下）：

| 全局编号 | 节/偏移 | 社区名（原文 / 中文） |
| ---: | --- | --- |
| 3792 | 1 #720 | Protag in romantic relationship with Makoto / 与真（新岛真）成为恋人 |
| 3793 | 1 #721 | … with Haru / 与春（奥村春）成为恋人 |
| 3794 | 1 #722 | … with Ann / 与杏（高卷杏）成为恋人 |
| 3795 | 1 #723 | … with Futaba / 与双叶（佐仓双叶）成为恋人 |
| 3796 | 1 #724 | … with Chihaya / 与千早（御船千早）成为恋人 |
| 3797 | 1 #725 | … with Takemi / 与武见（武见妙）成为恋人 |
| 3798 | 1 #726 | … with Kawakami / 与川上（川上贞代）成为恋人 |
| 3799 | 1 #727 | … with Ohya / 与大宅（大宅一子）成为恋人 |
| 3800 | 1 #728 | … with Hifumi / 与一二三（东乡一二三）成为恋人 |
| 3801 | 1 #729 | … with Makoto (Triggered Immediately with dialogue option) / 与真成为恋人（选项触发） |
| 3802 | 1 #730 | … with Haru (Triggered Immediately with dialogue option) / 与春成为恋人（选项触发） |

其余常用社区标注（`condition_infer.FLAG_NAMES` 中约 30 个中文精选名覆盖这些关键位；完整映射见下）：6147 疲劳状态、6339 解锁吉祥寺、
10149 解锁井之头公园、10161 解锁水道桥、11276 摩尔加纳导航员、11277 双叶导航员、
11824/11825/11828/11829 队伍成员可用、11790 NG+、11792–11795 天气覆盖（晴/雨/阴/雪）、11876 难度 MERCILESS、
11931 天鹅绒房间最终形态、12048 黑面具明智、164 第三学期标志。

### 3.4 现成的社区映射与覆盖率

**有现成的 bit 级映射**：`ShrineFox/P5FlagComparer` v1.4 的 `february2_flagnamesonly_wiki.json`
（Release 说明：名字取自 Amicitia Wiki，并叠加作者 P5R 通关的 flag 对比）：

- 文件含 **7,806** 个 id 映射；其中 **4,941** 个有名字（340 个 `[Wiki]` 名 + 4,601 个通关记录名），
  2,865 个为 `[Wiki] Potentially Unused`；id 范围 2–12,783。
- 名字质量参差：`[Wiki]` 名较像正式描述（如 `Unlock Kichijoji`、`Futaba as navigator`）；
  通关记录名是带日期/事件的长句，且同一事件会带数字后缀（如 `5/19 Yusuke Awakening 31`），适合定位，不适合当正式名称。
- 本地条件提示里的 2,255 个唯一 bit id 中：**1,291 个有社区名**（1,124 个通关名 + 167 个 `[Wiki]` 名），
  82 个为 Potentially Unused，882 个在映射里没有。
- 因此不能把社区表当作完整真值；完整映射已转存到 `tools/flag_names.json`（含 7,806 个 id 与来源/许可元数据），
  `condition_infer.py` 会为所有非 `Potentially Unused` 的已映射 bit 追加「社区标注：…」，`FLAG_NAMES` 只覆盖约 30 个关键位的中文精选名。
  仍缺失/标记 unused 的 bit 只显示 Section 与全局编号。

### 3.5 单个 bit 与动态 bit 的边界

- 对没有社区名的 bit，只显示 Section/偏移/全局编号，不编造事件名。
- 动态 bit（`BIT_CHK(var4)`、`BIT_CHK(((0x40000000 + 48) + (var5 - 1)))`）共 21,870 次，偏移依赖运行时变量，
  无法静态给出全局编号；仅 504 次是直接 bit 数字（如 `BIT_CHK(627)`），也不在当前映射的展示范围里。
- 想进一步确认单个 bit，可按社区方法搜索写入点：全量 `.flow` 中搜 `BIT_ON((base + offset))` / `BIT_OFF`，
  看所在过程名、分支与 `.msg`；再结合运行时 `PrintOnFlags`/`PrintEnabledBits` 对比。
  本文的 720 示例就是这条路径 + 社区映射 + Cheat Table 交叉验证的结果。

---

## 4. 日期、时间与日历

### 4.1 `CHK_DAYS(月, 日)`

- 5,380 次条件调用，314 组不同参数；参数范围与“月、日”完全吻合（月 1–12、日 1–31，可出现十六进制）。
- 高频：`4,1`（×161）、`6,5`（×101）、`2,2`（×64）、`12,24`（×59）、`5,1`（×57）。
- 结论：`== 1` 表示“今天是这个日期”，`== 0` 表示“不是”。**high**。

### 4.2 `CHK_DAYS_STARTEND(起始月, 起始日, 结束月, 结束日)`

- 5,995 次，693 组不同参数；例如 `12,18,12,31`（×284）、`1,22,2,2`（×102）、
  `10,11,10,21`（×91）、`4,9,5,1`（×69）、`4,1,11,1`（×45）。
- 参数四元组按“月, 日, 月, 日”读取时全部落在合法日历范围；`4,1,11,1` 对应 4 月 1 日至 11 月 1 日，
  `4,9,5,1` 对应 4 月 9 日至 5 月 1 日，`12,18,12,31` 对应 12 月 18 日至 12 月 31 日。
- 参数里可能有简单表达式（如 `(2 - 1)`）与十六进制（如 `0x10`）；reader 的可读摘要会安全求值。
- 结论：`== 1` 表示日期落在闭区间内，`== 0` 表示不在。**high**。

### 4.3 `GET_TIME()`：时段编号，精确名称未解

- 3,357 次条件调用；其中 `GET_TIME() == N` 形式 2,870 次，取值分布：0×248、1×49、2×16、3×620、4×528、5×1342、6×67（其余为与变量比较或嵌套在复合表达式里）。
- 函数语义是“当前时段”；但把 0–6 逐值映射到“早晨/放学后/傍晚/夜晚”等名称，没有找到
  文字证据或官方定义。**low**，提示只显示“时段 = N”/“时段 ≥ N”。

### 4.4 其他日期/天气函数

- `GET_MONTH()`、`GET_DAY()`、`GET_DAYOFWEEK()`、`GET_TOTAL_DAY()`：月份/日/星期/累计天数，**high**。
- `GET_WEATHER()`、`GET_WEATHER_DETAIL()`、`GET_DAY_WEATHER(...)`、`GET_DAY_WEATHER_DETAIL(...)`：
  天气查询，**medium**；枚举值未映射成中文天气名。
- `GET_YASUMI_SET_DAYS(月, 日)`：YASUMI（休み）日历检查；412 次调用，参数来自月/日变量，
  或直接 `GET_MONTH(), GET_DAY()`；`== 1` 表示休息日/假期，`== 0` 表示不是。**medium**。
- `CHK_CMB_SPECIAL_TIME()`：合成/天鹅绒房间特殊时段；**medium**。
- `CHK_EX_SEASON(n)`：季节类判定；具体枚举未确认，**low**。

### 4.5 `TBL_365_VALUE(n)`：未解

- 2,549 次条件调用；参数只有 3（×2,100）、6（×220）、5（×144）、9（×69）、4（×11）、7（×5）；
  比较值多为 0/1（如 `TBL_365_VALUE(3) == 0`），常与日期/聊天/天气条件同现。
- 可以确定它是“365 日日程表”的某个字段查询，但**每个参数对应哪一列**没有证据：
  不把它翻译成“假期/天气/考试”等具体含义。**未解**。

---

## 5. 进度、协助人、物品、任务、聊天

### 5.1 五维能力 `GET_PC_PARAM_LV(1, N)`

746 次条件调用；第二参 0–4 与 `stLabel` 同序：0 知识 / 1 魅力 / 2 灵巧 / 3 勇气 / 4 体贴。
交叉验证（消息文本 ↔ flow 条件）：

| 文件 | 条件 | 对应消息原文 |
| --- | --- | --- |
| `FIELD/NPC/CORP002.BF.flow` | `GET_PC_PARAM_LV(1, 0) >= 3` | 以现在的知识，真不会感兴趣的……如果有知识等级 3 的话 |
| `FIELD/NPC/CORP002.BF.flow` | `GET_PC_PARAM_LV(1, 1) >= 5` | 为了让荣子认可，魅力要有等级 5 才可以 |
| `FIELD/NPC/CORP003.BF.flow` | `GET_PC_PARAM_LV(1, 2) >= 5` | 如果灵巧等级有等级 5 的话…… |
| `FIELD/NPC/CORP012.BF.flow` | `GET_PC_PARAM_LV(1, 3) >= 4` | 如果有等级 4 程度的勇气，就应该可以询问了 |
| `FIELD/NPC/CORP005.BF.flow` | `GET_PC_PARAM_LV(1, 4) >= 5` | 如果没有等级 5 程度的体贴的话…… |

### 5.2 协助人 `CMM_*`

- `CMM_GET_LV(id)`（4,090 次条件调用）是协助人等级；`CMM_EXIST` 是是否解锁；
  `CMM_CHK_LVUP` 是可升级；`CMM_BOOK_READ_END` 是书籍读完。
- `id` 不是 `C0NN` 文件号。通过与 `CORPxxx` 文件、coop 参数、E698 恋爱位配对交叉验证，确认了 16 个：
  1=摩尔加纳、3=新岛真、4=奥村春、5=喜多川佑介、6=佐仓惣治郎、7=高卷杏、8=坂本龙司、
  10=佐仓双叶、11=御船千早、13=岩井宗久、14=武见妙、15=川上贞代、16=大宅一子、
  17=织田信也、18=东乡一二三、33=芳泽（霞/堇）。
- 15/16 的依据：`E485_340.BF.flow` / `E749_101.BF.flow` 的 OR 链把 `0x10000000+726`（3798，川上恋爱）与 `CMM_GET_LV(15)==10`、
  `0x10000000+727`（3799，大宅恋爱）与 `CMM_GET_LV(0x10)==10` 配对；与 P5FlagComparer 的名字顺序一致。
- 其余常见 id（9、12、19、20、21、23–31、34–37）未找到足够稳定的对应，提示中保持 `协助人#N`。
  例如 8（坂本龙司）出现 377 次，9 出现 221 次但未确认。

### 5.3 任务、物品、计数

- `MISSION_GET_STATE(id)`（1,640 次条件调用）：任务/委托状态；比较值分布为 5×598、0×400、
  1×190、2×159、3×141、6×19；具体枚举含义未确认，提示只显示“任务#id 状态 = 值”。
- `GET_ITEM_NUM(itemExpr)`（3,939 次）：持有道具数量；`0x2000+...` 是常见道具/书 ID 区间。
- `GET_COUNT(id)`（6,875 次）：全局计数器；id 含义各异，已知 162 与筹码数、218 与回合/期限相关，
  但未建立全量 id 表；提示只显示“计数器#id = 值”。
- `GET_ITEM_ATTACK`、`GET_ITEM_TYPE` 等道具属性函数语义清楚，用于装备/战斗条件。

### 5.4 聊天与场景

- `CHAT_CHECK_READ`（3,341 次）：聊天是否已读；`CHAT_CHECK_SWITCH`（1,562 次）：聊天开关；
  `CHAT_CHECK_ARRIVAL`（1,399 次）：聊天是否到达；`CHAT_CHECK_HOLD`：是否暂停；
  `CHAT_GET_ARRIVAL_MONTH/DAY`：到达月/日。`-1` 常作为“整体/任意”检查（无文字定义，**medium**）。
- `FLD_*` 系列是场景/迷宫/NPC 状态：`FLD_CHECK_MORGANA_BAG`（2,810 次，摩尔加纳是否以包/猫形态同行）、
  `FLD_UMBREALLA_CHECK_USE`（1,363 次，是否打伞）、`FLD_GET_MAJOR/MINOR`（当前场景编号）、
  `FLD_LOCAL_FLAG_CHK`（1,891 次，局部标志 49152+N）、`FLD_NPC_EXIST_GROUP_VALUE`、
  `NPC_EXIST_VALUE`、`FLD_CHECK_MOUSE`、`FLD_GET_POS_INDEX` 等，**medium**。
- `FLD_LOCAL_FLAG_CHK` 的局部标志与全局 `BIT_CHK` 是两套体系：前者是场景/事件局部状态，
  参数常见 `49152 + N`（0xC000 + N）；不要把两者混成一张 bit 表。

### 5.5 函数词典的位置

`tools/condition_infer.py` 的 `FUNCTIONS` 收录了 **68 个**条件/状态函数的分类、置信度与说明；
`analyze_conditions.py --write-report` 会列出全部 194 个条件函数及其调用次数、示例。
新增语义时优先改 `FUNCTIONS` / `FLAG_BANKS` / `RULES`，然后跑 `test_conditions.py` 与
`build_conditions.py`，不要只手改 JSON。

---

## 6. 未解清单

| 未解项 | 现状 | 需要什么才能解 |
| --- | --- | --- |
| 本地变量 `var` / `sVar` | 只能回到具体 flow 上下文；选项分支已结构化 | 逐函数的变量数据流分析，或运行时追踪 |
| 单个 flag 位 | Section/全局编号已确定；社区映射覆盖本地 1,291/2,255 个 bit id（1,124 通关名 + 167 [Wiki] 名）；882 个缺失、82 个 Potentially Unused | 更完整的官方/社区 bit 表，或运行时记录 BIT_ON 调用点；通关记录名需人工核对 |
| 动态 flag `BIT_CHK(var)` | 偏移依赖运行时变量，无法静态化 | 运行前值；不猜 |
| `TBL_365_VALUE` 6 个参数 | 只知道是 365 日日程表；参数 3/6/5/9/4/7 | 查表定义或对照游戏内日历翻页验证 |
| `GET_TIME` 0–6 名称 | 只保留数值 | 游戏时间槽文档或对照 UI 的时段 |
| 任务/天气/星期枚举 | 函数语义清楚，数值名称未验证 | 游戏内枚举定义 |
| CMM 其余 id | 16 个已验证，其余保持 `#N` | 协助人角色表或更多交叉验证 |
| 战斗/场景控制函数 | `AI_*`、`BTL_*`、`MDL_*`、`FLD_CAMERA_*` 等不翻译 | 不影响剧情阅读，保持原样 |

---

## 7. 外部资料、社区调研与 Gemini 说法核对

> 调研日期：2026-12-16。联网走 Clash（127.0.0.1:7897）；下载的页面、仓库与 Cheat Table 放在
> `_staging/research/`（不纳入 git）。出处汇总见 [SOURCES.md](../SOURCES.md) 第 8 节。

### 7.1 社区与现成资料

| 来源 | 访问结果 | 是否含现成 bit → 事件映射 | 对 720 / 3792 |
| --- | --- | --- | --- |
| [Amicitia Wiki — Persona 5/Flags](https://amicitia.miraheze.org/wiki/Persona_5/Flags) | 可访问（2026-12-16，页面最后修改 2025-10-05） | **只有 Section 区间表**；没有 bit 名。P5 开头写 8,960 flags；P5R 表列到 12799（合计 12,800） | 无 |
| 本地 `tools/reference/FlowScriptDecompiler.cs`（上游 Atlus Script Tools） | 本地/上游可查 | `sRoyalBits` 与 `// bit id (base) + (offset) = 全局编号` 注释；只有结构 | 给出 3072 + 720 = 3792，无名字 |
| 上游 `Persona5Royal/Modules/Common/Enums.json` | 可下载 | `FlagSection` 枚举；`Section1` 写成 **3702**，与其它证据矛盾，疑为笔误 | 不采用该值 |
| [ShrineFox/P5FlagComparer](https://github.com/ShrineFox/P5FlagComparer) v1.4 | Release 1.4 可下载（`P5RFlagComparer.v1.4.zip`）；**已转存为 `tools/flag_names.json`** | **现成映射**：`february2_flagnamesonly_wiki.json` 有 7,806 个 id、4,941 个有名（340 `[Wiki]` + 4,601 通关记录）、2,865 Potentially Unused；另有约 100 MB 通关对比（未使用） | **3792 = Protag in romantic relationship with Makoto**；3792–3800 与 CT 一致 |
| [ShrineFox/Persona-5-Mod-Menu](https://github.com/ShrineFox/Persona-5-Mod-Menu) | 活跃（2026-06 仍有提交） | `Flag.cs` 的 `sRoyalBits` 到 12800；`gBitFlagAmount` 8960/12800；`Flags/` 分类有一批命名（地图、家具、队伍、Showtime 等）；`PrintOnFlags` 可动态导出 | 无 720/3792；可作运行时排查工具 |
| [Amicitia/Persona-5-Royal-Mod-Menu](https://github.com/Amicitia/Persona-5-Royal-Mod-Menu) | 可访问；仓库 **archived**，README 指向 ShrineFox 新版 | 有 `PrintEnabledBits()`，但循环是 `i < 8960`（P5 数量），**覆盖不到 P5R 的 12,800**；少量注释（4099 tired、0x40000000+272 Black Mask、+155 Sumire?） | 无 720/3792 |
| [FearlessRevolution — P5R Cheat Table [Steam]](https://fearlessrevolution.com/viewtopic.php?t=21800) | 可下载 CT（8.4 MB） | 有人工命名条目：Romance Flag（9 位）、Special Flag（Akechi/Sumire 技能、第三学期）、Showtime、Confidant、NG+、Thieves Den 等；**用内存地址/位偏移，不是 flow bit id** | 无 3792；但 Romance bit 0–8 的顺序（Makoto、Haru、Ann、Futaba、Chihaya、Takemi、Kawakami、Ohya、Hifumi）与 3792–3800 完全一致 |
| [TCRF — Persona 5 Royal/Debug Scripts](https://tcrf.net/Persona_5_Royal/Debug_Scripts) | 页面被 Cloudflare 拦截，curl 取不到；搜索摘要可见 | 提到中文版 `/test` 目录有 `cv`（flag data for story points） | 不是公开 bit 表；本地 `P5RScript` 也没有 test/cv |
| Amicitia Discord | 无公开网页索引；没有账号/邀请无法检索 | 未找到导出的 flag 清单 | 未证实 |
| GitHub Randomizer / Skip Intro | 用 API 搜过 `p5r randomizer`、`persona 5 royal randomizer`、`persona 5 royal skip intro` 等 | 未找到含 flag 表的 P5R Randomizer / Skip Intro 仓库；只有 `persona5royal-chaosmod`、BGME 等随机事件/音乐 mod；网页上的 “Royal Randomizer” 是敌人随机 mod | 无 |
| 其他 | `Luckyseer/p3r-save-editor` 没有 flag 表；`p5rpc.lib` 只有函数签名；`Ruimusume/P5R` 是 item ID | 无 | — |

**怎样看这份现成映射：** P5FlagComparer 的 JSON 是社区整理，不是官方表；`[Wiki]` 名较像描述，通关记录名带日期和数字后缀，
并且只覆盖 7,806 / 12,800 个 id。它仍然很有用：本地条件里 2,255 个唯一 bit id 有 1,291 个能得到社区名；
这次据此把 720 定位到「与真成为恋人」，并交叉验证了 3792–3800 的恋爱位。

**转存/许可/归属：** Amicitia Wiki 内容为 CC BY-SA 4.0；`ShrineFox/P5FlagComparer` 的 Release 没有另行声明许可证。
经项目所有者同意，本仓库已把映射转存为 [`tools/flag_names.json`](../tools/flag_names.json)，保留来源、版本、检索日期、许可与归属说明；
README 的「致谢与数据来源」列出该来源，若原作者或 Amicitia Wiki 有异议会移除。`condition_infer.FLAG_NAMES` 只保留约 30 个关键位的中文精选名。

### 7.2 Gemini 说法的逐条核对

| Gemini 的说法 | 结论 | 核对依据 / 修正 |
| --- | --- | --- |
| “P5R 共有 12,800 个 Flag，分 Section 0–5” | ✅ 证实（需注来源） | Amicitia P5R 表合计 12,800；ShrineFox `sRoyalBits` 以 12800 结尾、`gBitFlagAmount=12800`。页面开头 8,960 是 P5 数量 |
| “0x10000000 → Section 1，起点 3072；0x20000000 → 6144；0x30000000 → 11264” | ✅ 证实，但**不完整** | 本地 `sRoyalBits` 与 Amicitia 表一致；还缺 `0x00000000→0`、`0x40000000→11776`、`0x50000000→12288`，以及各段结束（3071/6143/11263/11775/12287/12799） |
| “0x10000000 + 720 → Section 1 #720 → 全局 3072+720=3792” | ✅ 证实 | 本地反编译注释直接写 `(268435456) + (720) = 3792`；`FlowScriptDecompiler.cs:16,399,409` 给出同一算式 |
| “Amicitia Wiki 的 Persona 5/Flags 文档” | ✅ 页面存在，但内容有限 | 页面只有 Section 表（P5/P5R 区间），**没有 bit 名**；12,800 是从 P5R 表推得；它没有 3792 的名字 |
| “更细碎的已破译 Flag 散落在 Amicitia Discord” | ❓ 未证实 | Discord 不能公开检索，也没找到导出清单；本次没有依赖 Discord 得出结论 |
| “用 Amicitia 的 P5R Mod Menu 里的 PrintEnabledBits 或 Flag 监控” | ⚠️ 部分成立，需修正 | 旧仓库确实有 `PrintEnabledBits()`，但循环到 **8960**（P5 范围），不能覆盖 P5R 后半；仓库已 archived。更新版 ShrineFox 菜单支持 12800，函数名为 `PrintOnFlags`/`PrintOffFlags` |
| “GitHub 上 Mod 仓库的 BIT_ON/BIT_CHK 注释有 Flag 用途” | ✅ 部分成立 | 旧 ModMenu 可见少量注释（4099 tired、0x40000000+272 Black Mask、+155 Sumire?）；ShrineFox Flags 分类有更多成组命名（地图/家具/队伍等）；但没有 720/3792。真正给出 3792 的是 P5FlagComparer + Cheat Table |
| “本地全量反编译 + 搜 BIT_ON 写入点 + 结合 .msg 反推” | ✅ 方法成立 | 本文 720 的验证链就是：`E698` 读点 `MAKOTO_RANKUP_INVITE_CHAT()` + `SCRIPTCHAT_401` 写点 + 映射/CT 交叉验证；动态 bit 仍只能靠运行时 |
| “不存在完整、官方或全量覆盖的 bit → 事件总表” | ✅ 基本成立（但 Gemini 漏了现成部分映射） | 官方没有全表；社区有 **P5FlagComparer**（7,806/12,800 id、4,941 有名），以及 Cheat Table/Mod Menu 的少量命名；都不是全量/官方 |
| 引用 [1] P4G Mod Menu、[2] Amicitia P5R Mod Menu | ⚠️ 引用不精准 | [1] 是 Persona 4 Golden 的 mod menu，与 P5R flag 无直接关系；[2] 仓库已 archived，README 明确指向 ShrineFox 新版 |
| （Gemini 未提）上游 `Enums.json` 的 `Section1=3702` | ⚠️ 坑 | 与 `sRoyalBits`/Amicitia/注释矛盾，疑为笔误；按 3072 计算才能得到 3792 |

### 7.3 其他核对

- **p5rpc.lib**：<https://github.com/AnimatedSwine37/p5rpc.lib>；`FlowFunctions.cs`/`FlowCaller.cs` 只提供函数枚举与签名
  （`CHK_DAYS_STARTEND(int,int,int,int)`、`GET_YASUMI_SET_DAYS(float,float)`、`GET_TIME()`、`TBL_365_VALUE(int)` 等），没有位表或日期语义。
- **本地数据交叉验证**：消息原文（`[stLvLabel]`、门槛提示）、`.msg.h` 消息名映射、`.flow` 的 `BIT_ON/OFF/CHK` 与 `MSG` 调用上下文，
  仍是函数语义（日期、能力、协助人、物品等）置信度的主要来源。
- **搜索记录**：web_search 检索 `Persona 5 Royal flag list`、`P5R randomizer`、`skip intro`、`Amicitia Discord flags`、`"3792" flag` 等，
  没有找到比 P5FlagComparer 更完整的公开表；GitHub API 搜索在后半段触发了匿名限流（60/h），已记录。

### 7.4 运行时 flag 排查（ShrineFox 更新版；本环境未执行）

- **`PrintEnabledBits()` 是什么**：旧 `Amicitia/Persona-5-Royal-Mod-Menu` 的 flow 函数（`ModMenu.flow:1978`），
  遍历 `i < 8960` 并 `PUT(i)` 打印当前置位的 flag；它是 P5 的 8,960 范围，**不覆盖 P5R 的 12,800**，且仓库已归档。
- **更新版（ShrineFox/Persona-5-Mod-Menu）**：`ModMenu.flow` 的 `SetFlagAmt()` 在 P5 下 `gBitFlagAmount = 8960`、P5R 下 `= 12800`；
  对应功能改名为 `PrintOnFlags()` / `PrintOffFlags()`（`Scripts/ModMenu/Flags/Flags.flow:118`、`:131`），
  循环 `i < gBitFlagAmount` 并用 `PUT(i)` 输出；`PrintCount()` 另导出 0–255 的 count 值；`ToggleBitflags_ByID` 可按 ID 开关/查看单个 flag。
- **可选运行时步骤**（需要正版 P5R + 可用的 Mod Menu 环境，本工作区没有游戏运行时）：
  1. 用 ShrineFox 更新版构建并安装 Mod Menu（其 README 给出 Aemulus/Mod Compendium 方式）；
  2. 进入游戏后打开 Flags 菜单 → `Print Enabled Flags` / `Print Disabled Flags`（或 `Toggle By ID`）；
  3. 在事件前/后各导出一次，对比差异；结合本文的 Section/全局编号与 `tools/flag_names.json` 命名；
  4. 不要用旧 Amicitia 菜单的 `PrintEnabledBits` 检查 12800 范围的后半段。
- **本环境实际做了什么**：只做了源码核对（`Flag.cs`/`ModMenu.flow`/`Flags.flow`）与静态数据交叉验证；
  **没有运行 P5R，也没有实际执行 `PrintEnabledBits`/`PrintOnFlags`**。如果之后能提供一次实机 dump，可作为新的对比数据补进本文。

---
## 8. 阅读器中的呈现与复现

- 展开任意分支的「显示条件」后，原始表达式前面保留 `⎇`，后面按需追加 `⟶ 可读摘要`；
  `tl.dyn` 列表同样。摘要来自 `reader/data/condition-terms.json`（6,821 个唯一片段）。
- flag 摘要示例：`BIT_CHK((0x10000000 + 720)) == 1` →
  `事件/协助人/恋爱标志 · Section 1 #720（全局 #3792）为真（社区标注：与真（新岛真）成为恋人）`；
  没有社区名的 bit 只给 Section 与全局编号。社区名来自转存的 `tools/flag_names.json`（所有非 Potentially Unused 的已映射位都会显示）；
  约 30 个关键位的中文精选名在 `condition_infer.FLAG_NAMES` 中覆盖英文社区名。例：`0x50000000+75` →
  `剧情/教程/迷宫进度标志 · Section 5 #75（全局 #12363）为真（社区标注：7/13 Fusion Alarm Occurence Tutorial 7）`。
- 能力条件视图使用 `reader/data/conditions.json`：46 条等级提示 + 439 条流程判定；
  其中 341 条是“只做置位/清除/提前返回”的场景级判定，默认收起，勾选后显示但**不伪造台词摘录**。
- 复现：

```powershell
python tools\analyze_conditions.py --write-report
python tools\build_conditions.py
python tools\test_conditions.py
node tools\verify_reader_ui.js
```

`analyze_conditions.py` 全量扫描 `.flow` 与时间线，耗时较长（分钟级）；日常只需 `build_conditions.py`
与测试。`condition_infer.py` 直接运行可打印覆盖率与规则命中数。
- 原始条件仍完整保存在 `reader/data/timeline/*.json`；`condition-terms.json` 只是附加映射，
  删掉它阅读器会回到“只显示原始表达式”。
