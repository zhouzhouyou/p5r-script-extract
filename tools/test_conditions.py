#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Tests for condition inference and the 能力条件 tab data.

Run: python tools/test_conditions.py
"""
import os
import sys
import json

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'tools'))
import condition_infer as ci

pass_n = 0
fail_n = 0


def check(label, actual, expected):
    global pass_n, fail_n
    if actual == expected:
        pass_n += 1
        print('  ok   ' + label)
    else:
        fail_n += 1
        print('  FAIL ' + label)
        print('        got  ' + repr(actual)[:300])
        print('        want ' + repr(expected)[:300])


def check_true(label, cond, detail=''):
    check(label, bool(cond), True)
    if not cond and detail:
        print('        ' + str(detail)[:300])


def summary(raw):
    return ci.summarize_condition(raw)['summary']


print('1) stat conditions')
check('stat mapping 0..4',
      [ci.summarize_condition('GET_PC_PARAM_LV(1, %d) >= 2' % i)['summary'] for i in range(5)],
      ['知识 ≥ 2', '魅力 ≥ 2', '灵巧 ≥ 2', '勇气 ≥ 2', '体贴 ≥ 2'])
check('stat < keeps operator', summary('GET_PC_PARAM_LV(1, 3) < 2'), '勇气 < 2')
check('stat confidence high', ci.summarize_condition('GET_PC_PARAM_LV(1, 3) >= 2')['hints'][0]['confidence'], 'high')
check('dynamic stat arg is not guessed', summary('GET_PC_PARAM_LV(1, sVar18) < var54'), '')
check('composite stat condition joins hints',
      summary('(GET_PC_PARAM_LV(1, 3) < 2) && (GET_PC_PARAM_LV(1, 0) >= 2)'),
      '勇气 < 2；知识 ≥ 2')
check('three-stat AND keeps every hint',
      summary('(GET_PC_PARAM_LV(1, 3) >= 2) && (GET_PC_PARAM_LV(1, 0) >= 2) && (GET_PC_PARAM_LV(1, 1) >= 2)'),
      '勇气 ≥ 2；知识 ≥ 2；魅力 ≥ 2')

print('2) date and time conditions')
check('exact date', summary('CHK_DAYS(4, 1) == 1'), '日期为 4 月 1 日')
check('exact date == 0', summary('CHK_DAYS(4, 1) == 0'), '日期不是 4 月 1 日')
check('exact date hex day', summary('CHK_DAYS(12, 0x10) == 1'), '日期为 12 月 16 日')
check('date range', summary('CHK_DAYS_STARTEND(4, 1, 11, 1) == 1'), '日期在 4 月 1 日–11 月 1 日')
check('date range == 0', summary('CHK_DAYS_STARTEND(4, 1, 11, 1) == 0'), '日期不在 4 月 1 日–11 月 1 日')
check('date range nested expression', summary('CHK_DAYS_STARTEND(4, 9, 5, (2 - 1)) == 1'), '日期在 4 月 9 日–5 月 1 日')
check('date range rejects invalid months', summary('CHK_DAYS_STARTEND(13, 1, 14, 1) == 1'), '')
check('get_time shows raw slot only', summary('GET_TIME() == 5'), '时段 = 5')
check('get_time confidence low', ci.summarize_condition('GET_TIME() == 5')['hints'][0]['confidence'], 'low')
check('month/day/weekday', [summary('GET_MONTH() == 4'), summary('GET_DAY() == 1'), summary('GET_DAYOFWEEK() == 1')],
      ['月份 = 4', '日期（日） = 1', '星期 = 1'])
check('holiday with function args', summary('GET_YASUMI_SET_DAYS(GET_MONTH(), GET_DAY()) == 0'), '当天不是休息日/假期')
check('holiday == 1', summary('GET_YASUMI_SET_DAYS(GET_MONTH(), GET_DAY()) == 1'), '当天是休息日/假期')
check('TBL_365_VALUE is deliberately unresolved', summary('TBL_365_VALUE(3) == 0'), '')

print('3) flags, confidant, mission, chat, counters')
check('section starts from sRoyalBits', ci.SROYAL_SECTION_STARTS, [0, 3072, 6144, 11264, 11776, 12288, 12800])
b1 = ci.summarize_condition('BIT_CHK((0x10000000 + 720)) == 1')
check('flag true with section + global id + community name',
      b1['summary'], '事件/协助人/恋爱标志 · Section 1 #720（全局 #3792）为真（社区标注：与真（新岛真）成为恋人）')
check('flag false keeps section/global/name',
      summary('BIT_CHK((0x10000000 + 720)) == 0'),
      '事件/协助人/恋爱标志 · Section 1 #720（全局 #3792）为假（社区标注：与真（新岛真）成为恋人）')
check('flag bare check means true', '为真' in summary('BIT_CHK((0x20000000 + 80))'), True)
check('flag bank named', '事件/协助人/恋爱标志' in summary('BIT_CHK((0x10000000 + 720)) == 1'), True)
check('unknown bank still readable', '未知位段标志(0x60000000)+5 为真' in summary('BIT_CHK((0x60000000 + 5)) == 1'), True)
check('section 0 absolute id', summary('BIT_CHK((0 + 96)) == 1'),
      '剧情/日常事件标志 · Section 0 #96（全局 #96）为真（社区标注：Disables Quick Travel）')
check('section 2 map unlock name', summary('BIT_CHK((0x20000000 + 195)) == 1'),
      '场景/日常/队伍标志 · Section 2 #195（全局 #6339）为真（社区标注：解锁吉祥寺）')
check('section 3 absolute id',
      'Section 3 #310（全局 #11574）' in summary('BIT_CHK((0x30000000 + 310)) == 1'), True)
check('section 4 black mask name', summary('BIT_CHK((0x40000000 + 272)) == 1'),
      '系统/队伍/特殊事件标志 · Section 4 #272（全局 #12048）为真（社区标注：启用黑面具状态的明智）')
check('section 5 absolute id',
      'Section 5 #75（全局 #12363）' in summary('BIT_CHK((0x50000000 + 75)) == 1'), True)
check('vendored community mapping loaded', len(ci.COMMUNITY_FLAG_NAMES), 7806)
check('community mapping metadata total', ci.COMMUNITY_FLAG_META.get('total'), 7806)
check('community mapping name is used', summary('BIT_CHK((0x50000000 + 75)) == 1'),
      '剧情/教程/迷宫进度标志 · Section 5 #75（全局 #12363）为真（社区标注：7/13 Fusion Alarm Occurence Tutorial 7）')
check('Potentially Unused is not shown as a name',
      'Potentially Unused' in summary('BIT_CHK((0x10000000 + 1027)) == 1'), False)
check('curated Chinese name overrides the English mapping', ci._flag_display_name(3792), '与真（新岛真）成为恋人')
check('wiki prefix is stripped from mapped names', ci._flag_display_name(11277), '双叶作为导航员')
check('community names: tired / navigator / NG+', [
      ci.FLAG_NAMES[6147], ci.FLAG_NAMES[11277], ci.FLAG_NAMES[11790]],
      ['进入“疲劳”状态', '双叶作为导航员', '二周目（New Game+）标志'])
check('romance 3792..3800 order', [ci.FLAG_NAMES[i] for i in range(3792, 3801)],
      ['与真（新岛真）成为恋人', '与春（奥村春）成为恋人', '与杏（高卷杏）成为恋人',
       '与双叶（佐仓双叶）成为恋人', '与千早（御船千早）成为恋人', '与武见（武见妙）成为恋人',
       '与川上（川上贞代）成为恋人', '与大宅（大宅一子）成为恋人', '与一二三（东乡一二三）成为恋人'])
check('dynamic flag offset is not guessed', summary('BIT_CHK((0x10000000 + var3)) == 1'), '')
check('flag confidence is medium for 0x10000000', b1['hints'][0]['confidence'], 'medium')
check('flag confidence is low for 0x30000000', ci.summarize_condition('BIT_CHK((805306368 + 310)) == 1')['hints'][0]['confidence'], 'low')
check('confidant known name', summary('CMM_GET_LV(13) == 10'), '协助人#13（岩井宗久） 等级 = 10')
check('confidant unknown id stays #N', summary('CMM_GET_LV(99) == 5'), '协助人#99 等级 = 5')
check('confidant 15/16 from OR-chain romance pairing',
      [summary('CMM_GET_LV(15) == 10'), summary('CMM_GET_LV(16) == 10')],
      ['协助人#15（川上贞代） 等级 = 10', '协助人#16（大宅一子） 等级 = 10'])
check('confidant exist', [summary('CMM_EXIST(23) == 1'), summary('CMM_EXIST(23) == 0')], ['协助人#23 已解锁', '协助人#23 未解锁'])
check('mission state', summary('MISSION_GET_STATE(8) == 3'), '任务#8 状态 = 3')
check('chat read', [summary('CHAT_CHECK_READ(-1) == 0'), summary('CHAT_CHECK_READ(5) == 1')], ['聊天（全部/任意）未读', '聊天#5已读'])
check('chat switch/arrival',
      [summary('CHAT_CHECK_SWITCH(-1) == 1'), summary('CHAT_CHECK_ARRIVAL(299) == 0')],
      ['聊天（全部/任意）开关开启', '聊天#299 尚未到达'])
check('counter', summary('GET_COUNT(299) == 0'), '计数器#299 = 0')
check('item count', summary('GET_ITEM_NUM(99) >= 1'), '持有道具数量 ≥ 1')
check('invite work', summary('GET_INVITE_WORK(1) == 5'), '邀请位#1 协助人 = 5')
check('book read', summary('CMM_BOOK_READ_END(var3) == 1'), '书籍已读完')

print('4) unresolved / local-state conditions are not guessed')
for raw in ['var0 == 0', 'sVar2 == 2', 'GET_AND(sVar0, GET_L_SHIFT(1, var7)) != 0',
            'TBL_365_VALUE(3) == 0', 'AI_CHK_UNIBAD(sVar10, 0x0800) != 1',
            'MDL_GET_ANIM(var30) != 0', 'BIT_CHK(var4) == 0', 'else']:
    check('no hint: ' + raw, summary(raw), '')
check('raw expression is never modified by summarize', ci.summarize_condition('GET_PC_PARAM_LV(1, 3) >= 2')['hints'][0]['raw'], 'GET_PC_PARAM_LV(1, 3) >= 2')

print('5) conditions.json invariants')
p = os.path.join(ROOT, 'reader', 'data', 'conditions.json')
check_true('conditions.json exists', os.path.exists(p), p)
if os.path.exists(p):
    D = json.load(open(p, encoding='utf-8'))
    st = D['stats']
    check('entry counts', [st['hintEntries'], st['flowEntries'], st['totalEntries']], [46, 439, 485])
    check('flow sources sum to entries', sum(1 for e in D['entries'] if e['kind'] == 'flow'), st['flowEntries'])
    check('fallback/block/hint counts',
          [st['flowFallbackEntries'], st['flowBlockEntries'], st['flowHintEntries']], [341, 72, 26])
    check('entry ids are unique', len({e['id'] for e in D['entries']}), len(D['entries']))
    scenes = {}
    for c in ['main', 'script', 'confidant', 'daily', 'battle', 'facility', 'mypalace']:
        scenes.update(json.load(open(os.path.join(ROOT, 'reader', 'data', 'scenes', c + '.json'), encoding='utf-8')))
    bad_targets = []
    bad_markers = []
    for e in D['entries']:
        t = e.get('target') or {}
        sc = scenes.get(t.get('scene'))
        if not sc:
            bad_targets.append(e['id'] + ': no scene')
            continue
        d = next((x for x in sc['dlg'] if x.get('i') == t.get('msg')), None)
        if not d:
            bad_targets.append(e['id'] + ': no msg ' + str(t.get('msg')))
        if not e.get('stats'):
            bad_targets.append(e['id'] + ': no stats')
        for s in e.get('snippets') or []:
            if '\u27e6' in (s.get('text') or '') or '\u27e7' in (s.get('text') or ''):
                bad_markers.append(e['id'])
    check('every target resolves to a real scene dialog', bad_targets, [])
    check('snippets contain no reader markers', bad_markers, [])
    hints = [e for e in D['entries'] if e['kind'] == 'hint']
    check('every hint entry has stLvLabel raw + stats',
          all('[stLvLabel' in e['raw'] and e['stats'] for e in hints), True)
    check('hint scenes match a stLvLabel dialog',
          all(any('[stLvLabel' in (d.get('t') or '') for d in scenes[e['target']['scene']]['dlg']
                  if d.get('i') == e['target']['msg']) for e in hints), True)
    flow = [e for e in D['entries'] if e['kind'] == 'flow']
    check('every flow raw is a GET_PC_PARAM_LV condition',
          all('GET_PC_PARAM_LV(1,' in e['raw'] for e in flow), True)
    check('fallback flow entries carry no misleading snippet',
          all(not e['snippets'] for e in flow if e['source'] == 'fallback'), True)
    check('non-fallback flow entries carry snippets',
          all(e['snippets'] for e in flow if e['source'] != 'fallback'), True)
    check('byStat sums cover stat occurrences',
          sum(st['byStat'].values()) >= st['totalEntries'] and set(st['byStat']) == set(D['statsOrder']), True)
    # mapping checks proved against the in-game requirement text
    def find(prefix, line):
        return next(e for e in flow if e['id'] == prefix + '|' + str(line))
    check('CORP002 stat index 0 = knowledge', find('flow|FIELD/NPC/CORP002.BF', 1104)['stats'][0]['name'], '知识')
    check('CORP002 stat index 1 = charm', find('flow|FIELD/NPC/CORP002.BF', 1230)['stats'][0]['name'], '魅力')
    check('CORP012 stat index 3 = courage', find('flow|FIELD/NPC/CORP012.BF', 946)['stats'][0]['name'], '勇气')
    check('CORP005 stat index 4 = kindness', find('flow|FIELD/NPC/CORP005.BF', 793)['stats'][0]['name'], '体贴')
    check('E127 courage gate target', [find('flow|EVENT_DATA/SCRIPT/E100/E127_001.BF', 42)['target']['msg'],
                                       find('flow|EVENT_DATA/SCRIPT/E100/E127_001.BF', 42)['stats'][0]['name']],
          ['MSG_NOT_SELECT_PARA', '勇气'])
    check('E283 composite gate has both stats',
          [s['name'] for s in find('flow|EVENT_DATA/SCRIPT/E200/E283_001.BF', 55)['stats']], ['勇气', '知识'])
    check('C012 courage >=4 gate uses the hint text',
          [find('flow|FIELD/NPC/CORP012.BF', 368)['target']['msg'], find('flow|FIELD/NPC/CORP012.BF', 368)['source']],
          ['MND_C12_PRECOOP_10_00', 'hint'])

print('6) condition-terms.json invariants')
tp = os.path.join(ROOT, 'reader', 'data', 'condition-terms.json')
check_true('condition-terms.json exists', os.path.exists(tp), tp)
if os.path.exists(tp):
    T = json.load(open(tp, encoding='utf-8'))
    terms = T['terms']; meta = T['meta']
    check('term count matches meta', len(terms), meta['withHints'])
    check_true('hint coverage > 6000 unique alternatives', len(terms) > 6000, len(terms))
    check('local-variable conditions are not in terms',
          ('var0 == 0' in terms, 'sVar2 == 2' in terms), (False, False))
    check('pure TBL_365 condition has no hint', 'TBL_365_VALUE(3) == 0' in terms, False)
    check('no hint text claims TBL_365 semantics',
          all('日程' not in v['summary'] and 'TBL' not in v['summary'] for v in terms.values()), True)
    sample = list(terms.items())[:200]
    bad = [k for k, v in sample if ci.summarize_condition(k)['summary'] != v['summary']]
    check('terms match the summarizer', bad, [])
    check('every term keeps a non-empty summary', all(v.get('summary') for v in terms.values()), True)
    check('terms include stat/date/flag examples',
          all(any(x in k for k in terms) for x in ['GET_PC_PARAM_LV(1, 3)', 'CHK_DAYS(', 'BIT_CHK((0x10000000']), True)
    check('confidence values are valid', set(v['confidence'] for v in terms.values()) <= {'high', 'medium', 'low'}, True)

print('\n%d passed, %d failed' % (pass_n, fail_n))
sys.exit(1 if fail_n else 0)
