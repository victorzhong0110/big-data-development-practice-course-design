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
