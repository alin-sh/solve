/* 自动滚动、欢迎页移除、发送/停止单按钮回归测试（node tests/composer_scroll.test.js） */
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const html = fs.readFileSync(path.join(__dirname, '..', 'index.html'), 'utf8');
const script = html.match(/<script[^>]*>([\s\S]*?)<\/script>/)[1];

class El {
  constructor(tag = 'div', id = '') {
    this.tag = tag; this.id = id; this.children = []; this.parentNode = null;
    this._html = ''; this.textContent = ''; this.value = ''; this.title = '';
    this.scrollTop = 0; this._scrollBase = 0;
    this.style = {}; this.dataset = {}; this.disabled = false;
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
  get scrollHeight() { return this._scrollBase + this.children.length * 120; }
  get innerHTML() { return this.children.length ? this.children.map(c => c.innerHTML).join('') : this._html; }
  set innerHTML(v) { this._html = String(v); this.children = []; }
  get firstChild() { return this.children[0] || null; }
  get lastElementChild() { return this.children[this.children.length - 1] || null; }
  appendChild(c) { if (c.parentNode) c.remove(); c.parentNode = this; this.children.push(c); return c; }
  insertBefore(c) { return this.appendChild(c); }
  remove() { if (this.parentNode) this.parentNode.children = this.parentNode.children.filter(x => x !== this); this.parentNode = null; }
  focus() {} addEventListener() {} scrollIntoView() {} setAttribute() {}
  querySelector(sel) {
    if (sel === 'use') return this._use || null;
    if (['.ub', '.answer', '[data-meta]'].includes(sel)) {
      if (!this._q) this._q = {};
      if (!this._q[sel]) this._q[sel] = new El();
      return this._q[sel];
    }
    return null;
  }
  querySelectorAll() { return []; }
  getBoundingClientRect() { return { left: 0, top: 0, right: 100, bottom: 100 }; }
}

const els = new Map();
const getEl = id => { if (!els.has(id)) els.set(id, new El('div', id)); return els.get(id); };
const useEl = { _href: '#i-send', setAttribute(k, v) { if (k === 'href') this._href = v; } };
getEl('sendBtn')._use = useEl;
getEl('runPill')._scrollBase = 800;
getEl('messages')._scrollBase = 400;

let streamEvents = '';
let releaseStream = null;
const fetchLog = [];
const document = {
  body: new El('body'),
  getElementById: getEl,
  createElement: tag => new El(tag),
  querySelector: () => new El(),
  querySelectorAll: () => [],
  addEventListener: () => {}
};
const sandbox = {
  document, window: {}, localStorage: { getItem: () => null, setItem: () => {} },
  navigator: { clipboard: { writeText: () => Promise.resolve() } },
  location: { href: 'http://127.0.0.1:8090/', search: '' },
  addEventListener: () => {},
  fetch: (url, opt) => {
    fetchLog.push(String(url));
    if (String(url).includes('/api/chat')) {
      return Promise.resolve({ body: {
        getReader: () => {
          let sent = false;
          return { read: () => {
            if (sent) return Promise.resolve({ done: true });
            sent = true;
            return new Promise(res => { releaseStream = () => res({ done: false, value: new TextEncoder().encode(streamEvents) }); });
          }};
        }
      }});
    }
    if (String(url).startsWith('/api/providers')) {
      return Promise.resolve({ json: () => Promise.resolve({
        sessions: ['本机ip是多少'], session: '本机ip是多少', active: 'ollama', model: 'deepseek-r1:8b'
      }), body: null });
    }
    return Promise.resolve({ json: () => Promise.resolve({}), body: null });
  },
  setTimeout, clearTimeout, setInterval: () => 0, clearInterval: () => {}, console,
  URLSearchParams, TextDecoder, TextEncoder, AbortController, JSON, Math, Date, Promise, Map, Set, RegExp, Error
};
sandbox.window = sandbox;
sandbox.globalThis = sandbox;
vm.createContext(sandbox);
vm.runInContext(script, sandbox, { filename: 'index.html' });

const g = name => vm.runInContext(name, sandbox);
let passed = 0, failed = 0;
function check(name, cond, info) {
  if (cond) { passed++; console.log('  ✓', name); }
  else { failed++; console.error('  ✕', name, info === undefined ? '' : info); }
}

(async () => {
  await new Promise(r => setTimeout(r, 30)); // 等待脚本启动时 loadAll 完成
  vm.runInContext(`
    DATA = {sessions:['本机ip是多少'], active:'ollama', model:'deepseek-r1:8b', session:'本机ip是多少'};
    PERMISSION = {granted:true, level:'always', scopes:{}, decisions:[]};
    USAGE = {session_stats:{}};
    session = '本机ip是多少'; CURRENT_STREAM = null; busy = false;
    composerContent = () => ({text:'本机ip是多少', atts:[]});
    setComposerText = () => {};
    loadAll = async () => {};
    renderPanel = () => {};
    updateSubBar = () => {};
    finalizeMsgActions = () => {};
    md = s => s;
    renderUserMessage = t => t;
    toast = () => {};
    showWelcome();
  `, sandbox);

  const messages = getEl('messages');
  const sendBtn = getEl('sendBtn');
  check('初始为发送态', !sendBtn.classList.contains('stopping') && useEl._href === '#i-send');

  streamEvents = [
    'event: token', 'data: {"text":"本机 IPv4 为 192.168.30.61"}', '',
    'event: done', 'data: {}', ''
  ].join('\n') + '\n';

  const p = vm.runInContext('send()', sandbox);
  await new Promise(r => setTimeout(r, 40));
  check('发送后欢迎页已从对话流移除', !messages.innerHTML.includes('id="welcome"'));
  check('发送后自动滚到底部', messages.scrollTop === messages.scrollHeight,
        `scrollTop=${messages.scrollTop} scrollHeight=${messages.scrollHeight}`);
  check('发送后按钮切为停止态', sendBtn.classList.contains('stopping') && useEl._href === '#i-stop');
  check('停止按钮已合并移除', !els.has('stopBtn'));

  fetchLog.length = 0;
  sendBtn.onclick();
  await new Promise(r => setTimeout(r, 20));
  check('流式中点击同一按钮触发停止', fetchLog.includes('/api/stop'), fetchLog.join(','));
  releaseStream();
  await p;

  check('完成后按钮恢复发送态', !sendBtn.classList.contains('stopping') && useEl._href === '#i-send');
  check('完成后仍停在底部', messages.scrollTop === messages.scrollHeight);

  console.log(`COMPOSER_SCROLL_TEST_OK ${passed}/${passed + failed}`);
  if (failed) process.exit(1);
})().catch(e => { console.error(e); process.exit(1); });
