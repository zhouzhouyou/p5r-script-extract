#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Audit the flow-script conditions in this workspace.

Reads reader/data/timeline/*.json and _staging/flow/**/*.flow and reports:

  * how many branch / dyn conditions there are and how many are readable hints
  * which condition functions appear (timeline and flow)
  * flag banks used by BIT_CHK / BIT_ON / BIT_OFF, with call-site context
  * date/time argument shapes (CHK_DAYS, CHK_DAYS_STARTEND, GET_TIME, ...)
  * confidant / mission / counter ids seen in conditions
  * the unresolved groups from tools/condition_infer.py

Nothing here is used at runtime by the reader; the report is the evidence
behind docs/CONDITIONS.md. Run:

    python tools/analyze_conditions.py
    python tools/analyze_conditions.py --write-report   # _staging/condition_report.json
"""

import os
import re
import sys
import json
import argparse
import collections

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import condition_infer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FLOW = os.path.join(ROOT, '_staging', 'flow')
READER = os.path.join(ROOT, 'reader', 'data')
CATS = ['main', 'script', 'confidant', 'daily', 'battle', 'facility', 'mypalace']
IF_RE = re.compile(r'^\s*(?:else\s+)?if\s*\((.*)\)\s*$')
FN_RE = re.compile(r'\b([A-Z_][A-Z0-9_]*)\s*\(')
BIT_FN_RE = re.compile(r'BIT_(ON|OFF|CHK)\s*\(')
BIT_CTX_FNS = ['CMM_GET_LV', 'CMM_EXIST', 'CMM_OPEN', 'CMM_SET_LV', 'MISSION_GET_STATE',
               'MISSION_SET_STATE', 'CHAT_CHECK_SWITCH', 'CHAT_CHECK_READ',
               'AWARD_REQUEST', 'TROPHY_REQUEST']
CTX_RE = re.compile(r'\b(' + '|'.join(BIT_CTX_FNS) + r')\s*\(')


def parse_bit_arg(arg):
    a = arg.strip()
    m = re.match(r'^\(\s*(0x[0-9a-fA-F]+|\d+)\s*\+\s*(0x[0-9a-fA-F]+|\d+)\s*\)$', a)
    if m:
        return int(m.group(1), 0), int(m.group(2), 0), 'bank'
    m = re.match(r'^\(\s*(0x[0-9a-fA-F]+|\d+)\s*\+\s*(0x[0-9a-fA-F]+|\d+)\s*\+\s*\(', a)
    if m:
        return int(m.group(1), 0), int(m.group(2), 0), 'bank_expr'
    m = re.match(r'^(0x[0-9a-fA-F]+|\d+)$', a)
    if m:
        return int(m.group(1), 0), None, 'direct'
    return None


def _iter_flows():
    for dp, _, fns in os.walk(FLOW):
        for fn in sorted(fns):
            if fn.endswith('.flow'):
                fp = os.path.join(dp, fn)
                yield fp, os.path.relpath(fp, FLOW).replace('\\', '/')


def _timeline_stats():
    alts = []
    branches = 0
    dyn_total = 0
    for c in CATS:
        p = os.path.join(READER, 'timeline', c + '.json')
        if not os.path.exists(p):
            continue
        data = json.load(open(p, encoding='utf-8'))
        for sid, tl in data.items():
            dyn = tl.get('dyn') or []
            dyn_total += len(dyn)
            for d in dyn:
                alts.extend((d or '').split(' / '))
            stack = list(tl.get('seq') or [])
            while stack:
                node = stack.pop()
                if isinstance(node, list):
                    stack.extend(node)
                elif isinstance(node, dict) and node.get('branches'):
                    branches += 1
                    alts.extend((node.get('cond') or '').split(' / '))
                    for br in node['branches']:
                        stack.append(br)
    uniq = list(dict.fromkeys(alts))
    terms = condition_infer.summarize_terms(uniq)
    fns = collections.Counter()
    for alt in uniq:
        for m in FN_RE.finditer(alt):
            fns[m.group(1)] += 1
    cat = collections.Counter(); conf = collections.Counter()
    for info in terms.values():
        cat[info['category']] += 1
        conf[info['confidence']] += 1
    return {
        'branchNodes': branches,
        'dynEntries': dyn_total,
        'alternatives': len(alts),
        'uniqueAlternatives': len(uniq),
        'withHints': len(terms),
        'hintCoveragePct': round(100.0 * len(terms) / max(1, len(uniq)), 1),
        'hintCategories': dict(cat),
        'hintConfidence': dict(conf),
        'functions': [{'name': k, 'count': v} for k, v in fns.most_common()],
    }


def _flow_stats():
    cond_lines = 0
    fns = collections.Counter()
    fn_example = {}
    bit_total = bit_bank = bit_direct = bit_dynamic = 0
    bank_count = collections.Counter()
    bank_kinds = collections.defaultdict(collections.Counter)
    bank_offsets = collections.defaultdict(list)
    bank_files = collections.defaultdict(collections.Counter)
    bank_ctx = collections.defaultdict(collections.Counter)
    direct_bits = collections.Counter()
    # date/time argument distributions
    args_range = collections.Counter(); args_day = collections.Counter()
    args_time = collections.Counter(); args_tbl = collections.Counter()
    args_yasumi = collections.Counter()
    cmm_ids = collections.Counter(); mission_states = collections.Counter()
    mission_ids = collections.Counter(); time_values = collections.Counter()
    cmm_by_file = collections.defaultdict(collections.Counter)

    def args_of(cond, fn):
        out = []
        for m in re.finditer(r'\b' + re.escape(fn) + r'\s*\(([^()]*)\)', cond):
            out.append([x.strip() for x in m.group(1).split(',')])
        return out

    for fp, rel in _iter_flows():
        txt = open(fp, encoding='utf-8', errors='replace').read()
        lines = txt.split('\n')
        for i, line in enumerate(lines):
            m = IF_RE.match(line)
            if m:
                cond = m.group(1)
                cond_lines += 1
                for fm in FN_RE.finditer(cond):
                    name = fm.group(1)
                    fns[name] += 1
                    if name not in fn_example:
                        fn_example[name] = cond[:140]
                for a in args_of(cond, 'CHK_DAYS_STARTEND'):
                    args_range[','.join(a)] += 1
                for a in args_of(cond, 'CHK_DAYS'):
                    args_day[','.join(a)] += 1
                for a in args_of(cond, 'GET_TIME'):
                    args_time['(' + ','.join(a) + ')'] += 1
                for a in args_of(cond, 'TBL_365_VALUE'):
                    args_tbl[','.join(a)] += 1
                for a in args_of(cond, 'GET_YASUMI_SET_DAYS'):
                    args_yasumi[','.join(a)] += 1
                for mm in re.finditer(r'GET_TIME\(\)\s*==\s*(\d+)', cond):
                    time_values[mm.group(1)] += 1
                for mm in re.finditer(r'CMM_GET_LV\(\s*(\d+)\s*\)', cond):
                    cmm_ids[int(mm.group(1))] += 1
                    cmm_by_file[rel][int(mm.group(1))] += 1
                for mm in re.finditer(r'MISSION_GET_STATE\(\s*(\d+)\s*\)\s*(?:==|!=|>=|<=|>|<)\s*(\d+)', cond):
                    mission_ids[int(mm.group(1))] += 1
                    mission_states[int(mm.group(2))] += 1
            for bm in BIT_FN_RE.finditer(line):
                bit_total += 1
                kind = bm.group(1)
                start = bm.end() - 1
                depth = 0; j = start; arg = ''
                while j < len(line):
                    ch = line[j]
                    if ch == '(':
                        depth += 1
                        if depth > 1: arg += ch
                    elif ch == ')':
                        depth -= 1
                        if depth == 0: break
                        arg += ch
                    else:
                        if depth >= 1: arg += ch
                    j += 1
                p = parse_bit_arg(arg)
                if not p:
                    bit_dynamic += 1; continue
                base, off, form = p
                if form == 'direct':
                    bit_direct += 1
                    direct_bits[base] += 1
                    continue
                bit_bank += 1
                bank_count[base] += 1
                bank_kinds[base][kind] += 1
                if off is not None:
                    bank_offsets[base].append(off)
                bank_files[base][rel.split('/')[0] + '/' + (rel.split('/')[1] if '/' in rel else '')] += 1
                ctx = '\n'.join(lines[max(0, i - 12):i + 13])
                for cm in CTX_RE.finditer(ctx):
                    bank_ctx[base][cm.group(1)] += 1

    banks = []
    for base in sorted(bank_count, key=lambda b: -bank_count[b]):
        offs = bank_offsets.get(base) or []
        info = condition_infer.FLAG_BANKS.get(base)
        banks.append({
            'base': base,
            'hex': '0x%08X' % base,
            'count': bank_count[base],
            'kinds': dict(bank_kinds[base]),
            'offsetMin': min(offs) if offs else None,
            'offsetMax': max(offs) if offs else None,
            'offsets': len(set(offs)),
            'topFiles': dict(bank_files[base].most_common(6)),
            'nearbyFunctions': dict(bank_ctx[base].most_common(8)),
            'knownBank': (info or {}).get('name'),
            'confidence': (info or {}).get('confidence'),
        })
    return {
        'conditionLines': cond_lines,
        'functionKinds': len(fns),
        'functions': [{'name': k, 'count': v, 'example': fn_example.get(k, '')}
                      for k, v in fns.most_common()],
        'bit': {
            'total': bit_total,
            'bankForm': bit_bank,
            'directBit': bit_direct,
            'dynamic': bit_dynamic,
            'banks': banks,
            'topDirectBits': [{'bit': b, 'count': c} for b, c in direct_bits.most_common(12)],
        },
        'dates': {
            'chkDaysStartEnd': {'distinct': len(args_range),
                                'top': [{'args': k, 'count': v} for k, v in args_range.most_common(20)]},
            'chkDays': {'distinct': len(args_day),
                        'top': [{'args': k, 'count': v} for k, v in args_day.most_common(15)]},
            'getTimeConditions': dict(sorted(time_values.items(), key=lambda kv: int(kv[0]))),
            'tbl365': [{'arg': k, 'count': v} for k, v in args_tbl.most_common(10)],
            'yasumi': [{'args': k, 'count': v} for k, v in args_yasumi.most_common(8)],
        },
        'confidantIds': [{'id': k, 'count': v, 'name': condition_infer.CONFIDANT_IDS.get(k)}
                         for k, v in sorted(cmm_ids.items())],
        'mission': {
            'topIds': [{'id': k, 'count': v} for k, v in mission_ids.most_common(15)],
            'comparedStates': [{'state': k, 'count': v} for k, v in mission_states.most_common(10)],
        },
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--write-report', action='store_true',
                    help='write _staging/condition_report.json')
    args = ap.parse_args()
    tl = _timeline_stats()
    fl = _flow_stats() if os.path.isdir(FLOW) else None
    d = condition_infer.explain()
    print('== timeline ==')
    print('branch nodes: %d, dyn entries: %d' % (tl['branchNodes'], tl['dynEntries']))
    print('condition alternatives: %d, unique: %d, with readable hints: %d (%.1f%%)' % (
        tl['alternatives'], tl['uniqueAlternatives'], tl['withHints'], tl['hintCoveragePct']))
    print('hint categories:', tl['hintCategories'])
    print('hint confidence:', tl['hintConfidence'])
    if fl:
        print('\n== flow conditions ==')
        print('condition lines: %d, distinct functions: %d' % (fl['conditionLines'], fl['functionKinds']))
        print('top functions: ' + ', '.join('%s×%d' % (f['name'], f['count']) for f in fl['functions'][:18]))
        b = fl['bit']
        print('\nBIT calls: total %d = bank form %d + direct bit %d + dynamic %d' % (
            b['total'], b['bankForm'], b['directBit'], b['dynamic']))
        for bank in b['banks'][:8]:
            if bank['count'] < 10:
                continue
            print('  %s  n=%d  kinds=%s  offsets=%s..%s (%d distinct)  approx=%s' % (
                bank['hex'], bank['count'], bank['kinds'], bank['offsetMin'], bank['offsetMax'],
                bank['offsets'], bank['knownBank']))
        print('\ndate/time:')
        print('  CHK_DAYS_STARTEND distinct=%d top=%s' % (
            fl['dates']['chkDaysStartEnd']['distinct'],
            ', '.join(x['args'] for x in fl['dates']['chkDaysStartEnd']['top'][:8])))
        print('  CHK_DAYS distinct=%d top=%s' % (
            fl['dates']['chkDays']['distinct'],
            ', '.join(x['args'] for x in fl['dates']['chkDays']['top'][:8])))
        print('  GET_TIME conditions: %s' % fl['dates']['getTimeConditions'])
        print('  TBL_365_VALUE args: %s' % fl['dates']['tbl365'])
        print('  GET_YASUMI args: %s' % fl['dates']['yasumi'])
        print('\nCMM literal ids in conditions: %s' % (
            ', '.join('%d%s×%d' % (c['id'], ('(' + c['name'] + ')') if c['name'] else '', c['count'])
                      for c in fl['confidantIds'])))
        print('MISSION states compared: %s' % fl['mission']['comparedStates'])
    print('\n== unresolved groups ==')
    for u in d['unresolved']:
        print('  - ' + u['title'])
    if args.write_report:
        out = os.path.join(ROOT, '_staging', 'condition_report.json')
        os.makedirs(os.path.dirname(out), exist_ok=True)
        json.dump({'timeline': tl, 'flow': fl, 'dictionary': d},
                  open(out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        print('\nwrote', out)


if __name__ == '__main__':
    main()
