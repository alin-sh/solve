/* 前端会话/流宿主状态机回归测试（零依赖，node tests/session_switch.test.js） */
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const html = fs.readFileSync(path.join(__dirname, '..', 'index.html'), 'utf8');
const script = html.match(/<script[^>]*>([\s\S]*?)<\/script>/)[1];

class El {
  constructor(tag = 'div', id = '') {
    this.tag = tag; this.id = id; this.children = []; this.parentNode = null;
    this._html = ''; this.textContent = ''; this.value = ''; this.title = '';
    this.style = {}; this.dataset = {}; this.disabled = false; this.checked = false;
    this.classList = {
      _s: new Set(),
      add: (...c) => c.forEach(x => this.classList._s.add(x)),
      remove: (...c) => c.forEach(x => this.classList._s.delete(x)),
      contains: c => this.classList._s.has(c),
      toggle: (c, force) => {
        const on = force === undefined ? !this.classList._s.has(c) : !!force;
        on ? this.classList._s.add(c) : this.classList._s.delete(c);
        return on;
      }
    };
  }
  get innerHTML() { return this.children.length ? this.children.map(c => c.innerHTML).join('') : this._html; }
  set innerHTML(v) { this._html = String(v); this.children = []; }
  get firstChild() { return this.children[0] || null; }
  appendChild(c) { if (c.parentNode) c.remove(); c.parentNode = this; this.children.push(c); return c; }
  remove() { if (this.parentNode) this.parentNode.children = this.parentNode.children.filter(x => x !== this); this.parentNode = null; }
  focus() {}
  addEventListener() {}
  scrollIntoView() {}
  setAttribute() {}
  getAttribute() { return null; }
  setSelectionRange() {}
  insertBefore(c) { return this.appendChild(c); }
  closest() { return null; }
  querySelector() { return null; }
  querySelectorAll() { return []; }
  getBoundingClientRect() { return { left: 0, top: 0, right: 100, bottom: 100 }; }
}

const els = new Map();
const getEl = id => {
  if (!els.has(id)) els.set(id, new El('div', id));
  return els.get(id);
};
const document = {
  body: new El('body'),
  getElementById: getEl,
  createElement: tag => new El(tag),
  querySelector: () => new El(),
  querySelectorAll: () => [],
  addEventListener: () => {}
};
const storage = { getItem: () => null, setItem: () => {}, removeItem: () => {} };
const sandbox = {
  document, window: {}, localStorage: storage, navigator: { clipboard: { writeText: () => Promise.resolve() } },
  location: { href: 'http://127.0.0.1:8090/', search: '' },
  addEventListener: () => {},
  fetch: () => Promise.resolve({ json: () => Promise.resolve({}), body: null }),
  setTimeout, clearTimeout, setInterval: () => 0, clearInterval: () => {}, console,
  URLSearchParams, TextDecoder, AbortController, JSON, Math, Date, Promise, Map, Set, RegExp, Error
};
sandbox.window = sandbox;
sandbox.globalThis = sandbox;
vm.createContext(sandbox);
process.on('unhandledRejection', e => console.error('UNHANDLED', e));
vm.runInContext(script, sandbox, { filename: 'index.html' });

const g = name => vm.runInContext(name, sandbox);
let passed = 0, failed = 0;
function check(name, cond, info) {
  if (cond) { passed++; console.log('  ✓', name); }
  else { failed++; console.error('  ✕', name, info === undefined ? '' : info); }
}

(async () => {
  // 初始化前端状态（跳过真实网络 loadAll）
  vm.runInContext(`
    DATA = {sessions:['本地ip是多少'], active:'ollama', model:'deepseek-r1:14b-local'};
    PERMISSION = {granted:true, level:'always', scopes:{}, decisions:[]};
    USAGE = {session_stats:{}};
    session = '本地ip是多少';
    CURRENT_STREAM = null;
  `, sandbox);

  console.log('1) 运行中会话 + 点击「新建任务」');
  // 模拟正在流式输出的会话：host 挂在 #messages 中
  const host = document.createElement('div');
  for (const txt of ['<div class="msg">本地ip是多少</div>', '<div class="msg">正在查询…</div>']) {
    const m = document.createElement('div'); m.innerHTML = txt; host.appendChild(m);
  }
  getEl('messages').appendChild(host);
  sandbox.__testHost = host;
  vm.runInContext('STREAMS.set("本地ip是多少", {sid:"本地ip是多少", host: window.__testHost, stop:false})', sandbox);
  vm.runInContext('CURRENT_STREAM = STREAMS.get("本地ip是多少")', sandbox);

  g('newSession()');
  check('新建后 session 切换为新任务', g('session').startsWith('新任务 '), g('session'));
  check('CURRENT_STREAM 已清空（不再写进隐藏宿主）', g('CURRENT_STREAM') === null);
  check('messages 渲染的是欢迎页', getEl('messages').innerHTML.includes('Solve，我帮你'));
  check('messages 不再混入旧会话消息', !getEl('messages').innerHTML.includes('正在查询'));
  check('旧会话视图已存档到 SESSION_VIEWS', vm.runInContext('(SESSION_VIEWS["本地ip是多少"]||"").includes("正在查询")', sandbox));
  check('旧运行中会话停留在 streamPool', host.parentNode === getEl('streamPool'));
  check('左侧列表出现新会话条目', getEl('pBody').innerHTML.includes(g('session')));
  check('左侧保留运行中会话（小图标转圈）', getEl('pBody').innerHTML.includes('run-spin'));

  console.log('2) 连续点击「新建任务」不堆空会话');
  const firstNew = g('session');
  g('newSession()'); g('newSession()');
  check('重复点击复用同一空白新会话', g('session') === firstNew, g('session'));
  check('DATA.sessions 不重复堆叠', g('DATA.sessions.filter(x=>x==="' + firstNew + '").length') === 1);

  console.log('3) 切回运行中任务');
  await g('switchSession("本地ip是多少")');
  check('切回后显示运行中内容', getEl('messages').innerHTML.includes('正在查询'));
  check('CURRENT_STREAM 指向运行中的流', g('CURRENT_STREAM && CURRENT_STREAM.sid') === '本地ip是多少');
  check('当前 session 正确', g('session') === '本地ip是多少');

  console.log('4) 再从运行中任务点新建，再切回');
  g('newSession()');
  check('再次新建不会把欢迎页写进隐藏宿主', getEl('messages').innerHTML.includes('Solve，我帮你'));
  check('隐藏宿主未被欢迎页污染', !host.innerHTML.includes('Solve，我帮你'));
  await g('switchSession("本地ip是多少")');
  check('切回后仍只有原消息', getEl('messages').innerHTML.includes('正在查询') && !getEl('messages').innerHTML.includes('Solve，我帮你'));

  console.log(`\n结果：${passed} 通过 / ${failed} 失败`);
  process.exit(failed ? 1 : 0);
})();
