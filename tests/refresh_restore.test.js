/* 刷新后会话历史自动恢复 + 会话激活持久化回归测试（零依赖） */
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
    this.classList = { _s: new Set(), add() {}, remove() {}, contains: () => false, toggle: () => false };
  }
  get innerHTML() { return this.children.length ? this.children.map(c => c.innerHTML).join('') : this._html; }
  set innerHTML(v) { this._html = String(v); this.children = []; }
  get firstChild() { return this.children[0] || null; }
  appendChild(c) { if (c.parentNode) c.remove(); c.parentNode = this; this.children.push(c); return c; }
  remove() { if (this.parentNode) this.parentNode.children = this.parentNode.children.filter(x => x !== this); this.parentNode = null; }
  focus() {} addEventListener() {} scrollIntoView() {} setAttribute() {} getAttribute() { return null; }
  setSelectionRange() {} insertBefore(c) { return this.appendChild(c); } closest() { return null; }
  querySelector() { return null; } querySelectorAll() { return []; }
  getBoundingClientRect() { return { left: 0, top: 0, right: 100, bottom: 100 }; }
}
const els = new Map();
const getEl = id => { if (!els.has(id)) els.set(id, new El('div', id)); return els.get(id); };
const document = {
  body: new El('body'), getElementById: getEl, createElement: tag => new El(tag),
  querySelector: () => new El(), querySelectorAll: () => [], addEventListener: () => {}
};
const calls = [];
function mockJson(url) {
  calls.push(url);
  if (url.startsWith('/api/providers')) return {
    providers: {}, active: 'ollama', model: 'deepseek-r1:8b', sessions: ['本机ip是多少'],
    session: '本机ip是多少', permission_mode: 'always'
  };
  if (url === '/api/health') return { deep_think: true };
  if (url === '/api/permissions') return { level: 'always', granted: true, scopes: {}, decisions: [] };
  if (url.startsWith('/api/history')) return { messages: [
    { role: 'user', content: '本机ip是多少' },
    { role: 'assistant', content: '本机 IPv4 地址为：192.168.30.61。' }
  ]};
  return {};
}
const sandbox = {
  document, window: {}, localStorage: { getItem: () => null, setItem: () => {}, removeItem: () => {} },
  navigator: { clipboard: { writeText: () => Promise.resolve() } },
  location: { href: 'http://127.0.0.1:8090/', search: '' },
  addEventListener: () => {},
  fetch: url => Promise.resolve({ json: () => Promise.resolve(mockJson(String(url))) }),
  setTimeout, clearTimeout, setInterval: () => 0, clearInterval: () => {}, console,
  URLSearchParams, TextDecoder, AbortController, JSON, Math, Date, Promise, Map, Set, RegExp, Error
};
sandbox.window = sandbox; sandbox.globalThis = sandbox;
vm.createContext(sandbox);
process.on('unhandledRejection', e => console.error('UNHANDLED', e));
vm.runInContext(script, sandbox, { filename: 'index.html' });
// 在脚本加载后覆盖（脚本内的函数声明会覆盖 vm 全局同名属性）
for (const fn of ['renderPermStatus', 'renderModelMenu', 'renderCfgChips', 'updateModeBtn',
                  'renderRail', 'renderPanel', 'updateSubBar', 'updateRunBanner', 'updateDeepBtn',
                  'loadWorkspace', 'loadAux', 'loadV5', 'ideLoadProjects', 'setWelcomeMode']) {
  sandbox[fn] = () => {};
}
sandbox.showWelcome = () => { calls.push('SHOW_WELCOME'); };
sandbox.toast = (msg, kind) => { if (kind === 'err') console.error('TOAST_ERR', msg); };

(async () => {
  for (let i = 0; i < 60 && !calls.includes('SHOW_WELCOME') && !getEl('messages').innerHTML.includes('192.168.30.61'); i++) {
    await new Promise(r => setTimeout(r, 20));
  }
  const rendered = getEl('messages').innerHTML;
  if (!rendered.includes('本机 IPv4 地址为：192.168.30.61')) {
    throw new Error('刷新后历史消息未恢复: ' + rendered.slice(0, 300) + ' | calls=' + calls.join(','));
  }
  if (calls.includes('SHOW_WELCOME')) throw new Error('非空会话刷新后不应显示欢迎页');
  vm.runInContext('activateSession("新会话A")', sandbox);
  for (let i = 0; i < 30 && !calls.includes('/api/session/activate'); i++) {
    await new Promise(r => setTimeout(r, 10));
  }
  if (!calls.includes('/api/session/activate')) throw new Error('会话激活未持久化');
  console.log('✓ 刷新后自动恢复会话历史消息');
  console.log('✓ 非空会话不回落欢迎页');
  console.log('✓ 会话切换持久化到后端');
  console.log('REFRESH_RESTORE_TEST_OK 3/3');
})().catch(e => { console.error(e); process.exit(1); });
