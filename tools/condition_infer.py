#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Readable hints for P5R flow-script conditions.

The reader keeps the raw condition expressions (they are the source of truth),
but raw expressions such as

    BIT_CHK((0x10000000 + 720)) == 1
    GET_PC_PARAM_LV(1, 3) >= 2
    CHK_DAYS_STARTEND(4, 1, 11, 1) == 1

are hard to read. This module maps the predicates whose meaning can be
supported by code / message evidence to short Chinese hints. The hints are
always shown next to the raw expression, never instead of it.

Evidence levels (recorded per rule):
  high   - semantics proved by message text or by a direct argument match
  medium - semantics strongly supported by argument shapes, call sites and
           coexisting functions
  low    - meaning of the function is clear but enum/id details or category
           naming are inferred (e.g. GET_TIME slot names, flag-bank names)

What is deliberately NOT guessed:
  * bit offsets not covered by the community mapping: only the Section and
    global index are shown; individual bit names are never invented
  * flow-local var / sVar comparisons and return values
  * battle / AI / camera / model functions, and flow-control helpers
  * TBL_365_VALUE column meanings (see docs/CONDITIONS.md, unresolved)
  * enums such as weather / mission state, unless a readable operator is enough

Public API:
  summarize_condition(raw) -> {summary, hints: [{raw, text, category, confidence}]}
  summarize_terms(conds)   -> {raw: {summary, category, confidence}} (only non-empty)
  FLAG_BANKS, STAT_NAMES, CONFIDANT_IDS, FUNCTIONS, UNRESOLVED_GROUPS
  explain()                -> dictionary rows used by docs/tests

Run directly to print coverage statistics over reader/data/timeline:
    python tools/condition_infer.py
"""

import os
import re
import sys
import json
import collections

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tag_infer  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

STAT_NAMES = tag_infer.STAT_NAMES
STAT_ORDER = ['知识', '魅力', '灵巧', '勇气', '体贴']

OP_TEXT = {'>=': '≥', '<=': '≤', '==': '=', '!=': '≠', '>': '>', '<': '<'}

# Section starts from FlowScriptDecompiler.cs line 16 (sRoyalBits), confirmed by
# the Amicitia Wiki Persona 5/Flags table and the decompiler's own bit-id
# comments. The last entry is the exclusive end (12800 total flags in P5R).
SROYAL_SECTION_STARTS = [0, 3072, 6144, 11264, 11776, 12288, 12800]

# Curated Chinese names for key flags. The full community mapping (7,806 ids;
# names from Amicitia Wiki + ShrineFox's P5R playthrough comparison, stored in
# tools/flag_names.json with source/licence metadata) is loaded below; these
# curated names override the English community names for the most useful bits.
# Evidence level is community (medium) unless cross-checked in flow (3792 is).
FLAG_NAMES = {
    3792: '与真（新岛真）成为恋人',
    3793: '与春（奥村春）成为恋人',
    3794: '与杏（高卷杏）成为恋人',
    3795: '与双叶（佐仓双叶）成为恋人',
    3796: '与千早（御船千早）成为恋人',
    3797: '与武见（武见妙）成为恋人',
    3798: '与川上（川上贞代）成为恋人',
    3799: '与大宅（大宅一子）成为恋人',
    3800: '与一二三（东乡一二三）成为恋人',
    3801: '与真成为恋人（选项触发）',
    3802: '与春成为恋人（选项触发）',
    164: '第三学期标志（驱动 _S3 调度）',
    6147: '进入“疲劳”状态',
    6339: '解锁吉祥寺',
    10149: '解锁井之头公园（外出地点）',
    10161: '解锁水道桥（外出地点）',
    11276: '摩尔加纳作为导航员',
    11277: '双叶作为导航员',
    11790: '二周目（New Game+）标志',
    11792: '天气覆盖：晴',
    11793: '天气覆盖：雨',
    11794: '天气覆盖：阴',
    11795: '天气覆盖：雪',
    11824: '龙司可作为队伍成员',
    11825: '摩尔加纳可作为队伍成员',
    11828: '真可作为队伍成员',
    11829: '春可作为队伍成员',
    11876: '游戏难度设为 MERCILESS',
    11931: '天鹅绒房间变为最终形态（真正的伊格尔与拉雯妲）',
    12048: '启用黑面具状态的明智',
}

# Full community mapping: tools/flag_names.json (vendored from
# ShrineFox/P5FlagComparer v1.4; see README acknowledgements and SOURCES.md).
# Potentially Unused entries are kept in the file for completeness but are not
# displayed as names.
FLAG_NAMES_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'flag_names.json')


def _load_community_flag_names():
    try:
        data = json.load(open(FLAG_NAMES_FILE, encoding='utf-8'))
        flags = {int(k): str(v) for k, v in (data.get('flags') or {}).items()}
        meta = {k: v for k, v in data.items() if k != 'flags'}
        return flags, meta
    except Exception:
        return {}, {}


COMMUNITY_FLAG_NAMES, COMMUNITY_FLAG_META = _load_community_flag_names()


def _flag_display_name(gid):
    curated = FLAG_NAMES.get(gid)
    if curated:
        return curated
    name = COMMUNITY_FLAG_NAMES.get(gid)
    if not name or re.search(r'Potentially Unused', name):
        return None
    name = re.sub(r'^\[Wiki\]\s*', '', name).strip()
    return name or None

# ---------------------------------------------------------------------------
# dictionary: parts that are used both in hints and in docs/CONDITIONS.md
# ---------------------------------------------------------------------------

# Flag banks. The decompiler stores an integer "bit id" as (base + offset);
# the base is the bank, the offset is the bit index inside it. The bank names
# below are inferred from where the bits are read/written and which functions
# occur around them; they are not from an official table, so they are marked
# medium/low. Individual bit offsets are intentionally NOT given meanings.
FLAG_BANKS = {
    0x00000000: {
        'section': 0, 'start': 0, 'end': 3071,
        'name': '剧情/日常事件标志',
        'scope': 'CAMP/CHAT、FIELD/INIT/HIT、EVENT_DATA；社区命名多为日期事件、藏身处、教程、Mementos/Palace 进度',
        'confidence': 'medium',
        'evidence': 'sRoyalBits[0]=0；偏移 0–2449。社区映射中本段有 731 个命名（58 个 [Wiki] 名）。',
    },
    0x10000000: {
        'section': 1, 'start': 3072, 'end': 6143,
        'name': '事件/协助人/恋爱标志',
        'scope': 'EVENT_DATA/SCRIPT、FIELD/NPC、FIELD/INIT、CAMP/CHAT；包含协助人事件与 3792–3802 的恋爱/关系标志',
        'confidence': 'medium',
        'evidence': 'sRoyalBits[1]=3072；0x10000000+720 = 3792 = P5FlagComparer「[Wiki] Protag in romantic relationship with Makoto」；偏移 1–2337；782 个社区命名（143 [Wiki]）。',
    },
    0x20000000: {
        'section': 2, 'start': 6144, 'end': 11263,
        'name': '场景/日常/队伍标志',
        'scope': 'FIELD/INIT、FIELD/HIT、CAMP/CHAT、SCRIPT/FIELD；社区命名含地图/外出地点、队伍跟随、家具、疲劳状态等',
        'confidence': 'medium',
        'evidence': 'sRoyalBits[2]=6144；0x20000000+195 = 6339 =「[Wiki] Unlock Kichijoji」；偏移 3–5119；3032 个社区命名（76 [Wiki]）。',
    },
    0x30000000: {
        'section': 3, 'start': 11264, 'end': 11775,
        'name': '队伍/演出/战斗事件标志',
        'scope': 'CAMP/CHAT、BATTLE/EVENT、FIELD/BOX、BATTLE/TALK；社区命名含导航员、Showtime、战斗事件',
        'confidence': 'low',
        'evidence': 'sRoyalBits[3]=11264；0x30000000+13 = 11277 =「[Wiki] Futaba as navigator」；偏移 0–473；123 个社区命名（16 [Wiki]）。',
    },
    0x40000000: {
        'section': 4, 'start': 11776, 'end': 12287,
        'name': '系统/队伍/特殊事件标志',
        'scope': 'FIELD/HIT、FIELD/INIT、FIELD/BOX、BATTLE/EVENT；社区命名含队伍可用性、暂停菜单、天气覆盖、NG+、Black Mask 等',
        'confidence': 'low',
        'evidence': 'sRoyalBits[4]=11776；0x40000000+272 = 12048 =「[Wiki] Enables Black Mask party member」；+155 = 11931 =「[Wiki] Changes Velvet Room to the final version」；94 个社区命名（47 [Wiki]）。',
    },
    0x50000000: {
        'section': 5, 'start': 12288, 'end': 12799,
        'name': '剧情/教程/迷宫进度标志',
        'scope': 'FIELD/INIT、FIELD/HIT、SCRIPT/FIELD、BATTLE/TALK；社区命名多为通关日期事件、教程、Mementos/Palace 进度（全部为通关记录名，无 [Wiki] 名）',
        'confidence': 'low',
        'evidence': 'sRoyalBits[5]=12288；偏移 10–341；179 个社区命名（0 [Wiki]）。',
    },
}

CONFIDANT_IDS = {
    1: '摩尔加纳',
    3: '新岛真',
    4: '奥村春',
    5: '喜多川佑介',
    6: '佐仓惣治郎',
    7: '高卷杏',
    8: '坂本龙司',
    10: '佐仓双叶',
    11: '御船千早',
    13: '岩井宗久',
    14: '武见妙',
    15: '川上贞代',   # E485_340/E749_101 OR 链：0x10000000+726 (3798 Kawakami) ↔ CMM_GET_LV(15)==10
    16: '大宅一子',   # 同上：0x10000000+727 (3799 Ohya) ↔ CMM_GET_LV(0x10)==10
    17: '织田信也',
    18: '东乡一二三',
    33: '芳泽（霞/堇）',
}

# Functions that appear in timeline conditions and are understood well enough
# to describe, even when we do not turn every occurrence into a hint.
# name -> (category, confidence, description)
FUNCTIONS = {
    'BIT_CHK': ('进度标志', 'medium', '读取某个全局位标志；参数为 (位段基准 + 位偏移)，Section 0–5 对应全局 #0–12799；提示会给出 Section、全局编号与已知的社区标注，见位段表。'),
    'GET_PC_PARAM_LV': ('能力', 'high', '五维能力等级。第一参固定为 1（玩家），第二参 0–4 对应知识/魅力/灵巧/勇气/体贴；已用 CORP002/003/012/005 的门槛文本交叉验证。'),
    'GET_PC_PARAM': ('能力', 'medium', '五维能力的原始数值/参数（与等级区分）。'),
    'CHK_PC_PARAM_RANKUP': ('能力', 'medium', '检查某五维能力是否可以升级（参数 0–4 与能力同序）。'),
    'CHK_DAYS': ('日期/时间', 'high', '检查当前日期是否为指定月/日：CHK_DAYS(月, 日) == 1。例：CHK_DAYS(4, 1) 是 4 月 1 日。'),
    'CHK_DAYS_STARTEND': ('日期/时间', 'high', '检查当前日期是否落在区间内：CHK_DAYS_STARTEND(起始月, 起始日, 结束月, 结束日) == 1。例：4,1,11,1 = 4 月 1 日至 11 月 1 日；参数范围与游戏日历吻合。'),
    'GET_TIME': ('日期/时间', 'low', '当前时段编号；观察到 0–6 七种取值，精确对应“早晨/放学后/夜晚”等尚未从原文得到证明，因此提示只显示数值。'),
    'GET_MONTH': ('日期/时间', 'high', '当前月份。'),
    'GET_DAY': ('日期/时间', 'high', '当前日期（几号）。'),
    'GET_DAYOFWEEK': ('日期/时间', 'high', '当前星期几（数值）。'),
    'GET_TOTAL_DAY': ('日期/时间', 'high', '游戏内累计天数。'),
    'GET_WEATHER': ('日期/时间', 'medium', '当前天气枚举值。'),
    'GET_WEATHER_DETAIL': ('日期/时间', 'medium', '当前天气的细分枚举值。'),
    'GET_DAY_WEATHER': ('日期/时间', 'medium', '指定日期的天气（按天查询）。'),
    'GET_DAY_WEATHER_DETAIL': ('日期/时间', 'medium', '指定日期的天气细分值。'),
    'TBL_365_VALUE': ('日期/时间', 'low', '365 日日程表的第 N 列/项（常见参数 3/5/6/7/9，比较值多为 0/1）；具体列义未确认，属于未解项。'),
    'GET_YASUMI_SET_DAYS': ('日期/时间', 'medium', 'YASUMI（休み）日期表：传入月、日后判断是否为休息日/假期；参数为 (月, 日)，==1 为休息日。'),
    'GET_INVITE_WORK': ('进度/协助人', 'medium', '协助人邀请槽位（invite work）对应的协助人编号；常与 CMM_GET_LV/CMM_EXIST 连用。'),
    'CMM_GET_LV': ('进度/协助人', 'high', '协助人（Coop/Community）等级；参数是角色编号，不是 C0NN 文件号。已确认的部分映射见 CONFIDANT_IDS。'),
    'CMM_EXIST': ('进度/协助人', 'high', '协助人是否已解锁/存在。'),
    'CMM_CHK_LVUP': ('进度/协助人', 'medium', '协助人是否可以升级（与 CMM_GET_LV 连用）。'),
    'CMM_OPEN': ('进度/协助人', 'high', '解锁协助人。'),
    'CMM_SET_LV': ('进度/协助人', 'high', '设置协助人等级。'),
    'CMM_GET_INVITE_COUNT': ('进度/协助人', 'medium', '某个协助人槽位的邀请次数。'),
    'CMM_BOOK_READ_END': ('进度/物品', 'medium', '某本书是否已读完（常用于书单/能力门槛检查）。'),
    'CMM_CHK_REVERSE': ('进度/协助人', 'medium', '协助人关系是否处于“逆转/特殊”状态（与 CMM_CHK_BROKEN 并列）。'),
    'CMM_CHK_BROKEN': ('进度/协助人', 'medium', '协助人关系是否处于“破裂/特殊”状态。'),
    'MISSION_GET_STATE': ('任务/进度', 'medium', '任务/委托状态值；常见比较为 0 与 3，具体枚举未确认，提示只显示数值。'),
    'MISSION_SET_STATE': ('任务/进度', 'medium', '设置任务/委托状态。'),
    'GET_ITEM_NUM': ('物品/进度', 'high', '持有道具数量；道具 id 常见 0x2000 段（如 0x2000+99..106 一组书/道具）。'),
    'GET_ITEM_TYPE': ('物品/进度', 'medium', '道具类型。'),
    'GET_COUNT': ('计数/进度', 'medium', '全局计数器/进度计数；不同 id 含义不同（如 162 为筹码数，218 与回合/期限相关），提示只显示编号与数值。'),
    'SET_MSG_VAR': ('计数/进度', 'high', '把运行时值写入消息变量（不是条件本身，但它是 [var N] 用途推断的主要证据）。'),
    'ADD_PC_MONEY': ('物品/进度', 'high', '玩家当前金钱；常与金额显示文本一起出现。'),
    'CHAT_CHECK_READ': ('聊天/进度', 'medium', '聊天消息是否已读；-1 常表示“任意/全部”这类整体检查。'),
    'CHAT_CHECK_SWITCH': ('聊天/进度', 'medium', '聊天开关/是否允许显示；-1 为整体检查。'),
    'CHAT_CHECK_ARRIVAL': ('聊天/进度', 'medium', '聊天消息是否已到达/触发。'),
    'CHAT_GET_ARRIVAL_MONTH': ('聊天/进度', 'medium', '聊天消息到达月份（配合到达日）。'),
    'CHAT_GET_ARRIVAL_DAY': ('聊天/进度', 'medium', '聊天消息到达日。'),
    'CHAT_CHECK_HOLD': ('聊天/进度', 'medium', '聊天是否处于挂起/暂缓状态。'),
    'CHAT_GET_UNREAD_NUM': ('聊天/进度', 'medium', '未读聊天数量。'),
    'GET_AND': ('流程/本地状态', 'medium', '按位与（流程内工具函数）。'),
    'GET_L_SHIFT': ('流程/本地状态', 'medium', '按位左移（流程内工具函数）。'),
    'EVT_GET_LOCAL_COUNT': ('流程/本地状态', 'medium', '事件局部计数器。'),
    'EVT_GET_LOCAL_DATA': ('流程/本地状态', 'medium', '事件局部数据。'),
    'FLD_LOCAL_FLAG_CHK': ('场景/本地状态', 'medium', '场景局部标志（参数常见 49152+N，即 0xC000+N，与全局位标志是两套体系）。'),
    'FLD_GET_LOCAL_COUNT': ('场景/本地状态', 'medium', '场景局部计数器。'),
    'FLD_GET_MAJOR': ('场景/本地状态', 'medium', '当前场景/迷宫的 major 编号。'),
    'FLD_GET_MINOR': ('场景/本地状态', 'medium', '当前场景/迷宫的 minor 编号。'),
    'FLD_GET_DNG_NO': ('场景/本地状态', 'medium', '当前迷宫编号。'),
    'FLD_GET_MAJOR_ID': ('场景/本地状态', 'medium', '对象的 major 模型/场景 id。'),
    'FLD_GET_MINOR_ID': ('场景/本地状态', 'medium', '对象的 minor 模型/场景 id。'),
    'FLD_CHECK_MORGANA_BAG': ('场景/本地状态', 'medium', '摩尔加纳是否以“包/猫”形态同行（每日/宫殿场景中判断）。'),
    'FLD_UMBREALLA_CHECK_USE': ('场景/本地状态', 'medium', '是否正在打伞（函数名拼写如此）。'),
    'FLD_CHECK_MOUSE': ('场景/本地状态', 'medium', '场景中的鼠标/指针状态。'),
    'FLD_GET_POS_INDEX': ('场景/本地状态', 'medium', '玩家在当前场景中的位置索引。'),
    'FLD_GET_SCRIPT_TIMING': ('场景/本地状态', 'medium', '场景脚本的执行时机/阶段。'),
    'FLD_CHECK_SAVE_DATA_LOAD': ('场景/本地状态', 'medium', '是否由读档进入当前场景。'),
    'FLD_CORP_NPC_EXIST': ('场景/本地状态', 'medium', '协助人 NPC 是否存在于场景。'),
    'FLD_CORP_NPC_EXIST2': ('场景/本地状态', 'medium', '协助人 NPC 是否存在于场景（带日期/槽位参数）。'),
    'FLD_NPC_EXIST_GROUP_VALUE': ('场景/本地状态', 'medium', '场景中某组 NPC 的存在值。'),
    'NPC_EXIST_VALUE': ('场景/本地状态', 'medium', '场景 NPC 的存在值。'),
    'NPC_BIT_CHK': ('场景/本地状态', 'medium', '场景 NPC 的位状态。'),
    'CHK_EX_SEASON': ('日期/时间', 'low', '季节相关判定（ex-season；具体枚举未确认）。'),
    'CHK_CMB_SPECIAL_TIME': ('日期/时间', 'medium', '是否是合成/天鹅绒房间的特殊时段。'),
    'BTL_GET_ASSIST_PC_ID': ('战斗/其他', 'medium', '战斗中协助玩家 id。'),
    'AI_CHK_UNIBAD': ('战斗/其他', 'medium', '战斗 AI 的异常状态判定（非剧情条件）。'),
    'MDL_GET_ANIM': ('战斗/其他', 'medium', '模型当前动画状态（演出条件，不是剧情状态）。'),
}

UNRESOLVED_GROUPS = [
    ('本地变量对比', 'var / sVar 开头的变量是 flow 局部状态：选项分支里的 var 已由结构化时间线还原成选项文字；其余（循环计数、函数返回值、调用参数）无法在全局层面赋予唯一含义。'),
    ('具体 flag 位', 'BIT_CHK((基准 + 偏移)) 的“基准”可归入 6 个位段，但单个偏移的具体事件含义只能回到所在 flow 的上下文；本工作没有逐位建立全量“bit → 事件”表。'),
    ('TBL_365_VALUE', '365 日日程表查询；常见参数 3/5/6/7/9，比较值多为 0/1。具体列含义没有文字证据，保持原样。'),
    ('GET_TIME 时段名', '能确认是时段编号（0–6），但没有足够证据把它逐值对应到“早晨/放学后/夜晚”等名称；提示只写数值。'),
    ('任务/天气/星期等枚举', 'MISSION_GET_STATE、GET_WEATHER、GET_DAYOFWEEK、CHK_EX_SEASON 等函数语义清楚，但枚举值对应的中文名未逐一验证，提示保留数值。'),
    ('战斗/场景控制函数', 'AI_*、BTL_*、FLD_CAMERA_*、FLD_GET_POS_INDEX、MDL_* 等主要是演出/战斗/场景控制，不改变剧情含义；不强行翻译。'),
    ('部分 ID 表', 'CMM 角色编号只确认了与 CORP 文件或 coop 参数交叉验证的 14 个；未列出的编号在提示中保持“协助人#N”。'),
]

# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def _fmt_op(op):
    return OP_TEXT.get(op, op)


def _safe_int(text):
    """Evaluate a small integer expression used as a date argument."""
    t = str(text).strip()
    if not t or len(t) > 40:
        return None
    if not re.fullmatch(r'[0-9a-fA-FxX+\-*() /]+', t):
        return None
    try:
        val = eval(t, {'__builtins__': {}}, {})  # noqa: S307 - restricted grammar above
        if isinstance(val, bool):
            return None
        if isinstance(val, float):
            if val != int(val):
                return None
            val = int(val)
        return int(val)
    except Exception:
        return None


def _stat_name(idx):
    try:
        return STAT_NAMES[int(idx)]
    except Exception:
        return None


def _confidant_label(cid):
    name = CONFIDANT_IDS.get(int(cid))
    return '协助人#%d（%s）' % (int(cid), name) if name else '协助人#%d' % int(cid)


def _bank_label(base):
    info = FLAG_BANKS.get(base)
    if info:
        return '%s(0x%08X)' % (info['name'], base)
    return '标志组(0x%08X)' % base


def _split_args(s):
    out, depth, cur = [], 0, ''
    for ch in s:
        if ch == '(':
            depth += 1
        elif ch == ')':
            depth -= 1
        if ch == ',' and depth == 0:
            out.append(cur.strip()); cur = ''
        else:
            cur += ch
    out.append(cur.strip())
    return out


def _add(dst, raw, text, category, confidence, rule):
    dst.append({'raw': raw, 'text': text, 'category': category,
                'confidence': confidence, 'rule': rule})


# ---------------------------------------------------------------------------
# predicates
# ---------------------------------------------------------------------------

RE_STAT = re.compile(r'GET_PC_PARAM_LV\(\s*1\s*,\s*([0-4])\s*\)\s*(>=|<=|==|!=|>|<)\s*(\d+)')
RE_BIT = re.compile(r'BIT_CHK\(\s*\(\s*(0x[0-9a-fA-F]+|\d+)\s*\+\s*(0x[0-9a-fA-F]+|\d+)\s*\)\s*\)\s*(?:(==|!=)\s*(\d+))?')
RE_DAYS = re.compile(r'CHK_DAYS\(\s*([^(),]+?)\s*,\s*([^(),]+?)\s*\)\s*(==|!=)\s*(\d+)')
RE_RANGE = re.compile(r'CHK_DAYS_STARTEND\(\s*((?:[^()]|\([^()]*\))*?)\s*\)\s*(==|!=)\s*(\d+)')
RE_TIME = re.compile(r'GET_TIME\(\)\s*(==|!=|>=|<=|>|<)\s*(\d+)')
RE_MONTH = re.compile(r'GET_MONTH\(\)\s*(==|!=|>=|<=|>|<)\s*(\d+)')
RE_DAY = re.compile(r'GET_DAY\(\)\s*(==|!=|>=|<=|>|<)\s*(\d+)')
RE_WEEKDAY = re.compile(r'GET_DAYOFWEEK\(\)\s*(==|!=|>=|<=|>|<)\s*(\d+)')
RE_TOTALDAY = re.compile(r'GET_TOTAL_DAY\(\)\s*(==|!=|>=|<=|>|<)\s*(\d+)')
RE_WEATHER = re.compile(r'(?<!_DETAIL)(?<!DAY_)GET_WEATHER\(\)\s*(==|!=|>=|<=|>|<)\s*(\d+)')
RE_CMM_LV = re.compile(r'CMM_GET_LV\(\s*(\d+)\s*\)\s*(==|!=|>=|<=|>|<)\s*(\d+)')
RE_CMM_EXIST = re.compile(r'CMM_EXIST\(\s*(\d+)\s*\)\s*(==|!=)\s*(\d+)')
RE_CMM_CHK_LVUP = re.compile(r'CMM_CHK_LVUP\(\s*(\d+)\s*\)\s*(==|!=)\s*(\d+)')
RE_CMM_BOOK = re.compile(r'CMM_BOOK_READ_END\([^)]*\)\s*(==|!=)\s*(\d+)')
RE_MISSION = re.compile(r'MISSION_GET_STATE\(\s*(\d+)\s*\)\s*(==|!=|>=|<=|>|<)\s*(\d+)')
RE_ITEM = re.compile(r'GET_ITEM_NUM\([^()]*(?:\([^()]*\)[^()]*)*\)\s*(==|!=|>=|<=|>|<)\s*(\d+)')
RE_COUNT = re.compile(r'GET_COUNT\(\s*(\d+)\s*\)\s*(==|!=|>=|<=|>|<)\s*(\d+)')
RE_CHAT_READ = re.compile(r'CHAT_CHECK_READ\(\s*(-?\d+)\s*\)\s*(==|!=)\s*(\d+)')
RE_CHAT_SWITCH = re.compile(r'CHAT_CHECK_SWITCH\(\s*(-?\d+)\s*\)\s*(==|!=)\s*(\d+)')
RE_CHAT_ARRIVAL = re.compile(r'CHAT_CHECK_ARRIVAL\(\s*(-?\d+)\s*\)\s*(==|!=)\s*(\d+)')
RE_CHAT_HOLD = re.compile(r'CHAT_CHECK_HOLD\(\s*(-?\d+)\s*\)\s*(==|!=)\s*(\d+)')
RE_YASUMI = re.compile(r'GET_YASUMI_SET_DAYS\(\s*((?:[^()]|\([^()]*\))*?)\s*\)\s*(==|!=)\s*(\d+)')
RE_INVITE = re.compile(r'GET_INVITE_WORK\(\s*(\d+)\s*\)\s*(==|!=)\s*(\d+)')


def _hint_stat(m, dst):
    stat = _stat_name(m.group(1)); op = _fmt_op(m.group(2)); lv = m.group(3)
    if stat:
        _add(dst, m.group(0), '%s %s %s' % (stat, op, lv), '能力', 'high', 'stat-level')


def _flag_section(base):
    return base >> 28


def _flag_abs(base, off):
    sec = _flag_section(base)
    if 0 <= sec < len(SROYAL_SECTION_STARTS) - 1:
        return SROYAL_SECTION_STARTS[sec] + off
    return None


def _hint_bit(m, dst):
    base = int(m.group(1), 0); off = int(m.group(2), 0)
    cmp_op = m.group(3); val = m.group(4)
    truth = True
    if cmp_op == '==' and val is not None: truth = (val != '0')
    elif cmp_op == '!=' and val is not None: truth = (val == '0')
    info = FLAG_BANKS.get(base)
    sec = _flag_section(base)
    gid = _flag_abs(base, off)
    if info and gid is not None:
        conf = info['confidence']
        text = '%s · Section %d #%d（全局 #%d）为%s' % (
            info['name'], sec, off, gid, '真' if truth else '假')
        nm = _flag_display_name(gid)
        if nm:
            text += '（社区标注：%s）' % nm
    else:
        conf = 'low'
        label = info['name'] if info else '未知位段标志(0x%08X)' % base
        text = '%s+%d 为%s' % (label, off, '真' if truth else '假')
    _add(dst, m.group(0), text, '进度标志', conf, 'bit-flag')


def _hint_days(m, dst):
    mo = _safe_int(m.group(1)); da = _safe_int(m.group(2)); val = m.group(4)
    if mo is None or da is None or not (1 <= mo <= 12 and 1 <= da <= 31):
        return
    if m.group(3) == '==':
        text = ('日期为 %d 月 %d 日' if val == '1' else '日期不是 %d 月 %d 日') % (mo, da)
    else:
        text = ('日期不是 %d 月 %d 日' if val == '1' else '日期为 %d 月 %d 日') % (mo, da)
    _add(dst, m.group(0), text, '日期/时间', 'high', 'date-exact')


def _hint_range(m, dst):
    raw_args = m.group(1)
    args = _split_args(raw_args)
    if len(args) != 4:
        return
    nums = [_safe_int(a) for a in args]
    if any(n is None for n in nums):
        return
    a, b, c, d = nums
    if not (1 <= a <= 12 and 1 <= c <= 12 and 1 <= b <= 31 and 1 <= d <= 31):
        return
    val = m.group(3)
    inside = (m.group(2) == '==') == (val == '1')
    text = '日期%s %d 月 %d 日–%d 月 %d 日' % ('在' if inside else '不在', a, b, c, d)
    _add(dst, m.group(0), text, '日期/时间', 'high', 'date-range')


def _hint_time(m, dst):
    _add(dst, m.group(0), '时段 %s %s' % (_fmt_op(m.group(1)), m.group(2)),
         '日期/时间', 'low', 'time-slot')


def _hint_simple(name, unit, category, conf, rule):
    def f(m, dst):
        _add(dst, m.group(0), '%s %s %s' % (unit, _fmt_op(m.group(1)), m.group(2)),
             category, conf, rule)
    return f


def _hint_cmm_lv(m, dst):
    _add(dst, m.group(0), '%s 等级 %s %s' % (_confidant_label(m.group(1)), _fmt_op(m.group(2)), m.group(3)),
         '进度/协助人', 'high', 'confidant-level')


def _hint_cmm_exist(m, dst):
    ex = (m.group(3) == '1') if m.group(2) == '==' else (m.group(3) != '1')
    _add(dst, m.group(0), '%s %s' % (_confidant_label(m.group(1)), '已解锁' if ex else '未解锁'),
         '进度/协助人', 'high', 'confidant-exist')


def _hint_cmm_lvup(m, dst):
    on = (m.group(3) == '1') if m.group(2) == '==' else (m.group(3) != '1')
    _add(dst, m.group(0), '%s %s' % (_confidant_label(m.group(1)), '可升级' if on else '不可升级'),
         '进度/协助人', 'medium', 'confidant-lvup')


def _hint_cmm_book(m, dst):
    on = (m.group(2) == '1') if m.group(1) == '==' else (m.group(2) != '1')
    _add(dst, m.group(0), '书籍%s' % ('已读完' if on else '未读完'), '进度/物品', 'medium', 'book-read')


def _hint_mission(m, dst):
    _add(dst, m.group(0), '任务#%s 状态 %s %s' % (m.group(1), _fmt_op(m.group(2)), m.group(3)),
         '任务/进度', 'medium', 'mission-state')


def _hint_item(m, dst):
    _add(dst, m.group(0), '持有道具数量 %s %s' % (_fmt_op(m.group(1)), m.group(2)),
         '物品/进度', 'high', 'item-count')


def _hint_count(m, dst):
    _add(dst, m.group(0), '计数器#%s %s %s' % (m.group(1), _fmt_op(m.group(2)), m.group(3)),
         '计数/进度', 'medium', 'counter')


def _hint_chat_read(m, dst):
    flag = (m.group(3) == '1') if m.group(2) == '==' else (m.group(3) != '1')
    who = '聊天（全部/任意）' if m.group(1) == '-1' else '聊天#%s' % m.group(1)
    _add(dst, m.group(0), '%s%s' % (who, '已读' if flag else '未读'),
         '聊天/进度', 'medium', 'chat-read')


def _hint_chat_switch(m, dst):
    on = (m.group(3) == '1') if m.group(2) == '==' else (m.group(3) != '1')
    who = '聊天（全部/任意）' if m.group(1) == '-1' else '聊天#%s' % m.group(1)
    _add(dst, m.group(0), '%s开关%s' % (who, '开启' if on else '关闭'),
         '聊天/进度', 'medium', 'chat-switch')


def _hint_chat_arrival(m, dst):
    arrived = (m.group(3) == '1') if m.group(2) == '==' else (m.group(3) != '1')
    _add(dst, m.group(0), '聊天#%s %s' % (m.group(1), '已到达' if arrived else '尚未到达'),
         '聊天/进度', 'medium', 'chat-arrival')


def _hint_chat_hold(m, dst):
    on = (m.group(3) == '1') if m.group(2) == '==' else (m.group(3) != '1')
    who = '聊天（全部/任意）' if m.group(1) == '-1' else '聊天#%s' % m.group(1)
    _add(dst, m.group(0), '%s%s' % (who, '暂停中' if on else '未暂停'),
         '聊天/进度', 'medium', 'chat-hold')


def _hint_yasumi(m, dst):
    on = (m.group(3) == '1') if m.group(2) == '==' else (m.group(3) != '1')
    _add(dst, m.group(0), '当天%s休息日/假期' % ('是' if on else '不是'),
         '日期/时间', 'medium', 'holiday')


def _hint_invite(m, dst):
    _add(dst, m.group(0), '邀请位#%s 协助人 = %s' % (m.group(1), m.group(3)),
         '进度/协助人', 'medium', 'invite-work')


RULES = [
    ('stat-level', '能力', 'high', 'GET_PC_PARAM_LV(1, N) 比较', RE_STAT, _hint_stat),
    ('bit-flag', '进度标志', 'medium', 'BIT_CHK((bank + offset))', RE_BIT, _hint_bit),
    ('date-exact', '日期/时间', 'high', 'CHK_DAYS(月, 日)', RE_DAYS, _hint_days),
    ('date-range', '日期/时间', 'high', 'CHK_DAYS_STARTEND(月, 日, 月, 日)', RE_RANGE, _hint_range),
    ('time-slot', '日期/时间', 'low', 'GET_TIME()', RE_TIME, _hint_time),
    ('month', '日期/时间', 'high', 'GET_MONTH()', RE_MONTH, _hint_simple('GET_MONTH', '月份', '日期/时间', 'high', 'month')),
    ('day', '日期/时间', 'high', 'GET_DAY()', RE_DAY, _hint_simple('GET_DAY', '日期（日）', '日期/时间', 'high', 'day')),
    ('weekday', '日期/时间', 'high', 'GET_DAYOFWEEK()', RE_WEEKDAY, _hint_simple('GET_DAYOFWEEK', '星期', '日期/时间', 'high', 'weekday')),
    ('total-day', '日期/时间', 'high', 'GET_TOTAL_DAY()', RE_TOTALDAY, _hint_simple('GET_TOTAL_DAY', '累计天数', '日期/时间', 'high', 'total-day')),
    ('weather', '日期/时间', 'medium', 'GET_WEATHER()', RE_WEATHER, _hint_simple('GET_WEATHER', '天气', '日期/时间', 'medium', 'weather')),
    ('confidant-level', '进度/协助人', 'high', 'CMM_GET_LV(N)', RE_CMM_LV, _hint_cmm_lv),
    ('confidant-exist', '进度/协助人', 'high', 'CMM_EXIST(N)', RE_CMM_EXIST, _hint_cmm_exist),
    ('confidant-lvup', '进度/协助人', 'medium', 'CMM_CHK_LVUP(N)', RE_CMM_CHK_LVUP, _hint_cmm_lvup),
    ('book-read', '进度/物品', 'medium', 'CMM_BOOK_READ_END', RE_CMM_BOOK, _hint_cmm_book),
    ('mission-state', '任务/进度', 'medium', 'MISSION_GET_STATE(id)', RE_MISSION, _hint_mission),
    ('item-count', '物品/进度', 'high', 'GET_ITEM_NUM(...)', RE_ITEM, _hint_item),
    ('counter', '计数/进度', 'medium', 'GET_COUNT(id)', RE_COUNT, _hint_count),
    ('chat-read', '聊天/进度', 'medium', 'CHAT_CHECK_READ(id)', RE_CHAT_READ, _hint_chat_read),
    ('chat-switch', '聊天/进度', 'medium', 'CHAT_CHECK_SWITCH(id)', RE_CHAT_SWITCH, _hint_chat_switch),
    ('chat-arrival', '聊天/进度', 'medium', 'CHAT_CHECK_ARRIVAL(id)', RE_CHAT_ARRIVAL, _hint_chat_arrival),
    ('chat-hold', '聊天/进度', 'medium', 'CHAT_CHECK_HOLD(id)', RE_CHAT_HOLD, _hint_chat_hold),
    ('holiday', '日期/时间', 'medium', 'GET_YASUMI_SET_DAYS(month, day)', RE_YASUMI, _hint_yasumi),
    ('invite-work', '进度/协助人', 'medium', 'GET_INVITE_WORK(slot)', RE_INVITE, _hint_invite),
]

# Order matters only for overlapping matches: more specific first. We collect
# matches from all rules, sort by start, and drop overlaps.
_RULE_RE = [(rid, cat, conf, desc, rx, fn) for (rid, cat, conf, desc, rx, fn) in RULES]


def summarize_condition(raw):
    """Return {summary, hints} for one condition alternative.

    The hints are extracted predicates; when a condition contains an operator
    such as AND/OR the hints are a readable aid, not a replacement for the raw
    expression. The summary field is empty when nothing is recognised.
    """
    raw = raw or ''
    found = []
    for rid, cat, conf, desc, rx, fn in _RULE_RE:
        for m in rx.finditer(raw):
            tmp = []
            fn(m, tmp)
            if tmp:
                h = tmp[0]
                found.append(h)
    # remove overlaps (keep the earlier, generally more specific one)
    found.sort(key=lambda h: (raw.find(h['raw']), -len(h['raw'])))
    out = []
    last_end = -1
    for h in found:
        start = raw.find(h['raw'], max(0, last_end))
        if start < 0:
            start = raw.find(h['raw'])
        if start < 0:
            continue
        end = start + len(h['raw'])
        if start < last_end:
            continue
        out.append(h)
        last_end = end
    seen = set(); hints = []
    for h in out:
        if h['text'] in seen:
            continue
        seen.add(h['text']); hints.append(h)
    return {'summary': '；'.join(h['text'] for h in hints), 'hints': hints}


def summarize_terms(condition_strings):
    """Map raw condition alternatives to compact hint objects."""
    result = {}
    for raw in condition_strings:
        res = summarize_condition(raw)
        if res['summary']:
            cats = []
            confs = []
            for h in res['hints']:
                if h['category'] not in cats: cats.append(h['category'])
                if h['confidence'] not in confs: confs.append(h['confidence'])
            result[raw] = {
                'summary': res['summary'],
                'category': cats[0] if len(cats) == 1 else '混合',
                'confidence': ('high' if 'high' in confs else
                               'medium' if 'medium' in confs else 'low'),
            }
    return result


def explain():
    """Dictionary rows for docs/CONDITIONS.md."""
    rows = []
    for name, (cat, conf, desc) in sorted(FUNCTIONS.items(), key=lambda kv: (kv[1][0], kv[0])):
        rows.append({'name': name, 'category': cat, 'confidence': conf, 'description': desc})
    sections = []
    for i in range(6):
        sections.append({'section': i, 'base': '0x%08X' % (i << 28),
                         'start': SROYAL_SECTION_STARTS[i],
                         'end': SROYAL_SECTION_STARTS[i + 1] - 1})
    return {'functions': rows, 'flag_sections': sections,
            'community_flag_source': COMMUNITY_FLAG_META,
            'community_flag_count': len(COMMUNITY_FLAG_NAMES),
            'flag_banks': [
        {'base': b, **info} for b, info in sorted(FLAG_BANKS.items())
    ], 'flag_names': [{'id': k, 'name': v} for k, v in sorted(FLAG_NAMES.items())],
        'confidant_ids': CONFIDANT_IDS, 'unresolved': [
        {'title': t, 'detail': d} for t, d in UNRESOLVED_GROUPS
    ]}


def _iter_timeline_alts():
    cats = ['main', 'script', 'confidant', 'daily', 'battle', 'facility', 'mypalace']
    for c in cats:
        p = os.path.join(ROOT, 'reader', 'data', 'timeline', c + '.json')
        if not os.path.exists(p):
            continue
        data = json.load(open(p, encoding='utf-8'))
        for sid, tl in data.items():
            for d in tl.get('dyn', []):
                for alt in (d or '').split(' / '):
                    yield alt
            stack = list(tl.get('seq') or [])
            while stack:
                node = stack.pop()
                if isinstance(node, list):
                    stack.extend(node)
                elif isinstance(node, dict) and node.get('branches'):
                    for alt in (node.get('cond') or '').split(' / '):
                        yield alt
                    for br in node['branches']:
                        stack.append(br)


def main():
    alts = list(_iter_timeline_alts())
    uniq = list(dict.fromkeys(alts))
    terms = summarize_terms(uniq)
    cat = collections.Counter()
    conf = collections.Counter()
    for raw, info in terms.items():
        cat[info['category']] += 1
        conf[info['confidence']] += 1
    print('condition alternatives (timeline): %d, unique: %d, with hints: %d (%.1f%%)' %
          (len(alts), len(uniq), len(terms), 100.0 * len(terms) / max(1, len(uniq))))
    print('categories:', dict(cat))
    print('confidence:', dict(conf))
    rules = collections.Counter()
    for raw in uniq:
        for h in summarize_condition(raw)['hints']:
            rules[h['rule']] += 1
    print('by rule:', dict(rules))


if __name__ == '__main__':
    main()
