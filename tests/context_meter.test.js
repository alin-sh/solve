/* 上下文气泡渲染回归测试 */
const fs = require('fs'), vm = require('vm'), path = require('path');
const script = fs.readFileSync(path.join(__dirname, '..', 'index.html'), 'utf8')
  .match(/<script[^>]*>([\s\S]*?)<\/script>/)[1];

class El {
  constructor() {
    this.children = []; this.parentNode = null; this._html = '';
    this.style = {}; this.dataset = {}; this.classList = {
      _s: new Set(), add(c) { this._s.add(c); }, remove(c) { this._s.delete(c); },
      contains(c) { return this._s.has(c); }, toggle(c, f) { f === undefined ? (this._s.has(c) ? this.remove(c) : this.add(c)) : (f ? this.add(c) : this.remove(c)); }
    };
    this.textContent = ''; this.value = '';
  }
  get innerHTML() { return this.children.length ? this.children.map(c => c.innerHTML).join('') : this._html; }
  set innerHTML(v) { this._html = String(v); this.children = []; }
  get firstChild() { return this.children[0] || null; }
  get lastElementChild() { return this.children[this.children.length - 1] || null; }
  appendChild(c) { if (c.parentNode) c.remove(); c.parentNode = this; this.children.push(c); return c; }
  insertBefore(c, ref) { if (c.parentNode) c.remove(); c.parentNode = this; this.children.push(c); return c; }
  remove() { if (this.parentNode) this.parentNode.children = this.parentNode.children.filter(x => x !== this); this.parentNode = null; }
  focus() {} addEventListener() {} setAttribute() {}
  querySelector() { return null; } querySelectorAll() { return []; }
  closest() { return null; }
  getBoundingClientRect() { return { left: 0, top: 0, right: 100, bottom: 100 }; }
}
const els = new Map();
const getEl = id => { if (!els.has(id)) els.set(id, new El()); return els.get(id); };
const document = {
  body: new El(), getElementById: getEl, createElement: () => new El(),
  querySelector: () => null, querySelectorAll: () => [], addEventListener() {}
};
const sandbox = {
  document, localStorage: { getItem: () => null, setItem() {} },
  addEventListener() {}, fetch: () => Promise.resolve({ json: () => Promise.resolve({}) }),
  setTimeout, clearTimeout, setInterval: () => 0, clearInterval() {},
  console, URLSearchParams, TextDecoder, AbortController
};
sandbox.window = sandbox; sandbox.globalThis = sandbox;
vm.createContext(sandbox);
vm.runInContext(script, sandbox, { filename: 'index.html' });

const g = expr => vm.runInContext(expr, sandbox);
let passed = 0;
function check(name, cond, detail) {
  if (!cond) throw new Error('FAIL: ' + name + (detail ? ' -> ' + detail : ''));
  passed++;
}
g('DATA = { model: "deepseek-r1:14b-local", active: "ollama" };');
g('CTX = { used: 133900, total: 300000, percent: 44.6, effective_window: 32768, local_cap: true, effort: "medium", source: "exact" };');
g('renderContext();');
check('气泡文案与截图一致', getEl('ctxPill').textContent === '44.6% · 133.9K / 300.0K 上下文已使用', getEl('ctxPill').textContent);
check('小圆环百分比', getEl('ctxPctMini').textContent === '45%', getEl('ctxPctMini').textContent);
check('圆环进度按 44.6% 绘制', Math.abs(parseFloat(getEl('ctxRingFg').style.strokeDashoffset) - 57.8 * (1 - 0.446)) < 0.2);
check('大圆环进度按 44.6% 绘制', Math.abs(parseFloat(getEl('ctxRingBig').style.strokeDashoffset) - 119.4 * (1 - 0.446)) < 0.2);
check('模型名已显示', getEl('ctxModelName').textContent === 'DeepSeek R1:14B', getEl('ctxModelName').textContent);
check('思考程度选中均衡', getEl('ctxEffort').value === 'medium');
check('上下文大小选中 300K', getEl('ctxWindow').value === '300000');
check('本机保护提示已显示', getEl('ctxNote').textContent.includes('32.8K'), getEl('ctxNote').textContent);
check('思考档位同步到隐藏选择器', getEl('effortSel').value === 'medium');
console.log('CONTEXT_METER_TEST_OK ' + passed + '/' + passed);
