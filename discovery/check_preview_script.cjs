// Run the script returned by the Python integration fixture, with a minimal DOM.
// Only accepts generated test HTML. Never read a private snapshot from disk.
const fs = require('node:fs');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const template = fs.readFileSync(__dirname + '/browser/index.html', 'utf8');
const script = template.split('<script>')[1].split('</script>')[0];
const program = new vm.Script(script);
let total = 0, swapped = 0;
for (const line of fs.readFileSync(0, 'utf8').trim().split('\n')) {
  const {html, expected} = JSON.parse(line);
  assert.equal(html.split('<script>')[1].split('</script>')[0], script);
  const nodes = {
    data: {textContent: html.split('id="data">')[1].split('</script>')[0]},
    list: {replaceChildren(...items) { this.films = items.map(x => x.textContent); }}
  };
  program.runInNewContext({document:{
    getElementById(id) { return nodes[id] ??= {}; },
    createElement() { return {}; }
  }});
  const {list, toggle, detail, meta} = nodes;
  const {titles, swap, window, execution} = expected;
  assert.deepEqual(list.films, titles);
  assert.equal(toggle.disabled, !swap);
  assert.ok(meta.textContent.includes('t'+window) && meta.textContent.includes(execution));
  if (swap) {
    const initial = detail.textContent;
    toggle.onclick();
    assert.deepEqual(list.films, [...titles.slice(0,-1), swap.title]);
    for (const label of [titles.at(-1), swap.title, ...swap.shared, ...swap.unfamiliar])
      assert.ok(detail.textContent.includes(label));
    toggle.onclick();
    assert.deepEqual(list.films, titles);
    assert.equal(detail.textContent, initial);
    swapped++;
  }
  total++;
}
assert.equal(total, 1408);
assert.equal(swapped, 456);
console.log('JS projections', total, 'restores', swapped);
