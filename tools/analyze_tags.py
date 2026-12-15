#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Audit the tag inference rules against the reader corpus.

Usage:
  python tools/analyze_tags.py                  # summary
  python tools/analyze_tags.py --fallbacks      # unresolved [var N] grouped by message
  python tools/analyze_tags.py --label 金额     # sample every label group
  python tools/analyze_tags.py --write-report   # write _staging/tag_inference.json

The report is a per-occurrence audit trail: raw tag, inferred label, rule id,
confidence, and the surrounding dialog text.
"""

import os
import sys
import json
import argparse
import collections

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import tag_infer  # noqa: E402


def load_scenes():
    scenes = {}
    sdir = os.path.join(ROOT, 'reader', 'data', 'scenes')
    for fn in sorted(os.listdir(sdir)):
        if not fn.endswith('.json'):
            continue
        with open(os.path.join(sdir, fn), encoding='utf-8') as fh:
            for sid, sc in json.load(fh).items():
                scenes[sid] = sc
    return scenes


def iter_occurrences(scenes):
    for sid in sorted(scenes):
        sc = scenes[sid]
        for d in sc.get('dlg', []):
            text = d.get('t', '')
            if '[var ' not in text and '[' not in text:
                continue
            res = tag_infer.infer_dialog(text, d.get('i', ''), d.get('f', ''),
                                         d.get('s'), d.get('k'))
            for o in res['occurrences']:
                yield sid, d, o
            for h in res['hidden']:
                yield sid, d, {'tag': h['tag'], 'raw': h['raw'], 'label': h['reason'],
                               'rule': 'hidden', 'confidence': 'high',
                               'fallback': False, 'hidden': True}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--fallbacks', action='store_true')
    ap.add_argument('--label', default=None)
    ap.add_argument('--write-report', action='store_true')
    args = ap.parse_args()

    scenes = load_scenes()
    occs = list(iter_occurrences(scenes))
    var_occs = [(sid, d, o) for sid, d, o in occs if o['tag'] == 'var']

    if args.label:
        want = args.label
        rows = [(sid, d, o) for sid, d, o in var_occs
                if o['label'] == want or o['rule'] == want]
        print('label/rule =', want, 'count =', len(rows))
        for sid, d, o in rows[:60]:
            line = d.get('t', '').replace('\n', ' / ')
            print('  [{}] {} :: {}'.format(sid, d.get('i'), line[:160]))
        return 0

    if args.fallbacks:
        groups = collections.defaultdict(list)
        for sid, d, o in var_occs:
            if o['fallback']:
                groups[(d.get('f', ''), d.get('i', ''))].append((sid, d, o))
        print('fallback occurrences:', sum(len(v) for v in groups.values()),
              'in', len(groups), 'message groups')
        for (f, name), rows in sorted(groups.items(), key=lambda kv: -len(kv[1])):
            sid, d, o = rows[0]
            text = d.get('t', '').replace('\n', ' / ')
            print('{:4} [{}] {} ({}) :: {}'.format(
                len(rows), sid, name, f, text[:180]))
        return 0

    if args.write_report:
        report = {
            'source': 'tag_infer.py',
            'stats': {},
            'by_tag': {},
            'by_label': {},
            'rules': {},
            'confidence': {},
            'occurrences': [],
        }
        for sid, d, o in occs:
            report['by_tag'][o['tag']] = report['by_tag'].get(o['tag'], 0) + 1
            if o['tag'] == 'var':
                report['by_label'][o['label']] = report['by_label'].get(o['label'], 0) + 1
                report['rules'][o['rule']] = report['rules'].get(o['rule'], 0) + 1
                report['confidence'][o['confidence']] = report['confidence'].get(o['confidence'], 0) + 1
            report['occurrences'].append({
                'scene': sid, 'msg': d.get('i'), 'src': d.get('f'),
                'raw': o['raw'], 'tag': o['tag'], 'label': o.get('label'),
                'rule': o.get('rule'), 'confidence': o.get('confidence'),
                'fallback': o.get('fallback', False),
                'hidden': o.get('hidden', False),
                'text': d.get('t', ''),
            })
        report['stats'] = {
            'var_total': len(var_occs),
            'var_inferred': len([1 for _, _, o in var_occs if not o['fallback']]),
            'var_fallback': len([1 for _, _, o in var_occs if o['fallback']]),
        }
        out = os.path.join(ROOT, '_staging', 'tag_inference.json')
        with open(out, 'w', encoding='utf-8') as fh:
            json.dump(report, fh, ensure_ascii=False, indent=1)
        print('wrote', out, 'occurrences:', len(report['occurrences']))
        return 0

    # default summary
    kinds = collections.Counter(o['tag'] for _, _, o in occs)
    labels = collections.Counter(o['label'] for _, _, o in var_occs)
    rules = collections.Counter(o['rule'] for _, _, o in var_occs)
    print('tag occurrences:', dict(kinds))
    print('var total: {}  inferred: {}  fallback: {}'.format(
        len(var_occs),
        len([1 for _, _, o in var_occs if not o['fallback']]),
        len([1 for _, _, o in var_occs if o['fallback']])))
    print('labels:', dict(labels.most_common()))
    print('rules:', dict(rules.most_common()))
    return 0


if __name__ == '__main__':
    sys.exit(main())
