// Unit tests for the reader's marker/variable rendering (no browser needed).
// Run: node tools/test_tag_render.js
'use strict';

const fs = require('fs');
const path = require('path');
const vm = require('vm');

const ROOT = path.join(__dirname, '..');
const HTML = fs.readFileSync(path.join(ROOT, 'reader', 'index.html'), 'utf8');

function grabFn(name){
  const re = new RegExp('^function ' + name + '\\([\\s\\S]*?^}', 'm');
  const m = HTML.match(re);
  if (!m) throw new Error('function not found: ' + name);
  return m[0];
}
function grabConst(name){
  const m = HTML.match(new RegExp('^const ' + name + ' = .*$', 'm'));
  if (!m) throw new Error('const not found: ' + name);
  return m[0];
}

function mkEl(tag, cls, text){
  const e = {
    tag, className: cls || '', textContent: text === undefined ? '' : text,
    children: [], dataset: {}, style: {},
    appendChild(c){ e.children.push(c); return c; },
  };
  return e;
}

let toasts = [];
let edits = [];
const sandbox = {
  el: mkEl,
  document: { createTextNode(v){ return { nodeType: 3, textContent: v }; } },
  S: { vars: {
    fName: { label: '主人公 姓', value: '' },
    lName: { label: '主人公 名', value: '来栖' },
    group: { label: '怪盗团 名', value: '' },
  } },
  editVarInline(chip, name){ edits.push(name); },
  toast(msg){ toasts.push(msg); },
  console,
};
sandbox.globalThis = sandbox;
vm.createContext(sandbox);
const src = [grabConst('VAR_TAG'), grabConst('TOKEN_RE'),
             grabFn('tokenize'), grabFn('plainOf'), grabFn('appendHighlighted'),
             grabFn('renderText')].join('\n\n');
vm.runInContext(src, sandbox);

let pass = 0, fail = 0;
function check(label, actual, expected){
  const ok = JSON.stringify(actual) === JSON.stringify(expected);
  if (ok){ pass++; console.log('  ok   ' + label); }
  else { fail++; console.log('  FAIL ' + label + '\n        got  ' + JSON.stringify(actual)
                                 + '\n        want ' + JSON.stringify(expected)); }
}
function texts(node, out){
  out = out || [];
  if (node == null) return out;
  if (typeof node === 'string'){ out.push(node); return out; }
  if (node.nodeType === 3){ out.push(node.textContent); return out; }
  if (node.textContent && !node.children.length) out.push(node.textContent);
  (node.children || []).forEach(c => texts(c, out));
  return out;
}

console.log('1) plainOf');
check('marker -> readable bracket text',
      sandbox.plainOf('是第⟦场次|var 1⟧战了！'), '是第〔场次〕战了！');
check('no marker -> unchanged', sandbox.plainOf('普通文本[fName]'), '普通文本[fName]');

console.log('2) runtime placeholder chips');
const host = mkEl('div');
sandbox.renderText(host, '是第⟦场次|var 1⟧战了！', null);
check('splits into text / chip / text',
      host.children.map(c => c.nodeType === 3 ? c.textContent : c.className),
      ['是第', 'rt', '战了！']);
const rt = host.children[1];
check('chip text is the inferred purpose', rt.textContent, '场次');
check('chip keeps the raw tag', rt.dataset.raw, 'var 1');
check('chip exposes inferred label', rt.dataset.label, '场次');
check('title shows raw + meaning',
      /\[var 1\]/.test(rt.title) && /场次/.test(rt.title), true);
rt.onclick({ stopPropagation(){} });
check('clicking a chip shows a toast', toasts.pop(), '[var 1] → 场次');

const fbHost = mkEl('div');
sandbox.renderText(fbHost, '⟦变量9|var 9⟧', null);
check('unresolved placeholder gets fallback style',
      fbHost.children[0].className, 'rt fallback');
check('fallback chip text', fbHost.children[0].textContent, '变量9');
check('fallback title mentions uncertainty',
      /未能确定/.test(fbHost.children[0].title), true);

console.log('3) named glossary variables stay editable');
const varHost = mkEl('div');
sandbox.renderText(varHost, '你好[fName]，[lName]！', null);
const chips = varHost.children.filter(c => c.className && c.className.startsWith('var'));
check('two named chips', chips.length, 2);
check('undefined shows [fName] with dashed undef style',
      [chips[0].textContent, chips[0].className, chips[0].dataset.var],
      ['[fName]', 'var undef', 'fName']);
check('defined shows the replacement value',
      [chips[1].textContent, chips[1].className],
      ['来栖', 'var']);
chips[0].onclick({ stopPropagation(){} });
check('clicking a named var opens inline edit', edits, ['fName']);

console.log('4) mixed text keeps order and search highlight works');
const mix = mkEl('div');
sandbox.renderText(mix, '『[group]』与⟦协助人|var 7⟧的关系', null);
check('mixed parts in order',
      mix.children.map(c => c.nodeType === 3 ? c.textContent : (c.className + ':' + c.textContent)),
      ['『', 'var undef:[group]', '』与', 'rt:协助人', '的关系']);
const hl = mkEl('div');
sandbox.renderText(hl, '找到金额了', /金额/g);
check('literal highlight wraps match in <mark>',
      hl.children.map(c => c.tag === 'mark' ? 'mark:' + c.textContent : c.textContent),
      ['找到', 'mark:金额', '了']);

console.log('\n' + pass + ' passed, ' + fail + ' failed');
process.exit(fail ? 1 : 0);
