#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Build the data for the reader's "能力条件" tab and the readable condition hints.

Inputs:
  reader/data/index.json + scenes/*.json + timeline/*.json
  _staging/flow/**/*.flow           (only needed to extract flow stat gates;
                                     without it the hint entries still build)
  _staging/decompiled/**/*.msg.h    (maps MSG(n) indexes to message names)

Outputs:
  reader/data/conditions.json       entries for the tab (hints + flow gates)
  reader/data/condition-terms.json  raw condition alternative -> readable hint

The hint entries come from message text containing [stLvLabel N L]: the game
itself says "需要等级2左右的勇气". The flow entries come from GET_PC_PARAM_LV
checks in .flow; we map the gated branch's MSG calls back to the scene's
dialogs so every entry can jump to a real context. See docs/CONDITIONS.md.

Run from the project root:
    python tools/build_conditions.py
"""

import os
import re
import sys
import json
import collections

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tag_infer
import condition_infer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
READER = os.path.join(ROOT, 'reader', 'data')
FLOW = os.path.join(ROOT, '_staging', 'flow')
DECOMP = os.path.join(ROOT, '_staging', 'decompiled')
CATS = ['main', 'script', 'confidant', 'daily', 'battle', 'facility', 'mypalace']
STAT_ORDER = ['知识', '魅力', '灵巧', '勇气', '体贴']
STAT_INDEX = {s: i for i, s in enumerate(STAT_ORDER)}
STAT_RE = re.compile(r'\[stLvLabel\s+([0-4])\s+(\d+)\]')
STAT_ANY_RE = re.compile(r'\[st(?:Icon|Label)\s+([0-4])\]')
MSG_CALL_RE = re.compile(r'\b(MSG(?:_MIND|_TUTORIAL|_DEVIL)?)\s*\(\s*(\d+)\s*,')
MSGH_RE = re.compile(r'const\s+int\s+([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(\d+)\s*;')
IF_RE = re.compile(r'^\s*(?:else\s+)?if\s*\((.*)\)\s*$')
STAT_PRED_RE = re.compile(r'GET_PC_PARAM_LV\(\s*1\s*,\s*([0-4])\s*\)\s*(>=|<=|==|!=|>|<)\s*(\d+)')
MARK_RE = re.compile(r'\u27e6([^|\u27e7]+)\|[^\u27e7]*\u27e7')


def norm(p):
    return (p or '').replace('\\', '/').casefold()


def clean_text(d):
    t = d.get('c', d.get('t', '')) or ''
    t = MARK_RE.sub(lambda m: m.group(1), t)
    return t


def short_text(text, limit=260):
    t = re.sub(r'\s+', ' ', (text or '')).strip()
    if len(t) > limit:
        t = t[:limit - 1] + '…'
    return t


def scene_title(meta):
    return ' · '.join(x for x in [meta.get('c'), meta.get('chl'), meta.get('l')] if x) if False else \
        ' · '.join(x for x in [meta.get('catLabel'), meta.get('chl'), meta.get('l')] if x)


def load_world():
    index = json.load(open(os.path.join(READER, 'index.json'), encoding='utf-8'))
    scenes = {}
    src_to_scenes = collections.defaultdict(list)
    for c in CATS:
        p = os.path.join(READER, 'scenes', c + '.json')
        if not os.path.exists(p):
            continue
        payload = json.load(open(p, encoding='utf-8'))
        for sid, sc in payload.items():
            scenes[sid] = sc
    metas = {}
    cat_labels = {c['id']: c['label'] for c in index.get('categories', [])}
    for m in index.get('scenes', []):
        m = dict(m)
        m['catLabel'] = cat_labels.get(m.get('c'), m.get('c', ''))
        metas[m['id']] = m
    for sid, sc in scenes.items():
        srcs = sc.get('src') or []
        if isinstance(srcs, str):
            srcs = [srcs]
        for s in srcs:
            src_to_scenes[norm(s)].append(sid)
    return index, scenes, metas, src_to_scenes


def load_msgh(rel):
    p = os.path.join(DECOMP, rel + '.msg.h')
    if not os.path.exists(p):
        return {}
    out = {}
    try:
        txt = open(p, encoding='utf-8', errors='replace').read()
    except Exception:
        return {}
    for m in MSGH_RE.finditer(txt):
        out[int(m.group(2))] = m.group(1)
    return out


def find_block(lines, cond_idx):
    """Return (open_idx, close_idx) of the block that follows an if line."""
    i = cond_idx
    while i < len(lines) and i < cond_idx + 4:
        if '{' in lines[i]:
            break
        i += 1
    if i >= len(lines) or '{' not in lines[i]:
        return None
    depth = 0
    started = False
    for j in range(i, len(lines)):
        for ch in lines[j]:
            if ch == '{':
                depth += 1; started = True
            elif ch == '}':
                depth -= 1
                if started and depth == 0:
                    return (i, j)
        # a comment could contain braces; acceptable for these generated files
    return None


def find_else_block(lines, close_idx):
    j = close_idx + 1
    while j < len(lines) and (not lines[j].strip() or lines[j].strip().startswith('//')):
        j += 1
    if j >= len(lines):
        return None
    s = lines[j].strip()
    if not s.startswith('else'):
        return None
    if s.startswith('else if'):
        return None
    return find_block(lines, j)


def block_msgs(lines, block, msgh):
    if not block:
        return []
    a, b = block
    out = []
    seen = set()
    for ln in lines[a:b + 1]:
        for m in MSG_CALL_RE.finditer(ln):
            idx = int(m.group(2))
            name = msgh.get(idx)
            if name and name not in seen:
                seen.add(name)
                out.append(name)
    return out


def main():
    os.makedirs(READER, exist_ok=True)
    index, scenes, metas, src_to_scenes = load_world()
    meta_by_id = metas

    # index dialogs by (message name, source) and by message name
    msg_dialog = collections.defaultdict(list)   # (name, norm(src)) -> [(sid, idx)]
    name_dialog = collections.defaultdict(list)  # name -> [(sid, idx)]
    for sid, sc in scenes.items():
        for i, d in enumerate(sc.get('dlg') or []):
            name = d.get('i')
            if not name:
                continue
            name_dialog[name].append((sid, i))
            msg_dialog[(name, norm(d.get('f')))].append((sid, i))

    def dialogs_for(name, flow_rel):
        return msg_dialog.get((name, norm(flow_rel))) or name_dialog.get(name) or []

    def make_snippet(sid, i):
        d = scenes[sid]['dlg'][i]
        return {'msg': d.get('i'), 'src': d.get('f'), 'text': short_text(clean_text(d))}

    def make_target(sid, i):
        d = scenes[sid]['dlg'][i]
        return {'scene': sid, 'msg': d.get('i'), 'src': d.get('f')}

    def make_scene(sid):
        m = meta_by_id.get(sid)
        if not m:
            return sid, sid
        return sid, ' · '.join(x for x in [m.get('catLabel'), m.get('chl'), m.get('l')] if x)

    # ---- text hints (messages with [stLvLabel N L]) ------------------------
    hint_entries = []
    hint_lookup = collections.defaultdict(list)  # (stat, level) -> [(sid, idx)]
    for sid, sc in scenes.items():
        for i, d in enumerate(sc.get('dlg') or []):
            raw_tags = STAT_RE.findall(d.get('t') or '')
            if not raw_tags:
                continue
            stats = []
            seen = set()
            for s_idx, lv in raw_tags:
                nm = tag_infer.STAT_NAMES.get(int(s_idx))
                lv = int(lv)
                if not nm or (nm, lv) in seen:
                    continue
                seen.add((nm, lv))
                stats.append({'name': nm, 'op': '>=', 'level': lv})
                hint_lookup[(nm, lv)].append((sid, i))
            if not stats:
                continue
            eid = 'hint|%s|%d' % (sid, i)
            sid2, title = make_scene(sid)
            raw = ' '.join('[stLvLabel %s %s]' % (k, v) for k, v in raw_tags)
            snippet = make_snippet(sid, i)
            hint_entries.append({
                'id': eid,
                'kind': 'hint',
                'stats': stats,
                'statNames': [s['name'] for s in stats],
                'primaryStat': stats[0]['name'],
                'summary': '、'.join('%s ≥ %d' % (s['name'], s['level']) for s in stats),
                'raw': raw,
                'scene': sid,
                'sceneTitle': title,
                'snippets': [snippet],
                'target': make_target(sid, i),
                'flow': None,
            })

    # ---- flow gates (GET_PC_PARAM_LV) --------------------------------------
    flow_entries = []
    mapped_occ = 0
    mapped_files = 0
    unmapped_files = 0
    unmapped_list = []
    condition_lines = 0
    if os.path.isdir(FLOW):
        for dp, _, fns in os.walk(FLOW):
            for fn in sorted(fns):
                if not fn.endswith('.flow'):
                    continue
                fp = os.path.join(dp, fn)
                rel_full = os.path.relpath(fp, FLOW).replace('\\', '/')
                if not rel_full.endswith('.flow'):
                    continue
                rel = rel_full[:-5]
                try:
                    txt = open(fp, encoding='utf-8', errors='replace').read()
                except Exception:
                    continue
                if 'GET_PC_PARAM_LV' not in txt:
                    continue
                candidates = src_to_scenes.get(norm(rel)) or []
                if not candidates:
                    unmapped_files += 1
                    unmapped_list.append(rel)
                    continue
                mapped_files += 1
                lines = txt.split('\n')
                msgh = load_msgh(rel)
                for li, line in enumerate(lines):
                    m = IF_RE.match(line)
                    if not m:
                        continue
                    cond = m.group(1)
                    preds = list(STAT_PRED_RE.finditer(cond))
                    if not preds:
                        continue
                    mapped_occ += len(preds)
                    condition_lines += 1
                    stats = []
                    for pm in preds:
                        nm = tag_infer.STAT_NAMES.get(int(pm.group(1)))
                        if not nm:
                            continue
                        item = {'name': nm, 'op': pm.group(2), 'level': int(pm.group(3))}
                        if item not in stats:
                            stats.append(item)
                    if not stats:
                        continue
                    block = find_block(lines, li)
                    else_block = find_else_block(lines, block[1]) if block else None
                    then_msgs = block_msgs(lines, block, msgh)
                    else_msgs = block_msgs(lines, else_block, msgh)
                    # Where the gate's visible content lives:
                    #   * conditions with a then-block message -> then block
                    #   * conditions whose then-block has no message, but the
                    #     else-block does -> else block (the hint line)
                    #   * otherwise fall back to a matching [stLvLabel] hint in
                    #     the scene, then to the first dialog of the scene
                    chosen = then_msgs or else_msgs
                    target = None
                    snippets = []
                    source = 'fallback'
                    for name in chosen[:4]:
                        got = dialogs_for(name, rel)
                        if got:
                            # prefer a scene with the exact message/source pair
                            sid, di = got[0]
                            target = (sid, di)
                            break
                    if target:
                        source = 'then' if then_msgs else 'else'
                        # collect snippets from messages that resolve in the same scene
                        for name in chosen[:4]:
                            got = [(s, i) for (s, i) in dialogs_for(name, rel) if s == target[0]]
                            if got:
                                snippets.append(make_snippet(got[0][0], got[0][1]))
                        sid0 = target[0]
                        target_obj = make_target(target[0], target[1])
                        # if the first chosen message didn't resolve in the chosen scene,
                        # the loop above still finds a message in that scene; fall through
                        if not snippets:
                            snippets = [make_snippet(target[0], target[1])]
                    else:
                        # fallback 1: a matching [stLvLabel] hint dialog
                        for st in stats:
                            for (hsid, hi) in hint_lookup.get((st['name'], st['level']), []):
                                if hsid in candidates:
                                    target = (hsid, hi)
                                    break
                            if target:
                                break
                        if target:
                            source = 'hint'
                            sid0 = target[0]
                            target_obj = make_target(target[0], target[1])
                            snippets = [make_snippet(target[0], target[1])]
                        else:
                            # fallback 2: first dialog of the first candidate scene
                            sid0 = None
                            for csid in candidates:
                                dlg = scenes[csid].get('dlg') or []
                                for di, d in enumerate(dlg):
                                    if d.get('i'):
                                        target = (csid, di)
                                        break
                                if target:
                                    break
                            if not target:
                                continue
                            sid0 = target[0]
                            target_obj = make_target(target[0], target[1])
                            # Do not present the first dialog as if it were the
                            # gated content: this gate only clears a bit / returns
                            # early. The scene itself is the context to open.
                            snippets = []
                    sid2, title = make_scene(sid0)
                    stat_names = []
                    for st in stats:
                        if st['name'] not in stat_names:
                            stat_names.append(st['name'])
                    res = condition_infer.summarize_condition(cond)
                    eid = 'flow|%s|%d' % (rel, li + 1)
                    flow_entries.append({
                        'id': eid,
                        'kind': 'flow',
                        'stats': stats,
                        'statNames': stat_names,
                        'primaryStat': stats[0]['name'],
                        'summary': res['summary'],
                        'raw': cond,
                        'scene': sid0,
                        'sceneTitle': title,
                        'snippets': snippets,
                        'source': source,
                        'target': target_obj,
                        'flow': {'path': rel + '.flow', 'line': li + 1},
                    })

    # ---- sort + stats ------------------------------------------------------
    def sort_key(e):
        p = e['primaryStat']
        lv = e['stats'][0]['level'] if e['stats'] else 0
        return (STAT_INDEX.get(p, 9), 0 if e['kind'] == 'hint' else 1,
                -lv, e['sceneTitle'], e.get('flow', {}).get('line', 0) if e.get('flow') else 0, e['id'])

    hint_entries.sort(key=sort_key)
    flow_entries.sort(key=sort_key)
    entries = hint_entries + flow_entries

    by_stat = collections.Counter()
    for e in entries:
        for s in e.get('statNames') or [e['primaryStat']]:
            by_stat[s] += 1
    by_stat_kind = collections.defaultdict(collections.Counter)
    for e in entries:
        for s in e.get('statNames') or [e['primaryStat']]:
            by_stat_kind[s][e['kind']] += 1

    # ---- condition terms (for readable hints on raw conditions) -----------
    alts = list(condition_infer._iter_timeline_alts())
    uniq = list(dict.fromkeys(alts))
    terms = condition_infer.summarize_terms(uniq)
    cat = collections.Counter(); conf = collections.Counter(); rule = collections.Counter()
    for raw in uniq:
        for h in condition_infer.summarize_condition(raw)['hints']:
            rule[h['rule']] += 1
    for info in terms.values():
        cat[info['category']] += 1
        conf[info['confidence']] += 1

    data = {
        'generated': 'tools/build_conditions.py',
        'statsOrder': STAT_ORDER,
        'stats': {
            'hintEntries': len(hint_entries),
            'flowEntries': len(flow_entries),
            'totalEntries': len(entries),
            'flowConditionLines': condition_lines,
            'flowPredicates': mapped_occ,
            'flowFiles': mapped_files,
            'flowScenes': len({e['scene'] for e in flow_entries}),
            'flowUnmappedFiles': unmapped_files,
            'flowFallbackEntries': sum(1 for e in flow_entries if e.get('source') == 'fallback'),
            'flowBlockEntries': sum(1 for e in flow_entries if e.get('source') in ('then', 'else')),
            'flowHintEntries': sum(1 for e in flow_entries if e.get('source') == 'hint'),
            'byStat': {s: by_stat.get(s, 0) for s in STAT_ORDER},
            'byStatKind': {s: dict(by_stat_kind.get(s, {})) for s in STAT_ORDER},
        },
        'entries': entries,
    }
    with open(os.path.join(READER, 'conditions.json'), 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, separators=(',', ':'))

    term_data = {
        'meta': {
            'generated': 'tools/build_conditions.py',
            'alternatives': len(alts),
            'uniqueAlternatives': len(uniq),
            'withHints': len(terms),
            'categories': dict(cat),
            'confidence': dict(conf),
            'rules': dict(rule),
        },
        'terms': terms,
    }
    with open(os.path.join(READER, 'condition-terms.json'), 'w', encoding='utf-8') as f:
        json.dump(term_data, f, ensure_ascii=False, separators=(',', ':'))

    print('hint entries:', len(hint_entries))
    print('flow entries:', len(flow_entries), 'from condition lines:', condition_lines,
          'predicates:', mapped_occ, 'scenes:', data['stats']['flowScenes'],
          'files:', mapped_files, 'unmapped files:', unmapped_files)
    print('by stat:', data['stats']['byStat'])
    print('entries total:', len(entries))
    print('condition terms:', len(terms), '/', len(uniq), 'unique alternatives')
    print('condition hint categories:', dict(cat))
    print('condition hint confidence:', dict(conf))
    if unmapped_list:
        print('unmapped flow files (not in reader scenes):', ', '.join(unmapped_list[:6]),
              ('...' if len(unmapped_list) > 6 else ''))


if __name__ == '__main__':
    main()
