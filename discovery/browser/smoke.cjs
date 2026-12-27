// Exercise the actual inline script without layout, browser events or networking.
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const html = fs.readFileSync(__dirname + '/index.html', 'utf8');
const data = JSON.parse(html.split('id="data">')[1].split('</script>')[0]);
const script = html.split('<script>')[1].split('</script>')[0];
function mount(input) {
  const nodes = {data:{textContent:JSON.stringify(input)}, list:{
    replaceChildren(...items) { this.items = items.map(x => x.textContent); }
  }};
  vm.runInNewContext(script, {document:{
    getElementById(id) { return nodes[id] ??= {}; },
    createElement() { return {}; }
  }});
  return nodes;
}
const ui = mount(data);
assert.deepEqual(ui.list.items, data.titles);
for (let i = 0; i < 100; i++) {
  ui.toggle.onclick();
  assert.deepEqual(ui.list.items, [...data.titles.slice(0,-1), data.swap.title]);
  assert.ok(ui.detail.textContent.includes(data.titles.at(-1)));
  ui.toggle.onclick();
  assert.deepEqual(ui.list.items, data.titles);
}
for (const titles of [[], ['原片']]) {
  const page = mount({...data, titles, swap:null});
  assert.ok(page.toggle.disabled);
  assert.deepEqual(page.list.items, titles);
}
console.log('100 swaps and restores, empty and unavailable passed');

// Exercise the renderer-to-page boundary using the HTML actually returned by Python.
const {execFileSync} = require('node:child_process');
const pages = JSON.parse(execFileSync(process.env.PYTHON || 'python3', ['-c', `
from test_browser import Fixture, render
import json
titles = {1:"隐藏", 2:"原片", 3:"</script><b>片名</b>", 4:"多余"}
print(json.dumps([render(Fixture(trial=(3,)), titles, iter([1])),
                  render(Fixture((), ()), titles),
                  render(Fixture((2,), (2,)), titles)]))
`], {cwd: __dirname, encoding: 'utf8'}));
const [short, empty, noMatch] = pages.map(page => {
  assert.equal(page.split('<script>')[1].split('</script>')[0], script);
  return mount(JSON.parse(page.split('id="data">')[1].split('</script>')[0]));
});
assert.deepEqual(short.list.items, ['原片']);
assert.equal(short.toggle.disabled, false);
short.toggle.onclick();
assert.deepEqual(short.list.items, ['</script><b>片名</b>']);
assert.ok(short.detail.textContent.includes('科幻'));
short.toggle.onclick();
assert.deepEqual(short.list.items, ['原片']);
assert.ok(empty.toggle.disabled && noMatch.toggle.disabled);
assert.deepEqual(empty.list.items, []);
assert.deepEqual(noMatch.list.items, ['原片']);
assert.notEqual(empty.detail.textContent, noMatch.detail.textContent);
console.log('3 Python-rendered fixtures passed');
