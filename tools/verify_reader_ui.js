// Real-browser verification of the P5R script reader (no Playwright needed).
// Starts a tiny static server, launches headless Chrome/Edge over CDP, drives
// the page and writes screenshots to _staging/screenshots/.
// Run: node tools/verify_reader_ui.js
'use strict';

const fs = require('fs');
const path = require('path');
const http = require('http');
const net = require('net');
const os = require('os');
const { spawn } = require('child_process');

const ROOT = path.join(__dirname, '..');
const READER = path.join(ROOT, 'reader');
const SHOTS = path.join(ROOT, '_staging', 'screenshots');

let pass = 0, fail = 0;
const problems = [];
function check(label, actual, expected){
  const ok = JSON.stringify(actual) === JSON.stringify(expected);
  if(ok){ pass++; console.log('  ok   ' + label); }
  else { fail++; console.log('  FAIL ' + label + '\n        got  ' + JSON.stringify(actual)
                                 + '\n        want ' + JSON.stringify(expected)); }
  return ok;
}
function checkTrue(label, cond, detail){
  return check(label, !!cond, true) || (detail ? (console.log('        ' + detail), false) : false);
}
const sleep = ms => new Promise(r => setTimeout(r, ms));

function freePort(){
  return new Promise((resolve, reject) => {
    const s = net.createServer();
    s.unref();
    s.on('error', reject);
    s.listen(0, '127.0.0.1', () => { const p = s.address().port; s.close(() => resolve(p)); });
  });
}

const MIME = { '.html': 'text/html; charset=utf-8', '.json': 'application/json; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8', '.png': 'image/png', '.css': 'text/css' };

function startServer(){
  return new Promise((resolve, reject) => {
    const server = http.createServer((req, res) => {
      try {
        const u = new URL(req.url, 'http://127.0.0.1');
        let rel = decodeURIComponent(u.pathname);
        if(rel === '/') rel = '/index.html';
        if(rel === '/favicon.ico'){ res.writeHead(204); res.end(); return; }
        const file = path.normalize(path.join(READER, rel));
        if(!file.startsWith(READER)){ res.writeHead(403); res.end('forbidden'); return; }
        if(!fs.existsSync(file) || fs.statSync(file).isDirectory()){ res.writeHead(404); res.end('not found'); return; }
        const st = fs.statSync(file);
        res.writeHead(200, { 'Content-Type': MIME[path.extname(file).toLowerCase()] || 'application/octet-stream',
                             'Content-Length': st.size, 'Cache-Control': 'no-store' });
        fs.createReadStream(file).pipe(res);
      } catch(e){ res.writeHead(500); res.end(String(e)); }
    });
    server.on('error', reject);
    server.listen(0, '127.0.0.1', () => resolve({ server, port: server.address().port }));
  });
}

function findChrome(){
  const cands = [
    'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe',
    'C:\\Program Files (x86)\\Google\\Chrome\\Application\\chrome.exe',
    'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe',
    'C:\\Program Files\\Microsoft\\Edge\\Application\\msedge.exe',
  ];
  for(const c of cands) if(fs.existsSync(c)) return c;
  throw new Error('Chrome/Edge not found');
}

async function waitJson(url, timeoutMs){
  const t0 = Date.now();
  for(;;){
    try{
      const r = await fetch(url);
      if(r.ok) return await r.json();
    }catch(e){}
    if(Date.now() - t0 > timeoutMs) throw new Error('timeout waiting for ' + url);
    await sleep(120);
  }
}

class CDP {
  constructor(ws){
    this.ws = ws; this.seq = 0; this.pending = new Map(); this.events = [];
    ws.addEventListener('message', ev => {
      let m; try { m = JSON.parse(ev.data); } catch(e){ return; }
      if(m.id && this.pending.has(m.id)){
        const p = this.pending.get(m.id); this.pending.delete(m.id);
        if(m.error) p.reject(new Error(m.error.message || JSON.stringify(m.error)));
        else p.resolve(m.result);
      } else if(m.method){ this.events.push(m); }
    });
  }
  send(method, params){
    return new Promise((resolve, reject) => {
      const id = ++this.seq;
      this.pending.set(id, { resolve, reject });
      this.ws.send(JSON.stringify({ id, method, params: params || {} }));
    });
  }
}

async function main(){
  fs.mkdirSync(SHOTS, { recursive: true });
  const { server, port } = await startServer();
  const url = 'http://127.0.0.1:' + port + '/';
  console.log('static server:', url);
  const dbgPort = await freePort();
  const profile = fs.mkdtempSync(path.join(os.tmpdir(), 'p5r-reader-'));
  const chromePath = findChrome();
  const chrome = spawn(chromePath, [
    '--headless=new', '--disable-gpu', '--no-first-run', '--no-default-browser-check',
    '--disable-extensions', '--disable-background-networking', '--hide-scrollbars',
    '--remote-debugging-port=' + dbgPort, '--user-data-dir=' + profile,
    '--window-size=1600,1100', 'about:blank',
  ], { stdio: 'ignore' });
  let cdp = null;
  let browserWs = null;
  try{
    const ver = await waitJson('http://127.0.0.1:' + dbgPort + '/json/version', 15000);
    const browserUrl = ver.webSocketDebuggerUrl;
    const targets = await waitJson('http://127.0.0.1:' + dbgPort + '/json/list', 8000);
    const page = targets.find(t => t.type === 'page') || targets[0];
    if(!page) throw new Error('no page target');
    const ws = new WebSocket(page.webSocketDebuggerUrl);
    await new Promise((res, rej) => { ws.addEventListener('open', res); ws.addEventListener('error', rej); });
    cdp = new CDP(ws);

    async function ev(expression){
      const r = await cdp.send('Runtime.evaluate', {
        expression, awaitPromise: true, returnByValue: true, userGesture: true,
      });
      if(r.exceptionDetails){
        const d = r.exceptionDetails.exception && (r.exceptionDetails.exception.description || r.exceptionDetails.exception.value);
        throw new Error('evaluate failed: ' + (d || r.exceptionDetails.text) + ' :: ' + expression.slice(0, 120));
      }
      return r.result ? r.result.value : undefined;
    }
    async function waitFor(expr, timeoutMs){
      const t0 = Date.now();
      for(;;){
        try { if(await ev(expr)) return true; } catch(e){}
        if(Date.now() - t0 > (timeoutMs || 15000)) return false;
        await sleep(100);
      }
    }
    async function shot(name){
      const r = await cdp.send('Page.captureScreenshot', { format: 'png' });
      const p = path.join(SHOTS, name);
      fs.writeFileSync(p, Buffer.from(r.data, 'base64'));
      console.log('  shot ' + path.relative(ROOT, p));
      return p;
    }
    async function openScene(sid){
      await ev('openScene(' + JSON.stringify(sid) + ', true); true');
      const ok = await waitFor('S.current === ' + JSON.stringify(sid) +
        ' && !!document.querySelector("#inner .sceneTitle") && !document.querySelector("#inner .loading") && !document.querySelector("#inner .empty")', 50000);
      if(!ok) throw new Error('scene did not render: ' + sid);
      await ev('new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))');
    }

    await cdp.send('Page.enable');
    await cdp.send('Runtime.enable');
    await cdp.send('Log.enable');
    await cdp.send('Page.navigate', { url });
    const booted = await waitFor('document.readyState === "complete" && typeof openScene === "function" && S && S.index && document.querySelectorAll(".sc").length > 0 && !document.querySelector("#brandSub.busy")', 25000);
    check('page boots and loads the scene list', booted, true);
    await sleep(250);

    const consoleErrors = () => cdp.events.filter(e =>
      (e.method === 'Runtime.exceptionThrown') ||
      (e.method === 'Log.entryAdded' && e.params.entry.level === 'error') ||
      (e.method === 'Runtime.consoleAPICalled' && e.params.type === 'error'));
    const errs0 = consoleErrors();
    check('no console/runtime errors on boot', errs0.length, 0);
    if(errs0.length) console.log(JSON.stringify(errs0.slice(0,3)).slice(0, 800));

    console.log('1) boot state');
    const stats = await ev('({mode:S.mode, scenes:S.index.scenes.length, varTotal:S.index.tagStats.counts.var, varInferred:S.index.tagStats.varInferred, guide:(S.index.tagGuide||[]).length, rows:document.querySelectorAll(".sc").length})');
    check('default mode is timeline', stats.mode, 'timeline');
    check('scene index loaded', stats.scenes, 2648);
    check('tag inference stats loaded', [stats.varTotal, stats.varInferred], [5363, 5363]);
    check('tag guide loaded', stats.guide, 9);
    const previewLeak = await ev('[...document.querySelectorAll(".sc .p")].filter(e => /\\[(?:var|stIcon|stLabel|stLvLabel|sumi|coop|bitflag|itemIcon|selTex)[ \\]]/.test(e.textContent)).length');
    check('scene-list previews have no raw engine tags', previewLeak, 0);

    console.log('2) book-rental scene: variable chips + choices + collapsed conditions');
    await openScene('script|FSCR7000|FSCR7000_002_003');
    const s1 = await ev('(function(){' +
      'const inner=document.querySelector("#inner");' +
      'const rt=[...inner.querySelectorAll(".rt")];' +
      'const heads=[...inner.querySelectorAll(".tlBranchHead,.tlBranchLabel,.tlBranchCond,.tlDynHead,.tlDynToggle,.tlCondLine,.tlDynCond,.tlSelectHead")];' +
      'const vis=heads.filter(e=>e.getClientRects().length>0).map(e=>e.textContent).join(" ");' +
      'const sels=[...inner.querySelectorAll(".tlSelect")];' +
      'const selVisible=sels.filter(e=>e.getClientRects().length>0).length;' +
      'return {rt:rt.length, hasBook:rt.some(e=>e.textContent==="书名" && e.dataset.raw==="var 0"),' +
      '  rtSample:rt.slice(0,8).map(e=>({label:e.textContent,raw:e.dataset.raw,title:e.title})),' +
      '  rawMachine:/\\[(?:var|stIcon|stLabel|stLvLabel|sumi|coop|bitflag|itemIcon|selTex)[ \\]]/.test(inner.innerText),' +
      '  markerLeak:/[\\u27e6\\u27e7]/.test(inner.innerText), condLeak:/[A-Za-z_]\\w*\\s*(?:==|!=|>=|<=)|\\b(?:BIT_CHK|CHK_|FLD_|GET_|TBL_|CMM_|sVar\\d+|var\\d+\\b)/.test(vis),' +
      '  sels:sels.length, selVisible:selVisible, optText:[...inner.querySelectorAll(".tlOptText")].map(e=>e.textContent),' +
      '  condToggles:inner.querySelectorAll(".tlCondToggle").length, condLists:inner.querySelectorAll(".tlCondList").length,' +
      '  dynToggles:inner.querySelectorAll(".tlDynToggle").length, dynConds:inner.querySelectorAll(".tlDynCond").length,' +
      '  dynHead:inner.querySelector(".tlDynToggle") ? inner.querySelector(".tlDynToggle").textContent : null};})()');
    checkTrue('runtime chips rendered', s1.rt >= 5, 'rt=' + s1.rt);
    check('chip carries readable inferred purpose', s1.hasBook, true);
    checkTrue('chip tooltip shows raw tag + purpose', s1.rtSample.every(x => x.title.indexOf('[' + x.raw + ']') >= 0 && x.title.indexOf(x.label) >= 0), JSON.stringify(s1.rtSample.slice(0,2)));
    check('no raw engine tags remain in visible text', s1.rawMachine, false);
    check('no internal markers leaked', s1.markerLeak, false);
    check('no raw condition expression visible by default', s1.condLeak, false);
    checkTrue('choice boxes are present, visible and use clean options', s1.sels >= 2 && s1.selVisible === s1.sels && s1.optText.some(t => t.indexOf('借书') >= 0 || t.indexOf('归还') >= 0), JSON.stringify({sels:s1.sels, visible:s1.selVisible, opt:s1.optText.slice(0, 8)}));
    check('option text is clean (no bitflag/var code)', s1.optText.every(t => !/\[(bitflag|var)/.test(t)), true);
    checkTrue('condition toggles exist', s1.condToggles > 0, 'count=' + s1.condToggles);
    check('condition lists are not in the DOM before clicking', s1.condLists, 0);
    checkTrue('dyn conditions exist but are collapsed', s1.dynToggles === 1 && s1.dynConds === 0 && (s1.dynHead || '').indexOf('游戏状态条件') >= 0, s1.dynHead);

    // click a condition toggle
    const condRevealed = await ev('(async function(){' +
      'const btn=document.querySelector("#inner .tlCondToggle"); if(!btn) return {no:true};' +
      'btn.click(); await new Promise(r=>setTimeout(r,60));' +
      'const list=document.querySelector("#inner .tlCondList");' +
      'const text=list?list.textContent:""; const visible=list?list.getClientRects().length>0:false;' +
      'const btnText=btn.textContent;' +
      'btn.click(); await new Promise(r=>setTimeout(r,60));' +
      'const hidden=list?!list.getClientRects().length>0:false;' +
      'const btnText2=btn.textContent;' +
      'return {visible, text:text.slice(0,180), btnText, hidden, btnText2};})()');
    checkTrue('clicking a branch toggle reveals condition text', !condRevealed.no && condRevealed.visible && /(BIT_CHK|==|!=|>=|<=|else|var[0-9]|sVar[0-9])/.test(condRevealed.text || ''), JSON.stringify(condRevealed).slice(0, 300));
    check('toggle label flips to 收起条件 then back', [condRevealed.btnText, condRevealed.btnText2], ['收起条件', '显示条件']);
    check('clicking again hides the condition list', condRevealed.hidden, true);

    // reveal dyn conditions
    const dynRevealed = await ev('(async function(){' +
      'const head=document.querySelector("#inner .tlDynToggle"); if(!head) return {no:true};' +
      'const before=document.querySelectorAll("#inner .tlDynCond").length;' +
      'const m=head.textContent.match(/(\\d+) 条/); const n=m?Number(m[1]):-1;' +
      'head.click(); await new Promise(r=>setTimeout(r,80));' +
      'const list=document.querySelector("#inner .tlDynList");' +
      'const shown=document.querySelectorAll("#inner .tlDynCond").length;' +
      'const visible=list?list.getClientRects().length>0:false;' +
      'const sample=head.textContent;' +
      'const first=document.querySelector("#inner .tlDynCond");' +
      'const text=first?first.textContent:"";' +
      'head.click(); await new Promise(r=>setTimeout(r,60));' +
      'const hidden=list?!list.getClientRects().length>0:false;' +
      'return {before, n, shown, visible, sample, text:text.slice(0,120), hidden};})()');
    checkTrue('dyn list is lazily built only after clicking', dynRevealed.before === 0 && dynRevealed.shown === dynRevealed.n && dynRevealed.n > 0, JSON.stringify(dynRevealed).slice(0, 300));
    checkTrue('revealed dyn conditions show raw engine expressions', dynRevealed.visible && /(BIT_CHK|==|!=|sVar|var[0-9])/.test(dynRevealed.text || ''), dynRevealed.text);
    check('dyn list can be collapsed again', dynRevealed.hidden, true);
    await shot('reader_timeline_scene.png');

    console.log('3) glossary panel + mined tag guide');
    const panel = await ev('(async function(){' +
      'document.querySelector("#varToggle").click(); await new Promise(r=>setTimeout(r,150));' +
      'const p=document.querySelector("#varPanel");' +
      'const text=p?p.innerText:"";' +
      'return {open:!!p, rows:p?p.querySelectorAll(".varRow").length:0, tags:p?p.querySelectorAll(".tagRow").length:0,' +
      '  hasGuide:text.indexOf("运行时变量与标签")>=0, hasTop:text.indexOf("高频用途")>=0, hasGift:text.indexOf("礼物名")>=0,' +
      '  hasCoop:text.indexOf("[coop A B C]")>=0, hasSumi:text.indexOf("芳泽")>=0};})()');
    check('glossary panel opens', panel.open, true);
    check('three named variables remain editable', panel.rows, 3);
    check('all runtime/engine tag guide rows are shown', panel.tags, 8);
    check('guide explains inference + top purposes + hidden markers',
      [panel.hasGuide, panel.hasTop, panel.hasGift, panel.hasCoop, panel.hasSumi],
      [true, true, true, true, true]);
    await ev('document.querySelector("#readBody").scrollTop = 0');
    await shot('reader_glossary_panel.png');
    await ev('document.querySelector("#varToggle").click(); true');

    console.log('4) exam choices: bitflag hidden, option text clean');
    await openScene('main|E4|E434');
    await ev('setMode("raw"); true');
    const rawModeOk = await waitFor('S.current==="main|E4|E434" && document.querySelector("#rsub .modeTag") && document.querySelector("#rsub .modeTag").textContent === "原序" && document.querySelectorAll("#inner .dl.sel").length > 0', 20000);
    check('switching to raw order works', rawModeOk, true);
    const exam = await ev('(function(){' +
      'const inner=document.querySelector("#inner");' +
      'const optEls=[...inner.querySelectorAll(".tlOptText, .dl.sel .say")];' +
      'return {sels:inner.querySelectorAll(".tlSelect").length,' +
      '  mode:document.querySelector("#rsub .modeTag") ? document.querySelector("#rsub .modeTag").textContent : "",' +
      '  opts:optEls.map(e=>e.textContent),' +
      '  raw:/\\[bitflag|\\[var|\\[coop|\\[stIcon|\\[selTex/.test(inner.innerText),' +
      '  hasHistory:optEls.some(e=>e.textContent.indexOf("历史")>=0)};})()');
    checkTrue('exam choice text rendered (timeline or raw-order fallback)', exam.opts.length > 0 && exam.opts.some(t=>t.indexOf('历史')>=0), JSON.stringify({mode:exam.mode, opts:exam.opts.slice(0,6)}));
    check('bitflag hidden from option text', exam.raw, false);
    checkTrue('exam option 历史 appears cleanly', exam.hasHistory, JSON.stringify(exam.opts.slice(0, 8)));
    await shot('reader_exam_choices.png');
    await ev('setMode("timeline"); true');
    await waitFor('S.current==="main|E4|E434" && document.querySelector("#rsub .modeTag") && document.querySelector("#rsub .modeTag").textContent === "时间线" && !document.querySelector("#inner .loading")', 20000);

    console.log('5) social stats + sumi + persona vars in a confidant scene');
    await openScene('confidant|C002|C002#1');
    const c2 = await ev('(function(){' +
      'const inner=document.querySelector("#inner");' +
      'const t=inner.innerText;' +
      'const rt=[...inner.querySelectorAll(".rt")].map(e=>e.textContent);' +
      'return {knowledge:t.indexOf("以现在的知识")>=0, knowledge3:t.indexOf("如果有知识等级3的话")>=0,' +
      '  charm5:t.indexOf("魅力要有等级5才可以")>=0, raw:/\\[st(?:Icon|Label|LvLabel)|\\[var|\\[coop/.test(t),' +
      '  rtHasAttr:rt.indexOf("属性")>=0, rtHasPersona:rt.indexOf("人格面具名")>=0, rtCount:rt.length};})()');
    check('social stat labels rendered as words', [c2.knowledge, c2.knowledge3, c2.charm5], [true, true, true]);
    check('no raw stat/var/coop tags remain', c2.raw, false);
    checkTrue('persona affinity variables are readable chips', c2.rtHasAttr && c2.rtHasPersona, 'rt=' + JSON.stringify(c2.rtCount));
    await shot('reader_confidant_stats.png');

    console.log('6) named variable [fName] inline editing + preview refresh');
    await openScene('main|E0|E000');
    const edit = await ev('(async function(){' +
      'const chip=document.querySelector("#inner .var[data-var=fName]");' +
      'if(!chip) return {no:true};' +
      'chip.click(); await new Promise(r=>setTimeout(r,60));' +
      'const inp=chip.querySelector("input"); if(!inp) return {noInput:true};' +
      'inp.value="来栖暁"; inp.dispatchEvent(new KeyboardEvent("keydown",{key:"Enter",bubbles:true}));' +
      'await new Promise(r=>setTimeout(r,250));' +
      'const chips=[...document.querySelectorAll("#inner .var[data-var=fName]")].map(e=>e.textContent);' +
      'const stored=localStorage.getItem("p5r_reader_vars_v1")||"";' +
      'const preview=document.querySelector(".sc.on .p") ? document.querySelector(".sc.on .p").textContent : "";' +
      'return {chips, stored, preview};})()');
    checkTrue('fName chip exists', !edit.no && !edit.noInput, JSON.stringify(edit).slice(0, 200));
    check('fName chip text updated', (edit.chips || []).length > 0 && edit.chips.every(x => x === '来栖暁'), true);
    checkTrue('fName saved to localStorage', (edit.stored || '').indexOf('来栖暁') >= 0, edit.stored);
    checkTrue('scene-list preview refreshed with fName', (edit.preview || '').indexOf('来栖暁') >= 0, edit.preview);
    await shot('reader_fname_filled.png');

    console.log('7) full-text search uses readable labels and raw tags');
    const search = await ev('(async function(){' +
      'const q=document.querySelector("#q");' +
      'const waitList=async function(pred,ms){const t0=Date.now(); while(Date.now()-t0<ms){ if(S.list && pred()) return true; await new Promise(r=>setTimeout(r,150)); } return false;};' +
      'q.value="知识等级3"; q.dispatchEvent(new Event("input",{bubbles:true}));' +
      'const got1=await waitList(()=>document.querySelector("#listTitle").textContent.indexOf("知识等级3")>=0 && (S.list||[]).some(x=>x.id==="confidant|C002|C002#1"), 40000);' +
      'const hit=document.querySelector("#listTitle").textContent;' +
      'const has=(S.list||[]).some(x=>x.id==="confidant|C002|C002#1");' +
      'const firstCount=document.querySelector("#listCount").textContent;' +
      'q.value="场次"; q.dispatchEvent(new Event("input",{bubbles:true}));' +
      'const got2=await waitList(()=>document.querySelector("#listTitle").textContent.indexOf("场次")>=0 && (S.list||[]).some(x=>x.id==="battle|EVENT|EVENT_0346.BF"), 40000);' +
      'const has2=(S.list||[]).some(x=>x.id==="battle|EVENT|EVENT_0346.BF");' +
      'const title2=document.querySelector("#listTitle").textContent;' +
      'document.querySelector("#clearBtn").click(); await new Promise(r=>setTimeout(r,350));' +
      'const rowsAfterClear=document.querySelectorAll(".sc").length;' +
      'return {got1, hit, has, firstCount, got2, has2, title2, titleAfterClear:document.querySelector("#listTitle").textContent, rowsAfterClear};})()');
    checkTrue('search for readable label text finds the scene', search.has && /全文检索/.test(search.hit || ''), JSON.stringify(search).slice(0, 300));
    checkTrue('search for inferred purpose 场次 finds the battle scene', search.has2, 'title=' + search.title2 + ' ' + JSON.stringify(search).slice(0,200));
    checkTrue('clear search restores the list', search.rowsAfterClear > 0 && !/全文检索/.test(search.titleAfterClear), JSON.stringify({rows:search.rowsAfterClear, title:search.titleAfterClear}));

    console.log('8) 能力条件 tab: filters, search, jump, deep links');
    await ev('document.querySelector("#tabCond").click(); true');
    const condReady = await waitFor('S.view==="conditions" && document.querySelectorAll("#condList .condCard").length>0', 20000);
    check('能力条件 tab opens and renders cards', condReady, true);
    const condInit = await ev('(function(){' +
      'const cards=[...document.querySelectorAll("#condList .condCard")];' +
      'const data=S.cond.data;' +
      'return {stats:data.stats, cards:cards.length, kinds:[...new Set(cards.map(c=>c.querySelector(".condKind").textContent))],' +
      ' count:document.querySelector("#condCount").textContent,' +
      ' fallbackVisible:cards.some(c=>c.querySelector(".condKind.fallback")),' +
      ' statChips:[...document.querySelectorAll("#condStatChips .condChip")].map(b=>b.textContent),' +
      ' kindChips:[...document.querySelectorAll("#condKindChips .condChip")].map(b=>b.textContent)};})()');
    check('condition data loaded (46 level hints + 439 flow gates)', [condInit.stats.hintEntries, condInit.stats.flowEntries, condInit.stats.totalEntries], [46, 439, 485]);
    check('default view hides scene-only fallback gates', [condInit.cards, condInit.fallbackVisible, condInit.stats.flowFallbackEntries], [144, false, 341]);
    checkTrue('count line explains hidden fallbacks', /显示 144 \/ 共 485/.test(condInit.count) && /341/.test(condInit.count), condInit.count);
    checkTrue('five stat chips and three kind chips are present', condInit.statChips.length === 6 && condInit.kindChips.length === 3, JSON.stringify({s:condInit.statChips,k:condInit.kindChips}));
    checkTrue('first entries are level hints', condInit.kinds[0] === '等级提示', JSON.stringify(condInit.kinds));
    await shot('reader_conditions.png');

    const condFiltered = await ev('(async function(){' +
      'const sleep=ms=>new Promise(r=>setTimeout(r,ms));' +
      'const stat=[...document.querySelectorAll("#condStatChips .condChip")].find(b=>b.textContent.indexOf("勇气")===0); stat.click(); await sleep(150);' +
      'const afterStat=[...document.querySelectorAll("#condList .condCard")];' +
      'const allYuu=afterStat.every(c=>[...c.querySelectorAll(".condBadge")].some(b=>b.dataset.stat==="勇气"));' +
      'const onlyYuu=afterStat.length;' +
      'const flow=[...document.querySelectorAll("#condKindChips .condChip")].find(b=>b.textContent.indexOf("流程判定")===0); flow.click(); await sleep(150);' +
      'const afterKind=[...document.querySelectorAll("#condList .condCard")];' +
      'const q=document.querySelector("#condQ"); q.value="E127"; q.dispatchEvent(new Event("input",{bubbles:true})); await sleep(220);' +
      'const afterQ=[...document.querySelectorAll("#condList .condCard")];' +
      'return {onlyYuu, allYuu, afterKind:afterKind.length, afterQ:afterQ.map(c=>c.dataset.id),' +
      ' count:document.querySelector("#condCount").textContent};})()');
    checkTrue('stat filter keeps only entries with that stat', condFiltered.onlyYuu > 0 && condFiltered.allYuu, JSON.stringify(condFiltered).slice(0,200));
    check('kind + search narrows to the E127 flow gate', condFiltered.afterQ, ['flow|EVENT_DATA/SCRIPT/E100/E127_001.BF|42']);
    await shot('reader_conditions_filtered.png');

    const jumped = await ev('(async function(){' +
      'const sleep=ms=>new Promise(r=>setTimeout(r,ms));' +
      'document.querySelector("#condList .condOpen").click(); await sleep(200);' +
      'for(let i=0;i<120 && !(S.view==="read" && document.querySelector("#inner .jumpHit")); i++) await sleep(150);' +
      'const hit=document.querySelector("#inner .jumpHit"); const banner=document.querySelector("#inner .jumpBanner");' +
      'const sc=document.querySelector("#inner .sceneTitle");' +
      'return {view:S.view, current:S.current, hit:!!hit, msg:hit?hit.dataset.msg:null, hitVisible:hit?hit.getClientRects().length>0:false,' +
      ' banner:banner?banner.textContent:"", title:sc?sc.textContent:"", search:location.search,' +
      ' backChip:(document.querySelector("#condBackChip") && document.querySelector("#condBackChip").style.display !== "none")};})()');
    checkTrue('clicking an entry opens the scene and highlights the target', jumped.view === 'read' && jumped.current === 'main|E1|E127' && jumped.hit && jumped.hitVisible, JSON.stringify(jumped).slice(0,400));
    check('highlight target is the stat-gate hint message', jumped.msg, 'MSG_NOT_SELECT_PARA');
    checkTrue('jump banner names the stat requirement', /勇气 ≥ 2/.test(jumped.banner || ''), jumped.banner);
    check('persistent back chip is visible in the reader header', jumped.backChip, true);
    checkTrue('context URL carries scene + msg + source + gate', /scene=main%7CE1%7CE127/.test(jumped.search) && /msg=MSG_NOT_SELECT_PARA/.test(jumped.search) && /gate=flow%7CEVENT_DATA%2FSCRIPT%2FE100%2FE127_001.BF%7C42/.test(jumped.search), jumped.search);
    await shot('reader_conditions_jump.png');

    const backed = await ev('(async function(){' +
      'const sleep=ms=>new Promise(r=>setTimeout(r,ms));' +
      'document.querySelector("#inner .jumpBack").click();' +
      'for(let i=0;i<80 && !(S.view==="conditions" && document.querySelector("#condList .condCard.on")); i++) await sleep(150);' +
      'const cards=[...document.querySelectorAll("#condList .condCard")];' +
      'return {view:S.view, q:S.cond.q, stat:S.cond.stat, kind:S.cond.kind, cards:cards.length, active:cards.map(c=>c.dataset.id),' +
      ' search:location.search};})()');
    checkTrue('returning restores the list filters and active entry', backed.view === 'conditions' && backed.q === 'E127' && backed.stat === '勇气' && backed.kind === 'flow' && backed.cards === 1 && backed.active[0] === 'flow|EVENT_DATA/SCRIPT/E100/E127_001.BF|42', JSON.stringify(backed).slice(0,400));
    checkTrue('returned URL is a conditions deep link', /view=conditions/.test(backed.search) && /gate=/.test(backed.search), backed.search);

    const fallback = await ev('(async function(){' +
      'const sleep=ms=>new Promise(r=>setTimeout(r,ms));' +
      'const all=[...document.querySelectorAll("#condStatChips .condChip")].find(b=>b.textContent.indexOf("全部")===0); all.click(); await sleep(120);' +
      'const allk=[...document.querySelectorAll("#condKindChips .condChip")].find(b=>b.textContent.indexOf("全部")===0); allk.click(); await sleep(120);' +
      'const q=document.querySelector("#condQ"); q.value=""; q.dispatchEvent(new Event("input",{bubbles:true})); await sleep(180);' +
      'const before=document.querySelectorAll("#condList .condCard").length;' +
      'const box=document.querySelector("#condShowFallback"); box.click(); await sleep(220);' +
      'const after=document.querySelectorAll("#condList .condCard").length;' +
      'const fb=document.querySelector("#condList .condKind.fallback");' +
      'const fallbackCard=fb?fb.closest(".condCard"):null;' +
      'return {before, after, fallbackCards:document.querySelectorAll("#condList .condKind.fallback").length, hasNote:!!(fallbackCard&&fallbackCard.querySelector(".condNote")),' +
      ' hasSnip:!!(fallbackCard&&fallbackCard.querySelector(".condSnippet")), count:document.querySelector("#condCount").textContent};})()');
    checkTrue('fallback toggle reveals scene-level gates with an honest note', fallback.before === 144 && fallback.after === 485 && fallback.fallbackCards === 341 && fallback.hasNote && !fallback.hasSnip, JSON.stringify(fallback).slice(0,300));
    await shot('reader_conditions_fallback.png');
    const fbJump = await ev('(async function(){' +
      'const sleep=ms=>new Promise(r=>setTimeout(r,ms));' +
      'const card=[...document.querySelectorAll("#condList .condCard")].find(c=>c.querySelector(".condKind.fallback"));' +
      'if(!card) return {noCard:true};' +
      'const id=card.dataset.id; card.querySelector(".condOpen").click();' +
      'for(let i=0;i<150 && !(S.view==="read" && document.querySelector("#inner .jumpHit")); i++) await sleep(150);' +
      'const hit=document.querySelector("#inner .jumpHit"); const banner=document.querySelector("#inner .jumpBanner");' +
      'return {id, view:S.view, current:S.current, hit:!!hit, targetMsg:hit?hit.dataset.msg:null, banner:banner?banner.textContent:"", back:!!document.querySelector("#condBackChip") && document.querySelector("#condBackChip").style.display !== "none"};})()');
    checkTrue('scene-level fallback entry still opens its scene and shows context', !fbJump.noCard && fbJump.view === 'read' && fbJump.hit && fbJump.back, JSON.stringify(fbJump).slice(0,300));
    const fbBack = await ev('(async function(){' +
      'const sleep=ms=>new Promise(r=>setTimeout(r,ms));' +
      'document.querySelector("#condBackChip").click();' +
      'for(let i=0;i<80 && !(S.view==="conditions" && document.querySelector("#condList .condCard.on")); i++) await sleep(150);' +
      'const on=document.querySelector("#condList .condCard.on");' +
      'return {view:S.view, active:S.cond.active, onId:on?on.dataset.id:null, fallback:S.cond.showFallback};})()');
    checkTrue('header back button returns to the fallback entry with fallback toggle on', fbBack.view === 'conditions' && fbBack.onId === fbJump.id && fbBack.active === fbJump.id && fbBack.fallback === true, JSON.stringify(fbBack).slice(0,300));
    await ev('document.querySelector("#condShowFallback").click(); true');


    // deep links: conditions view and a direct context jump
    const gateId = 'flow|EVENT_DATA/SCRIPT/E100/E127_001.BF|42';
    const condLink = url + '?view=conditions&stat=' + encodeURIComponent('勇气') + '&kind=flow&q=E127&gate=' + encodeURIComponent(gateId);
    await cdp.send('Page.navigate', { url: condLink });
    const condDeep = await waitFor('document.readyState==="complete" && typeof S!=="undefined" && S && S.view==="conditions" && document.querySelectorAll("#condList .condCard").length===1 && !!document.querySelector("#condList .condCard.on")', 30000);
    check('conditions deep link restores filters and focus', condDeep, true);
    const ctxLink = url + '?scene=' + encodeURIComponent('main|E1|E127') + '&msg=' + encodeURIComponent('MSG_NOT_SELECT_PARA') + '&src=' + encodeURIComponent('EVENT_DATA\\SCRIPT\\E100\\E127_001.BF') + '&gate=' + encodeURIComponent(gateId);
    await cdp.send('Page.navigate', { url: ctxLink });
    const ctxDeep = await waitFor('document.readyState==="complete" && typeof S!=="undefined" && S && S.view==="read" && S.current==="main|E1|E127" && !!document.querySelector("#inner .jumpHit") && !!document.querySelector("#inner .jumpBanner")', 30000);
    check('context deep link opens scene, highlights target and shows back link', ctxDeep, true);
    const ctxBack = await ev('(async function(){' +
      'const sleep=ms=>new Promise(r=>setTimeout(r,ms));' +
      'document.querySelector("#inner .jumpBack").click();' +
      'for(let i=0;i<80 && !(S.view==="conditions" && document.querySelector("#condList .condCard.on")); i++) await sleep(150);' +
      'const on=document.querySelector("#condList .condCard.on");' +
      'return {view:S.view, active:S.cond.active, cards:document.querySelectorAll("#condList .condCard").length, onCard:!!on, onId:on?on.dataset.id:null, fallback:S.cond.showFallback};})()');
    checkTrue('back from a direct context link focuses the gate entry', ctxBack.view === 'conditions' && ctxBack.onCard && ctxBack.onId === gateId && ctxBack.active === gateId, JSON.stringify(ctxBack).slice(0,300));

    console.log('9) readable hints appear next to expanded conditions');
    await ev('document.querySelector("#tabRead").click(); true');
    await ev('setMode("timeline"); true');
    await openScene('main|E0|E060');
    const condHints = await ev('(async function(){' +
      'const sleep=ms=>new Promise(r=>setTimeout(r,ms));' +
      'const btn=document.querySelector("#inner .tlCondToggle"); if(!btn) return {no:true, toggles:0};' +
      'btn.click();' +
      'for(let i=0;i<120 && !document.querySelector("#inner .tlCondHint"); i++) await sleep(150);' +
      'const list=document.querySelector("#inner .tlCondList");' +
      'const line=document.querySelector("#inner .tlCondLine");' +
      'const hint=document.querySelector("#inner .tlCondHint");' +
      'return {toggles:document.querySelectorAll("#inner .tlCondToggle").length, lines:list?list.querySelectorAll(".tlCondLine").length:0,' +
      ' raw:line?line.dataset.raw:"", text:line?line.textContent:"", hint:hint?hint.textContent:"", visible:list?list.getClientRects().length>0:false};})()');
    checkTrue('condition terms loaded and hints attached', !condHints.no && condHints.lines > 0 && condHints.hint.length > 0, JSON.stringify(condHints).slice(0,300));
    checkTrue('raw expression is preserved next to the readable hint', condHints.raw.length > 0 && condHints.text.indexOf(condHints.raw) >= 0 && condHints.text.indexOf('⟶') >= 0, condHints.text);
    await shot('reader_condition_hints.png');

    console.log('10) console errors across the whole run');

    const errs = consoleErrors();
    check('no console/runtime errors', errs.length, 0);
    if(errs.length) console.log(JSON.stringify(errs.slice(0,3)).slice(0, 1000));

    const ok = fail === 0;
    console.log('\n' + pass + ' passed, ' + fail + ' failed');
    console.log('RESULT:', ok ? 'PASS' : 'FAIL');
    process.exitCode = ok ? 0 : 1;
  } finally {
    try { if(browserWs) browserWs.close(); } catch(e){}
    try { await cdp.send('Browser.close'); } catch(e){}
    try { cdp.ws.close(); } catch(e){}
    try { chrome.kill(); } catch(e){}
    try { server.close(); } catch(e){}
    await sleep(300);
    try { fs.rmSync(profile, { recursive: true, force: true }); } catch(e){}
  }
}

main().catch(e => { console.error('FATAL', e && e.stack || e); process.exit(1); });
