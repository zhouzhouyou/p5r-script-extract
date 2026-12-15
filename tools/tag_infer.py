#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Infer what the engine tags in extracted P5R dialogue actually mean, and turn a
raw dialog string into clean reader / plain-text renderings.

Why this exists
---------------
The decompiled .msg text keeps a handful of engine function tags that the game
resolves at runtime. Shown verbatim they turn otherwise normal dialogue into
"[var 0]元" / "[stIcon 0][stLabel 0]" / "[coop 3 5 6]..." noise.

Some of them are fully knowable from the data itself:
  * [stLabel N] / [stLvLabel N L]  -> social stat names; the five ids are proved
    by the in-game explanation in E698_001 (MSG_049_0_0).
  * [sumi 10 0] / [sumi 10 1]      -> Kasumi/Sumire's full name / given name.
  * [fName] [lName] [group]        -> protagonist name / team name, editable in
    the reader's glossary.
  * [coop ...] [bitflag ...] [itemIcon ...] [selTex N] -> non-text UI markers.

[var N] holds a value set at runtime (SET_MSG_VAR in the flow script, or engine
state). Its meaning is usually recoverable from the sentence it sits in and,
for many scenes, from the SET_MSG_VAR assignment in the matching .flow file.
infer_dialog() records the rule and confidence for every occurrence, and only
falls back to a readable "变量N" placeholder when nothing supports a meaning.

Public API
----------
  render_dialog(text, name='', src='', speaker=None, kind=None) -> dict
      keys: reader (clean text with markers for the reader),
            plain  (clean text with 〔label〕 for .txt / search / preview),
            occurrences, hidden, stats
  infer_dialog(...)  same analysis without rendering
  infer_vars(...)    {offset: label info}
  TAG_GUIDE          human-readable explanation of every tag kind

Run directly to print corpus statistics:
    python tools/tag_infer.py
"""

import re
import sys
import collections

# ---------------------------------------------------------------------------
# known tags & fixed meanings
# ---------------------------------------------------------------------------

STAT_NAMES = {
    0: '知识',
    1: '魅力',
    2: '灵巧',
    3: '勇气',
    4: '体贴',
}

SUMI_NAMES = {
    '0': '芳泽（霞/堇）',   # full name; switches 霞 -> 堇 as the story progresses
    '1': '霞/堇',           # given name used in "与X的关系" lines
}

NAMED_VAR_LABELS = {
    'fName': '主人公 姓',
    'lName': '主人公 名',
    'group': '怪盗团 名',
}

# Tags that carry no text at all in the game UI.
DECOR_TAGS = {
    'coop': '协助人标记：角色 / 关系阶段 / 立绘组',
    'bitflag': '选项内的按位标记（条件图标 / 标志位）',
    'itemIcon': '道具 / 表情图标',
    'selTex': '选项窗口样式',
}

RUNTIME_TAG_NAMES = ('var', 'stIcon', 'stLabel', 'stLvLabel', 'sumi') + tuple(DECOR_TAGS)
ALL_TAG_NAMES = RUNTIME_TAG_NAMES + tuple(NAMED_VAR_LABELS)

# Matches one complete known tag. Arguments (if any) are separated by spaces;
# [fName] and friends have none.
KNOWN_TAG_RE = re.compile(
    r'\[(' + '|'.join(ALL_TAG_NAMES) + r')(?:[ \t]+([^\]\n]*))?\]')
VAR_RE = re.compile(r'\[var (\d+)\]')

# Reader markers: ⟦label|raw⟧ (label never contains '|', raw is e.g. 'var 0')
MARK_RE = re.compile(r'\u27e6([^|\u27e7]+)\|([^\u27e7]+)\u27e7')

# Tag guide shown in the reader panel and written to the docs.
TAG_GUIDE = [
    {
        'tag': 'var', 'raw': '[var N]', 'label': '运行时变量',
        'meaning': '游戏运行时填入的数值或文本（.flow 里由 SET_MSG_VAR 设置）。'
                   '按所在句子推断用途（金额、次数、名称、人格面具名…），'
                   '无法判断时显示「变量N」。',
    },
    {
        'tag': 'stLabel / stIcon', 'raw': '[stLabel N] [stIcon N]', 'label': '五维能力',
        'meaning': '0=知识 1=魅力 2=灵巧 3=勇气 4=体贴（游戏内说明对话直接证明）。'
                   'stLabel 显示能力名，stIcon 是图标，不显示。',
    },
    {
        'tag': 'stLvLabel', 'raw': '[stLvLabel N L]', 'label': '能力等级',
        'meaning': '第 1 个参数是能力编号，第 2 个是等级；显示为「知识等级3」或'
                   '同句已有能力名时的「等级3」。',
    },
    {
        'tag': 'sumi', 'raw': '[sumi 10 0] [sumi 10 1]', 'label': '芳泽的名字',
        'meaning': '[sumi 10 0] 是全名（芳泽霞→芳泽堇），[sumi 10 1] 是名（霞→堇）；'
                   '随剧情进度切换，故显示为「芳泽（霞/堇）」「霞/堇」。',
    },
    {
        'tag': 'coop', 'raw': '[coop A B C]', 'label': '协助人标记（已隐藏）',
        'meaning': '非台词：A 是角色编号（3=真 4=春 5=佑介 6=惣治郎 7=杏 8=龙司 '
                   '10=双叶 33=芳泽…），B 是关系阶段（5/10/15），C 是立绘/角色组。',
    },
    {
        'tag': 'bitflag', 'raw': '[bitflag 0 G B 1]', 'label': '选项位标记（已隐藏）',
        'meaning': '只出现在 [sel] 选项里：按位标志 (组, 位编号, 目标值)，与 flow 里 '
                   'BIT_ON/BIT_OFF 的位编号对应，不是台词。',
    },
    {
        'tag': 'itemIcon', 'raw': '[itemIcon ...]', 'label': '图标（已隐藏）',
        'meaning': '道具 / 聊天表情图标；通常后面紧跟 [var N] 道具名。',
    },
    {
        'tag': 'selTex', 'raw': '[selTex N]', 'label': '选项窗口样式（已隐藏）',
        'meaning': '只出现在选项第一行开头，控制选项窗口样式，无文字内容。',
    },
    {
        'tag': 'fName / lName / group', 'raw': '[fName] [lName] [group]', 'label': '名词表变量',
        'meaning': '主人公姓 / 名与怪盗团名；保留原样占位，可在阅读器「名词表」统一替换。',
    },
]


# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------

def _line_span(text, pos):
    start = text.rfind('\n', 0, pos) + 1
    end = text.find('\n', pos)
    if end < 0:
        end = len(text)
    return start, end


def _marked_line(text, m):
    """The line containing var tag m: this occurrence -> \\x01, other [var N] -> \\x00."""
    ls, le = _line_span(text, m.start())
    line = text[ls:le]
    rel = m.start() - ls
    raw = m.group(0)
    marked = line[:rel] + '\x01' + line[rel + len(raw):]
    marked = VAR_RE.sub('\x00', marked)
    return line, rel, marked


def _pre_post(marked):
    i = marked.index('\x01')
    return marked[:i], marked[i + 1:]


# ---------------------------------------------------------------------------
# dialog templates: regexes over the raw dialog text whose capture groups are
# complete [var N] tags. Each group maps to one purpose label. These cover
# wording where several variables play different roles in the same sentence.
# ---------------------------------------------------------------------------

TEMPLATE_RULES = [
    # persona affinity / arcana / stat-up summaries
    (r'在\[var (\d+)\]属性的人格面具(?:『)?\[var (\d+)\](?:』)?的影响下',
     ['属性', '人格面具名'], 'persona-affinity', 'high'),
    (r'(?:持有|因持有)\[var (\d+)\]的人格面具『\[var (\d+)\]』',
     ['属性', '人格面具名'], 'persona-affinity', 'high'),
    (r'学会了\[var (\d+)\]的\[var (\d+)\]',
     ['人格面具名', '技能名'], 'lavenza-quest', 'medium'),
    (r'人格面具\[var (\d+)\]的\s*\[var (\d+)\]提升\[var (\d+)\]',
     ['人格面具名', '能力名', '提升值'], 'persona-statup', 'high'),
    (r'人格面具\[var (\d+)\]的\s*\[var (\d+)\]与\[var (\d+)\]提升\[var (\d+)\]',
     ['人格面具名', '能力名', '能力名', '提升值'], 'persona-statup', 'high'),
    (r'\[var (\d+)\]的\s*力提升\[var (\d+)\]、耐提升\[var (\d+)\]、\s*运提升\[var (\d+)\]',
     ['人格面具名', '提升值', '提升值', '提升值'], 'persona-statup', 'high'),
    (r'\[var (\d+)\]的\s*魔提升\[var (\d+)\]、速提升\[var (\d+)\]、\s*运提升\[var (\d+)\]',
     ['人格面具名', '提升值', '提升值', '提升值'], 'persona-statup', 'high'),
    (r'\[var (\d+)\]的\s*最大ＨＰ提升\[var (\d+)\]、\s*最大ＳＰ也提升\[var (\d+)\]',
     ['人格面具名', '提升值', '提升值'], 'persona-statup', 'high'),
    (r'\[var (\d+)\]进化成\[var (\d+)\]了',
     ['人格面具名', '人格面具名'], 'persona-evolve', 'high'),
    (r'\[var (\d+)\]变化成\[var (\d+)\]了',
     ['人格面具名', '人格面具名'], 'persona-evolve', 'high'),
    (r'\[var (\d+)\]变成\[var (\d+)\]了',
     ['人格面具名', '人格面具名'], 'persona-evolve', 'high'),
    # velvet room combine messages
    (r'因为『\[var (\d+)\]』协助的力量，\s*\[var (\d+)\]将被赋予',
     ['社群名', '人格面具名'], 'combine-boost', 'high'),
    (r'『\[var (\d+)\]』协助关系的力量',
     ['社群名'], 'combine-boost', 'high'),
    (r'\[var (\d+)\]社群\s*赋予了\[var (\d+)\]力量',
     ['社群名', '人格面具名'], 'combine-community', 'high'),
    (r'诞生的\[var (\d+)\]\s*获得了\[var (\d+)\]ＥＸＰ',
     ['人格面具名', '经验值'], 'combine-exp', 'high'),
    # item / reward / score / date / misc multi-var sentences
    (r'得到了\[var (\d+)\]个\[var (\d+)\]',
     ['数量', '道具名'], 'got-items', 'high'),
    (r'\[var (\d+)\]扣掉\[var (\d+)\]分了哦',
     ['角色名', '得分'], 'darts-score', 'medium'),
    (r'\[var (\d+)\]月\[var (\d+)\]日',
     ['月份', '日期'], 'date', 'medium'),
    (r'被选中的是\[var (\d+)\]', ['数值'], 'num-dsp', 'low'),
    (r'\[var (\d+)\]的\s*最大ＨＰ提升\[var (\d+)\]',
     ['人格面具名', '提升值'], 'persona-statup', 'high'),
    (r'\[var (\d+)\]的\s*最大ＳＰ提升\[var (\d+)\]',
     ['人格面具名', '提升值'], 'persona-statup', 'high'),
    (r'(?:这杯名为|名为)\[var (\d+)\]的\s*(?:无酒精)?鸡尾酒',
     ['饮品名'], 'drink-name', 'high'),
    (r'(?:请归还|要归还|归还|还没看完|看完了?|要读)\s*\[var (\d+)\]',
     ['书名'], 'book-name', 'high'),
    (r'(?:首先是|再来是)\[var (\d+)\]和\[var (\d+)\]',
     ['商品名', '商品名'], 'item-table', 'high'),
    (r'这本\[var (\d+)\]的下个月号',
     ['刊名'], 'magazine-name', 'high'),
    (r'\[var (\d+)\]\s*有\s*(?:进化|变化)的征兆',
     ['人格面具名'], 'persona-evolve', 'high'),
    (r'\[var (\d+)\]好像要变成',
     ['人格面具名'], 'persona-evolve', 'high'),
]


# ---------------------------------------------------------------------------
# context flags
# ---------------------------------------------------------------------------

def _context(text, name, src, speaker, kind):
    lname = (name or '').lower()
    lsrc = (src or '').lower().replace('/', '\\')
    text_l = text or ''
    return {
        'name': lname,
        'src': lsrc,
        'speaker': speaker or '',
        'kind': kind or '',
        'text': text_l,
        'is_gift': ('gift' in lname or '礼物' in text_l or
                    '要送什么样的礼物' in text_l or '送出了' in text_l),
        'is_persona': bool(re.search(r'persona|combine', lname) or
                           re.search(r'combine', lsrc) or
                           '人格面具' in text_l or '『面具』' in text_l or
                           'msg_combine' in lname),
        'is_battle_talk': bool(re.search(r'battle\\talk', lsrc) or
                               lname.startswith('talkmsg') or
                               lname.startswith('talksel')),
        'is_food': bool(re.search(r'商品|面包|汉堡|便利店|小卖部|售货机|包子|吃|食物|限定|卖|出售|买', text_l)),
        'is_book': bool(re.search(r'书|读|归还|看完|下个月号|这本', text_l)),
        'is_movie': bool(re.search(r'电影|上映|作品', text_l)),
        'is_drink': bool(re.search(r'鸡尾酒|无酒精|这杯|喝|饮品|酒', text_l)),
        'is_costume': bool(re.search(r'costume|服装|校服|衣服', lname + ' ' + text_l)),
        'is_item_list': bool(re.search(r'^获得了.*\n(?:与\[var \d+\][。.]?\n?)+', text_l, re.M)),
        'is_gift_select': bool(re.search(r'^『\[var \d+\]』', text_l, re.M)),
        'is_freezer': 'freezer' in lname,
        'is_letter': 'letterinfo' in lname,
        'is_dream': bool(re.search(r'dream|梦见|做了一场.*梦', lname + ' ' + text_l)),
        'is_dice': bool(re.search(r'骰子|jigoku_gamble|掷出|摇出|e760_7\d\d', lname + ' ' + lsrc + ' ' + text_l)),
        'is_darts': bool(re.search(r'e767|e980', lsrc)),
        'is_item_table': 'item_table' in lname,
        'is_decoration': bool(re.search(r'fscr3010|sel_change_|_choice_sub|bed_choice|sofa_choice|wind_choice|floor_choice', lname + ' ' + lsrc)),
        'is_cd_select': 'mgk_cd' in lname,
        'is_seed_select': 'seedselect' in lname,
        'is_myp_info': 'myp_enter_info' in (lname + ' ' + lsrc),
        'is_bare_list': bool(len(re.findall(r'^[\s　『「]*\[var \d+\][』」\s　]*$', text_l, re.M)) >= 2),
        'is_lavenza': 'lavenza' in lname or 'lavquest' in lname,
        'is_shortcut_test': 'shortcut' in lname,
        'is_enemy_debug': 'debugmsg' in lname or 'msg_enemy_lv' in lname,
    }


# ---------------------------------------------------------------------------
# single-occurrence inference
# ---------------------------------------------------------------------------

def _infer_one(text, m, ctx):
    idx = int(m.group(1))
    line, rel, marked = _marked_line(text, m)
    pre, post = _pre_post(marked)
    post_s = post.lstrip()
    pre_r = pre.rstrip()
    bare_marked = re.sub(
        r'\[(?:coop|bitflag|itemIcon|selTex)(?:\s[^\]\n]*)?\]', '', marked).strip()

    def R(label, rule, conf):
        return {'label': label, 'rule': rule, 'confidence': conf}

    # ---- 1. money / explicit labels -------------------------------------
    if re.match(r'^(?:元|万元|万现金|万日元)', post_s):
        return R('金额', 'money-unit', 'high')
    if re.search(r'(?:特价|价格|价钱|费用|金额|余额|金钱|现金|零花钱|定金|预付款)[^\n。！？]{0,6}?\x01', marked):
        return R('金额', 'money-keyword', 'high')
    if re.search(r'敌方ＩＤ\s*\x01', marked):
        return R('敌方ID', 'debug-field', 'high')
    if re.search(r'敌方等级\s*\x01', marked):
        return R('敌方等级', 'debug-field', 'high')
    if re.search(r'主角等级\s*\x01', marked):
        return R('主角等级', 'debug-field', 'high')
    if ctx['is_enemy_debug']:
        if re.search(r'[＝=]\s*\x01', marked):
            return R('判定结果', 'debug-field', 'high')
        return R('调试值', 'debug-field', 'high')
    if re.search(r'(?:持有筹码数|筹码数|所持的筹码数)[：:]\s*\x01', marked):
        return R('筹码数', 'chips-label', 'high')
    if re.search(r'等级达到\s*\x01', marked):
        return R('等级', 'level-label', 'high')
    if re.search(r'造成超过\s*\x01', marked):
        return R('伤害值', 'damage-label', 'high')
    if re.search(r'筹码数为?\s*\x01', marked):
        return R('筹码数', 'chips-label', 'high')
    if re.search(r'(?:协助人级别|协助等级|协助人等级|协助级别)(?:是|为|变成|变为)?\s*\x01', marked):
        return R('等级', 'level-label', 'high')
    if re.search(r'提升\x01的『换手级别』', marked):
        return R('角色名', 'baton-rank', 'high')
    if re.search(r'(?:提升了?|增加了?|上升到了?|提高到?|分别提升|提升到|提升至|提升为)\s*\x01', marked):
        return R('提升值', 'stat-up', 'high')
    if re.search(r'\x01增加了?', marked):
        return R('提升值', 'stat-up', 'high')
    if re.search(r'(?:挑战)?分数(?:是|为)?\s*\x01', marked):
        return R('得分', 'score-label', 'high')
    if re.search(r'点数总和为?\s*\x01', marked):
        return R('点数', 'points-label', 'high')
    if ctx['is_darts'] and re.search(r'(?:还剩|剩下)\s*\x01', marked):
        return R('得分', 'score-label', 'medium')
    if re.search(r'选择结束：?\s*\x01', marked):
        return R('选项', 'debug-select', 'medium')
    if re.search(r'目前\x01的状态', marked):
        return R('计数', 'event-count', 'low')
    if re.search(r'等级(?:变为|变成|为|是)?[　\s]*『?\s*\x01', marked):
        return R('等级', 'level-label', 'high')

    # ---- 2. measure words / counters ------------------------------------
    if post_s.startswith('％') or post_s.startswith('%'):
        return R('百分比', 'percent', 'high')
    if post_s.startswith('个'):
        if '印章' in text:
            return R('印章数', 'counter-stamp', 'high')
        if '筹码' in text:
            return R('筹码数', 'counter-chips', 'high')
        if '顾客' in post_s[:4]:
            return R('人数', 'counter-people', 'medium')
        return R('数量', 'counter-ge', 'high')
    if post_s.startswith('枚'):
        if '筹码' in text:
            return R('筹码数', 'counter-chips', 'high')
        if '印章' in text:
            return R('印章数', 'counter-stamp', 'high')
        if '余额' in text:
            return R('金额', 'counter-yen', 'high')
        return R('数量', 'counter-mei', 'high')
    if post_s.startswith('朵'):
        return R('花朵数' if '花' in text else '数量', 'counter-duo', 'medium')
    if post_s.startswith('种'):
        return R('种类数', 'counter-zhong', 'high')
    if post_s.startswith('次'):
        if re.search(r'(?:剩|还有|只有|余)', pre[-10:]):
            return R('剩余次数', 'counter-times-left', 'high')
        return R('次数', 'counter-times', 'high')
    if post_s.startswith('天'):
        if re.search(r'(?:剩|只有|距离|离|余)', line):
            return R('剩余天数', 'counter-days-left', 'high')
        return R('天数', 'counter-days', 'high')
    if post_s.startswith('回合'):
        if re.search(r'(?:剩|还有|余)', line):
            return R('剩余回合数', 'counter-turns-left', 'high')
        return R('回合数', 'counter-turns', 'high')
    if post_s.startswith('分'):
        return R('得分', 'counter-score', 'high')
    if post_s.startswith('人') or post_s.startswith('位'):
        return R('人数', 'counter-people', 'high')
    if post_s.startswith('把'):
        return R('数量', 'counter-ba', 'medium')
    if post_s.startswith('题'):
        return R('题数', 'counter-ti', 'high')
    if post_s.startswith('点'):
        return R('点数', 'counter-points', 'high')
    if post_s.startswith('岁'):
        return R('年龄', 'counter-age', 'high')
    if post_s.startswith('级'):
        return R('等级', 'counter-level', 'medium')
    if post_s.startswith('战') and pre_r.endswith('第'):
        return R('场次', 'battle-count', 'high')
    if post_s.startswith('属性'):
        return R('属性', 'affinity', 'high')

    # ---- 3. date words ---------------------------------------------------
    if post_s.startswith('月') and re.search(r'[0-9０-９]?$', pre_r):
        return R('月份', 'date-month', 'medium')
    if post_s.startswith('日') and '月' in pre:
        return R('日期', 'date-day', 'medium')
    if re.search(r'明天(?:是|会|要)?\s*\x01', marked):
        return R('星期', 'weekday', 'medium')

    # ---- 3b. dice / drinks -----------------------------------------------
    if ctx['is_dice'] and not re.search(r'[次天分个元]', post_s[:1]):
        return R('骰子点数', 'dice-value', 'medium')
    if re.search(r'喝(?:掉)?\s*\x01', marked):
        return R('饮品名', 'drink-name', 'medium')

    # ---- 4. persona / arcana / battle talk -------------------------------
    if '下载特典' in ctx['text']:
        return R('特典名', 'dlc-bonus', 'medium')
    if re.search(r'\x01协助关系', marked):
        return R('社群名', 'combine-community', 'medium')
    if re.search(r'(?:人格面具|面具)『?\x01', marked):
        return R('人格面具名', 'persona-name', 'high')
    if re.search(r'『\x01』\s*属性', marked) or re.search(r'\x01属性', marked):
        return R('属性', 'affinity', 'high')
    if ctx['is_persona'] or ctx['is_battle_talk']:
        if re.search(r'(?:我是|我叫|我名叫|我的名字是|吾乃|吾名乃|吾名为|老夫乃|妾身是|奴家是|名字是|名为|就叫|叫我)[，,、….。]{0,3}[^\x01\n]{0,4}\x01', marked):
            return R('人格面具名', 'persona-name', 'medium')
        if re.search(r'\x01(?:的等级|有进化的征兆|有变化的征兆|目前|好像要变成|变成|进化成|变化成)', marked):
            return R('人格面具名', 'persona-name', 'medium')
        if re.search(r'(?:把|将|诞生的|召唤了人格面具『|人格面具『)\s*\x01', marked):
            return R('人格面具名', 'persona-name', 'medium')
        if re.search(r'『\x01』', marked):
            if '协助关系' in text or '协助的力量' in text or '还没有缔结' in text:
                return R('社群名', 'combine-confidant', 'medium')
            if '疑神疑鬼' in text or '关系破裂' in text:
                return R('社群名', 'combine-arcana', 'medium')
            if ctx['is_persona']:
                return R('人格面具名', 'persona-name', 'medium')
        if re.search(r'(?:你心中的|体内的|与|和|拥有|有|已经有|有了|认识)\s*\x01', marked):
            if '面具' in text or ctx['is_battle_talk'] or ctx['is_persona']:
                return R('人格面具名', 'persona-name', 'medium')
        if ctx['is_battle_talk'] and idx == 2:
            return R('人格面具名', 'battle-talk-persona', 'medium')

    # ---- 5. gift / item / quote-name contexts -----------------------------
    if ctx['is_gift']:
        if re.search(r'『\x01』', marked) or re.search(r'送出了\s*\x01', marked):
            return R('礼物名', 'gift-name', 'high')
        if re.fullmatch(r'[『「]?\x01[』」]?', bare_marked):
            return R('礼物名', 'gift-list', 'high')
        if re.search(r'手头正好有\x01', marked):
            return R('礼物名', 'gift-name', 'medium')
    if ctx['is_costume'] and re.search(r'(?:获得了|与)\s*\x01', marked):
        return R('服装名', 'costume-name', 'high')
    if ctx['is_item_list']:
        if re.search(r'^与\x01[。.]?$', bare_marked):
            return R('服装名' if ctx['is_costume'] else '道具名', 'item-list', 'high')
        if re.search(r'^获得了\x01', bare_marked):
            return R('服装名' if ctx['is_costume'] else '道具名', 'item-list', 'high')
    if re.search(r'^\[itemIcon [^\]]+\]\x01', marked.strip()):
        return R('道具名', 'item-list', 'high')
    if re.search(r'送出了\s*\x01', marked):
        return R('礼物名', 'gift-name', 'high')
    if re.search(r'(?:请归还|要归还|归还|还没看完|看完了?|要读|这本)\s*\x01', marked):
        return R('书名', 'book-name', 'high')
    if re.search(r'\x01的下个月号', marked):
        return R('刊名', 'magazine-name', 'high')
    if re.search(r'『\x01』这本书', marked):
        return R('书名', 'book-name', 'high')
    if re.search(r'『\x01』(?:现在正在上映|这部电影)', marked) or re.search(r'别再看『\x01』', marked):
        return R('电影名', 'movie-name', 'high')
    if re.search(r'(?:这杯名为|名为)\x01的(?:无酒精)?鸡尾酒', marked) or (
            ctx['is_drink'] and re.search(r'是叫\x01吗', marked)):
        return R('饮品名', 'drink-name', 'medium')
    if re.search(r'『\x01』', marked):
        if ctx['is_gift_select']:
            return R('礼物名', 'gift-list', 'high')
        if ctx['is_darts'] and re.search(r'(?:玩|挑战)『\x01』', marked):
            return R('规则名', 'darts-course', 'medium')
        if ctx['is_movie']:
            return R('电影名', 'movie-name', 'medium')
        if ctx['is_book']:
            return R('书名', 'book-name', 'medium')
        if ctx['is_food']:
            return R('商品名', 'goods-name', 'medium')
        if re.search(r'装饰|沙发|墙壁|窗帘|香氛|铺着|挂着|贴着|放置|地板|放着|摆饰|吊饰|地毯|床单|海报|沙发套', text):
            return R('装饰名', 'decor-name', 'medium')
        if '卡片' in text or '技能卡' in text:
            return R('卡片名', 'card-name', 'medium')
        return R('名称', 'quoted-name', 'low')
    if re.search(r'\x01的技能卡', marked):
        return R('技能卡名', 'card-name', 'high')
    if re.search(r'\x01的卡', marked):
        return R('卡片名', 'card-name', 'medium')
    if re.search(r'名叫\x01的', marked):
        return R('商品名', 'goods-name', 'medium')

    # ---- 6. relationships / confidant names ------------------------------
    if re.search(r'影响了\x01的心', marked):
        return R('协助人', 'confidant-name', 'high')
    if ctx['is_dream']:
        return R('协助人', 'dream-confidant', 'medium')
    if re.search(r'(?:与|和|跟|找|陪|让|被)\s*\x01', marked):
        if re.search(r'的关系|之间|一起|度过|聊了|搭档|人生咨询|品尝|追赶|看穿|去海边|约定的|影响', line):
            return R('协助人', 'confidant-name', 'high')
    if re.search(r'梦见.*\x01', marked) or re.search(r'\x01去海边', marked):
        return R('协助人', 'confidant-name', 'medium')
    if re.search(r'跟\x01(?:已经搭档合作|聊了一下)', marked):
        return R('协助人', 'confidant-name', 'high')
    if re.search(r'(?:与|和)\s*\x01\s*的关系', marked):
        return R('协助人', 'confidant-name', 'high')
    if re.search(r'^与\x01[。.]?$', bare_marked) and ('获得了' in text or ctx['is_costume']):
        return R('服装名' if ctx['is_costume'] else '道具名', 'item-list', 'high')
    if 'coop' in ctx['name'] and idx == 7:
        return R('协助人', 'confidant-name', 'medium')

    # ---- 7. goods / items / decor / environment ---------------------------
    if re.search(r'[（(]\x01个[）)]', marked):
        return R('数量', 'counter-ge', 'high')
    if re.search(r'(?:挂着|放着|铺着|贴着|装饰着|放置着)『?\x01', marked):
        return R('装饰名', 'decor-name', 'medium')
    if re.search(r'(?:^|在)\x01上面', marked):
        return R('道具名', 'object-name', 'medium')
    if ctx['is_freezer'] and re.search(r'里面有\x01和', marked):
        return R('道具名', 'object-name', 'medium')
    if re.search(r'里面有\x01和', marked) or re.search(r'和\x01(?:哦|……)', marked):
        return R('道具名', 'object-name', 'medium')
    if re.search(r'获得了\s*\x01', marked):
        return R('服装名' if ctx['is_costume'] else '道具名', 'obtained-item', 'medium')
    if re.search(r'\x01将达到获取上限', marked):
        return R('道具名', 'obtained-item', 'medium')
    if re.search(r'(?:手里(?:的)?|带来的|掉落的|捡到的|找到的)\x01', marked):
        return R('道具名', 'held-item', 'medium')
    if ctx['is_food'] and not re.search(r'(?:个|元|枚|次|天)', post):
        return R('商品名', 'goods-name', 'medium')
    if ctx['is_shortcut_test']:
        if re.search(r'主攻\x01', marked): return R('主攻选项', 'debug-select', 'medium')
        if re.search(r'副攻\x01', marked): return R('副攻选项', 'debug-select', 'medium')
        if re.search(r'选项\x01', marked): return R('选项编号', 'debug-select', 'medium')
        if re.search(r'路线\x01', marked): return R('路线', 'debug-select', 'medium')
        if re.search(r'车站\x01', marked): return R('车站', 'debug-select', 'medium')
        if re.search(r'选择结束：\x01', marked): return R('选项', 'debug-select', 'medium')
    if re.fullmatch(r'[『「]?\x01[』」]?[。.]?', bare_marked):
        if ctx['is_decoration']:
            return R('装饰名', 'decor-name', 'high')
        if ctx['is_cd_select']:
            return R('CD名', 'cd-name', 'medium')
        if ctx['is_seed_select']:
            return R('种子名', 'seed-name', 'medium')
        if ctx['is_myp_info']:
            return R('类别名', 'myp-category', 'high')
        if ctx['is_book']:
            return R('书名', 'book-name', 'medium')
        if ctx['is_food']:
            return R('商品名', 'goods-name', 'medium')
        if ctx['is_gift']:
            return R('礼物名', 'gift-list', 'high')
        if ctx['kind'] == 'sel':
            return R('选项名', 'bare-option', 'medium')
        if ctx['is_bare_list']:
            return R('名称', 'bare-list', 'low')
    if ctx['is_item_table']:
        return R('商品名', 'item-table', 'medium')
    if ctx['is_book']:
        return R('书名', 'book-name', 'medium')

    # ---- 8. defaults based on names / contexts ---------------------------
    if re.search(r'『\x01』', marked) and not ctx['is_persona']:
        return R('名称', 'quoted-name', 'low')
    if ctx['is_persona']:
        return R('人格面具名', 'persona-fallback', 'low')
    if ctx['is_battle_talk'] and idx == 2:
        return R('人格面具名', 'battle-talk-persona', 'medium')
    if ctx['is_battle_talk'] and idx == 0 and not ctx['is_enemy_debug']:
        return R('金额', 'battle-talk-money', 'medium')
    if ctx['is_gift']:
        return R('礼物名', 'gift-fallback', 'low')
    if ctx['is_freezer'] or ctx['is_letter']:
        return R('道具名', 'object-name', 'low')
    if ctx['is_shortcut_test']:
        if '选项' in line:
            return R('选项', 'option-value', 'low')
    if ctx['is_enemy_debug']:
        return R('调试值', 'debug-field', 'low')
    if 'error' in ctx['name'] or 'debug' in ctx['name']:
        return R('调试值', 'debug-fallback', 'low')

    return None


# ---------------------------------------------------------------------------
# public inference
# ---------------------------------------------------------------------------

def infer_vars(text, name='', src='', speaker=None, kind=None):
    """Return {start_offset: info} for every [var N] in text."""
    occs = list(VAR_RE.finditer(text))
    if not occs:
        return {}
    ctx = _context(text, name, src, speaker, kind)
    labels = {}

    # 1) multi-variable sentence templates
    for pat, labs, rule, conf in TEMPLATE_RULES:
        rx = re.compile(pat)
        for tm in rx.finditer(text):
            for gi, lab in enumerate(labs, 1):
                st = tm.start(gi)
                if st >= 5 and text[st - 5:st] == '[var ':
                    st -= 5          # capture group is the digits; tag starts 5 chars earlier
                if st < 0 or st in labels:
                    continue
                if text.startswith('[var ', st):
                    labels[st] = {'label': lab, 'rule': rule, 'confidence': conf,
                                  'fallback': False}

    # 2) per-occurrence local context
    for m in occs:
        if m.start() in labels:
            continue
        info = _infer_one(text, m, ctx)
        if info:
            info = dict(info)
            info['fallback'] = False
            labels[m.start()] = info

    # 3) readable fallback
    for m in occs:
        if m.start() not in labels:
            labels[m.start()] = {
                'label': '变量' + m.group(1),
                'rule': 'fallback',
                'confidence': 'none',
                'fallback': True,
            }
    return labels


def _stlvlabel(m, text, arg):
    """Context-aware [stLvLabel N L] rendering."""
    parts = arg.split()
    if len(parts) < 2:
        return None
    try:
        idx = int(parts[0])
    except ValueError:
        return None
    lv = parts[1]
    stat = STAT_NAMES.get(idx)
    if stat is None:
        return None
    # If the same line already names this stat, just say "等级4" so it does not
    # read "灵巧…灵巧等级4".
    ls, le = _line_span(text, m.start())
    line = text[ls:le]
    short = re.search(r'\[st(?:Label|Icon) ' + str(idx) + r'\]', line) is not None
    return ('等级' + lv) if short else (stat + '等级' + lv)


def infer_dialog(text, name='', src='', speaker=None, kind=None):
    """Analyse one dialog; returns occurrences, hidden tags and stats."""
    if not text or '[' not in text:
        return {'occurrences': [], 'hidden': [], 'stats': {
            'var_total': 0, 'var_inferred': 0, 'var_fallback': 0,
            'semantic': 0, 'hidden': 0}}
    labels = infer_vars(text, name, src, speaker, kind)
    occurrences, hidden = [], []
    semantic = 0
    for m in KNOWN_TAG_RE.finditer(text):
        tag = m.group(1)
        arg = (m.group(2) or '').strip()
        raw = m.group(0)
        if tag == 'var':
            info = labels.get(m.start())
            if not info:
                info = {'label': '变量' + arg, 'rule': 'fallback',
                        'confidence': 'none', 'fallback': True}
            occurrences.append({
                'raw': raw, 'tag': 'var', 'index': int(arg) if arg.isdigit() else arg,
                'label': info['label'], 'rule': info['rule'],
                'confidence': info['confidence'], 'fallback': info['fallback'],
                'offset': m.start(),
            })
        elif tag in ('stIcon', 'stLabel', 'stLvLabel'):
            first = arg.split()[0] if arg.split() else ''
            occurrences.append({
                'raw': raw, 'tag': tag, 'arg': arg,
                'label': STAT_NAMES.get(int(first)) if first.isdigit() else tag,
                'rule': 'stat-map', 'confidence': 'high', 'fallback': False,
                'offset': m.start(),
            })
            semantic += 1
        elif tag == 'sumi':
            parts = arg.split()
            variant = parts[1] if len(parts) > 1 else '0'
            occurrences.append({
                'raw': raw, 'tag': tag, 'arg': arg,
                'label': SUMI_NAMES.get(variant, '芳泽'),
                'rule': 'sumi-name', 'confidence': 'medium', 'fallback': False,
                'offset': m.start(),
            })
            semantic += 1
        elif tag in DECOR_TAGS:
            hidden.append({'raw': raw, 'tag': tag, 'arg': arg,
                           'reason': DECOR_TAGS[tag], 'offset': m.start()})
    stats = {
        'var_total': len([o for o in occurrences if o['tag'] == 'var']),
        'var_inferred': len([o for o in occurrences if o['tag'] == 'var' and not o['fallback']]),
        'var_fallback': len([o for o in occurrences if o['tag'] == 'var' and o['fallback']]),
        'semantic': semantic,
        'hidden': len(hidden),
    }
    return {'occurrences': occurrences, 'hidden': hidden, 'stats': stats}


def render_dialog(text, name='', src='', speaker=None, kind=None):
    """Render a raw dialog into clean reader + plain text.

    reader: runtime placeholder -> ⟦label|var N⟧ (rendered as a chip by the UI);
            named vars stay [fName]/[lName]/[group] for the glossary panel.
    plain : runtime placeholder -> 〔label〕; named vars stay as-is; decor hidden.
    """
    if not text or '[' not in text:
        return {'reader': text, 'plain': text, 'occurrences': [], 'hidden': [],
                'stats': {'var_total': 0, 'var_inferred': 0, 'var_fallback': 0,
                          'semantic': 0, 'hidden': 0}}
    labels = infer_vars(text, name, src, speaker, kind)
    analysis = infer_dialog(text, name, src, speaker, kind)
    reader_parts, plain_parts = [], []
    pos = 0
    changed = False
    for m in KNOWN_TAG_RE.finditer(text):
        tag = m.group(1)
        arg = (m.group(2) or '').strip()
        if tag == 'var':
            info = labels.get(m.start()) or {
                'label': '变量' + arg, 'rule': 'fallback', 'confidence': 'none',
                'fallback': True}
            lit = text[pos:m.start()]
            reader_parts.append(lit)
            reader_parts.append('\u27e6' + info['label'] + '|var ' + arg + '\u27e7')
            plain_parts.append(lit)
            plain_parts.append('\u3014' + info['label'] + '\u3015')
            pos = m.end()
            changed = True
        elif tag in NAMED_VAR_LABELS:
            continue
        elif tag == 'stIcon':
            lit = text[pos:m.start()]
            reader_parts.append(lit); plain_parts.append(lit)
            pos = m.end(); changed = True
        elif tag == 'stLabel':
            label = STAT_NAMES.get(int(arg)) if arg.isdigit() else None
            if label is None:
                continue
            lit = text[pos:m.start()]
            reader_parts.append(lit + label); plain_parts.append(lit + label)
            pos = m.end(); changed = True
        elif tag == 'stLvLabel':
            label = _stlvlabel(m, text, arg)
            if label is None:
                continue
            lit = text[pos:m.start()]
            reader_parts.append(lit + label); plain_parts.append(lit + label)
            pos = m.end(); changed = True
        elif tag == 'sumi':
            parts = arg.split()
            variant = parts[1] if len(parts) > 1 else '0'
            label = SUMI_NAMES.get(variant, '芳泽')
            lit = text[pos:m.start()]
            reader_parts.append(lit + label); plain_parts.append(lit + label)
            pos = m.end(); changed = True
        elif tag in DECOR_TAGS:
            lit = text[pos:m.start()]
            reader_parts.append(lit); plain_parts.append(lit)
            pos = m.end(); changed = True
    if not changed:
        return {'reader': text, 'plain': text, 'occurrences': analysis['occurrences'],
                'hidden': analysis['hidden'], 'stats': analysis['stats']}
    tail = text[pos:]
    reader_parts.append(tail); plain_parts.append(tail)
    return {'reader': ''.join(reader_parts), 'plain': ''.join(plain_parts),
            'occurrences': analysis['occurrences'], 'hidden': analysis['hidden'],
            'stats': analysis['stats']}


def strip_markers(text):
    """Turn reader markers back into readable plain text (for search/previews)."""
    if not text or '\u27e6' not in text:
        return text
    return MARK_RE.sub(lambda m: '\u3014' + m.group(1) + '\u3015', text)


# ---------------------------------------------------------------------------
# corpus statistics (standalone)
# ---------------------------------------------------------------------------

def _scan_reader_data():
    import os, json
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    data = os.path.join(root, 'reader', 'data')
    scenes = {}
    if not os.path.isdir(data):
        return scenes
    sdir = os.path.join(data, 'scenes')
    for fn in sorted(os.listdir(sdir)):
        if fn.endswith('.json'):
            with open(os.path.join(sdir, fn), encoding='utf-8') as fh:
                scenes.update(json.load(fh))
    return scenes


def main():
    scenes = _scan_reader_data()
    total = collections.Counter()
    labels = collections.Counter()
    rules = collections.Counter()
    confs = collections.Counter()
    tag_kinds = collections.Counter()
    fallbacks = []
    for sid, sc in scenes.items():
        for d in sc.get('dlg', []):
            res = infer_dialog(d.get('t', ''), d.get('i', ''), d.get('f', ''),
                               d.get('s'), d.get('k'))
            st = res['stats']
            total['var'] += st['var_total']
            total['inferred'] += st['var_inferred']
            total['fallback'] += st['var_fallback']
            total['semantic'] += st['semantic']
            total['hidden'] += st['hidden']
            for o in res['occurrences']:
                tag_kinds[o['tag']] += 1
                if o['tag'] == 'var':
                    labels[o['label']] += 1
                    rules[o['rule']] += 1
                    confs[o['confidence']] += 1
                    if o['fallback']:
                        fallbacks.append((sid, d.get('i'), d.get('t', '')[:120], o))
            for h in res['hidden']:
                tag_kinds[h['tag']] += 1
    print('=== tag kinds ===')
    for k, v in tag_kinds.most_common():
        print('  {:10} {}'.format(k, v))
    print('=== var inference ===')
    print('  total={} inferred={} fallback={} ({:.1f}% inferred)'.format(
        total['var'], total['inferred'], total['fallback'],
        100.0 * total['inferred'] / max(1, total['var'])))
    print('  confidence:', dict(confs))
    print('  labels:')
    for k, v in labels.most_common():
        print('    {:12} {}'.format(k, v))
    print('  rules:')
    for k, v in rules.most_common():
        print('    {:24} {}'.format(k, v))
    print('=== fallback samples ({} total) ==='.format(len(fallbacks)))
    for sid, name, text, o in fallbacks[:100]:
        print('  [{}] {} :: {}'.format(sid, name, text.replace('\n', ' / ')))
    return 0


if __name__ == '__main__':
    sys.exit(main())
