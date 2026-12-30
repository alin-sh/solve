/* 静态校验：所有 $('id').onclick 等事件绑定都必须对应真实 DOM 元素（node tests/dom_bindings.test.js） */
const fs = require('fs');
const path = require('path');

const html = fs.readFileSync(path.join(__dirname, '..', 'index.html'), 'utf8');
const ids = new Set([...html.matchAll(/\bid="([^"]+)"/g)].map(m => m[1]));
const refs = new Set([...html.matchAll(/\$\('([^']+)'\)\.(?:onclick|onchange|oninput|onkeydown|onkeyup|addEventListener)\b/g)].map(m => m[1]));
const missing = [...refs].filter(id => !ids.has(id));

if (missing.length) {
  console.error('✕ 事件绑定目标不存在:', missing.join(', '));
  process.exit(1);
}
console.log(`DOM_BINDINGS_TEST_OK ${refs.size} 个绑定全部存在`);
