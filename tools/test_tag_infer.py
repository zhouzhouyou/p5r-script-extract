#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Tests for tools/tag_infer.py and the generated reader data.

Run: python tools/test_tag_infer.py
"""

import os
import re
import sys
import json

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import tag_infer as ti  # noqa: E402

PASS = 0
FAIL = 0


def check(label, actual, expected):
    global PASS, FAIL
    if actual == expected:
        PASS += 1
        print('  ok   ' + label)
    else:
        FAIL += 1
        print('  FAIL ' + label)
        print('        got  ' + repr(actual))
        print('        want ' + repr(expected))


def render(text, name='', src='', speaker=None, kind=None):
    return ti.render_dialog(text, name, src, speaker, kind)


def labels_of(res):
    return [o['label'] for o in res['occurrences'] if o['tag'] == 'var']


print('1) fixed tag meanings')
res = render('[stIcon 0][stLabel 0]')
check('stIcon hidden, stLabel -> 知识', res['plain'], '知识')
check('ids map to the five social stats',
      [ti.STAT_NAMES[i] for i in range(5)],
      ['知识', '魅力', '灵巧', '勇气', '体贴'])
res = render('需要[stLvLabel 3 2]左右的[stIcon 3][stLabel 3]……')
check('stLvLabel short form when same line names the stat',
      res['plain'], '需要等级2左右的勇气……')
res = render('如果有[stLvLabel 0 3]的话，或许就能邀请她……')
check('stLvLabel full form without a nearby stLabel',
      res['plain'], '如果有知识等级3的话，或许就能邀请她……')
res = render('信念　[sumi 10 0]的\n协助关系')
check('sumi full name', res['plain'], '信念　芳泽（霞/堇）的\n协助关系')
res = render('感觉与[sumi 10 1]的关系快要加深了……')
check('sumi given name', res['plain'], '感觉与霞/堇的关系快要加深了……')

print('2) runtime variable inference')
res = render('是第[var 1]战了！', 'MSG_BTLCOUNT', 'BATTLE\\EVENT\\SCRIPT\\0346.BF')
check('battle count -> 场次', labels_of(res), ['场次'])
check('reader uses a marker', res['reader'], '是第⟦场次|var 1⟧战了！')
check('plain uses 〔〕', res['plain'], '是第〔场次〕战了！')
res = render('……给，这是[var 0]元。', 'TalkMsg_GUY_NEGO_PAYFOR_', 'BATTLE\\TALK\\TALK_01JIGAKU.BF')
check('money -> 金额', labels_of(res), ['金额'])
res = render('在[var 2]属性的人格面具[var 5]的影响下，\n似乎可以和真度过更亲密的时光……')
check('persona affinity pair', labels_of(res), ['属性', '人格面具名'])
res = render('送出了[var 30]……', 'MND_GIFT_002_001', 'EVENT_DATA\\SCRIPT\\E800\\E002.BF')
check('gift -> 礼物名', labels_of(res), ['礼物名'])
res = render('感觉与[var 7]的关系快要加深了……', 'MND_COOP_RANK_UP_OK', 'CAMP\\CHAT\\X.BF')
check('confidant -> 协助人', labels_of(res), ['协助人'])
res = render('历史[bitflag 0 0 30 1]', 'SEL_028_0_0', 'EVENT_DATA\\MESSAGE\\E400\\E434_004.BMD')
check('bitflag hidden', res['plain'], '历史')
res = render('[coop 3 5 6]嗯，虽说耳听为虚。', 'MSG_003_0_0', 'EVENT_DATA\\SCRIPT\\E700\\E700_001.BF')
check('coop hidden', res['plain'], '嗯，虽说耳听为虚。')
res = render('[selTex 1]用钥匙锁住！\n快逃吧！', 'SEL_005_0_0', 'EVENT_DATA\\MESSAGE\\E100\\E115.BMD')
check('selTex hidden', res['plain'], '用钥匙锁住！\n快逃吧！')
res = render('获得了[var 0]\n与[var 1]。', 'SYSTEM_GET_COSTUME_P4', 'SCRIPT\\FIELD\\FSCR8000_001_000.BF')
check('costume list -> 服装名', labels_of(res), ['服装名', '服装名'])
res = render('　[var 0]　', 'MSG_INFO_UPDATE1', 'FIELD\\MY_PALACE\\INFO\\MYP_ENTER_INFO.BMD')
check('My Palace category -> 类别名', labels_of(res), ['类别名'])

print('3) fallback and named placeholders')
res = render('[var 9]', 'MSG_UNKNOWN', 'SOMEWHERE\\X.BMD')
check('unknown var falls back to 变量N', labels_of(res), ['变量9'])
check('fallback reader marker', res['reader'], '⟦变量9|var 9⟧')
check('fallback plain text', res['plain'], '〔变量9〕')
check('fallback flagged', res['occurrences'][0]['fallback'], True)
res = render('[fName]一行人决定举办庆功宴。', 'X', 'EVENT_DATA\\MESSAGE\\E000\\E000_200.BMD')
check('named variable preserved in both renderings',
      (res['reader'], res['plain']),
      ('[fName]一行人决定举办庆功宴。', '[fName]一行人决定举办庆功宴。'))
check('named variable is not a runtime occurrence', labels_of(res), [])

print('4) generated reader data invariants')
index = json.load(open(os.path.join(ROOT, 'reader', 'data', 'index.json'), encoding='utf-8'))
check('scene count kept', index['totals']['scenes'], 2648)
check('dialog count kept', index['totals']['lines'], 158903)
check('named var counts kept', {v['n']: v['c'] for v in index['vars']},
      {'fName': 2821, 'lName': 1194, 'group': 44})
guide = {g['tag']: g for g in index['tagGuide']}
check('tag guide has every kind', sorted(guide), sorted([
    'var', 'stLabel / stIcon', 'stLvLabel', 'sumi', 'coop', 'bitflag',
    'itemIcon', 'selTex', 'fName / lName / group']))
check('guide var count', guide['var']['count'], 5363)
check('no unresolved var in the current corpus', index['tagStats']['varFallback'], 0)
check('sumi count', guide['sumi']['count'], 205)
check('hidden decor counts',
      (guide['coop']['count'], guide['bitflag']['count'],
       guide['itemIcon']['count'], guide['selTex']['count']),
      (2697, 330, 54, 8))
RAW_ENGINE = re.compile(r'\[(?:var|stIcon|stLabel|stLvLabel|sumi|coop|bitflag|itemIcon|selTex)(?:[ \t][^\]\n]*)?\]')
MARK = re.compile(r'\u27e6([^|\u27e7]+)\|(var \d+)\u27e7')
raw_var = 0
raw_c = 0
bad_marker = 0
c_lines = 0
for cat in ['main', 'script', 'confidant', 'daily', 'battle', 'facility', 'mypalace']:
    scenes = json.load(open(os.path.join(ROOT, 'reader', 'data', 'scenes', cat + '.json'),
                            encoding='utf-8'))
    for sid, sc in scenes.items():
        for d in sc['dlg']:
            raw_var += len(ti.VAR_RE.findall(d.get('t', '')))
            if 'c' in d:
                c_lines += 1
                if RAW_ENGINE.search(d['c']):
                    raw_c += 1
                stripped = MARK.sub('', d['c'])
                if '⟦' in stripped or '⟧' in stripped:
                    bad_marker += 1
check('raw text still carries every [var N]', raw_var, 5363)
check('cleaned text carries no raw engine tags', raw_c, 0)
check('all runtime markers are well-formed', bad_marker, 0)
check('some dialogs were cleaned', c_lines > 6000, True)

# index previews must be readable too
bad_p = [s['id'] for s in index['scenes'] if RAW_ENGINE.search(s.get('p', ''))]
check('index previews have no raw engine tags', bad_p[:3], [])

print('\n{} passed, {} failed'.format(PASS, FAIL))
sys.exit(1 if FAIL else 0)
