import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
const base = 'http://127.0.0.1:'+(process.env.PORT||18765)
const get = async uid => {
  const r=await fetch(base+'/api/'+uid)
  assert.equal(r.status,200)
  return r.json()
}
const html=await (await fetch(base)).text()
assert.equal(html,readFileSync('service/index.html','utf8'))
new Function(html.split('<script>')[1].split('</script>')[0])
const [meta,users,,cold,n]=await get(0)
assert.equal(n,0)
assert.equal(cold.length,10)
assert.ok(cold.every(x=>x[0]==='popular'))
assert.ok(users.length>0)
const sample=[users[0],users[Math.floor(users.length/2)],users.at(-1)]
for (const u of sample){
  const [version,,history,lists,count]=await get(u)
  assert.deepEqual(version,meta)
  assert.equal(history.length,Math.min(count,30))
  for(const kind of ['als','popular']){
    const rows=lists.filter(x=>x[0]===kind)
    assert.equal(rows.length,10)
    assert.equal(new Set(rows.map(x=>x[2])).size,10)
    rows.forEach(([k,pos,id,title,g,value],i)=>{
      assert.equal(pos,i+1)
      assert.ok(title && !history.some(x=>x[0]===id))
      if(i) assert.ok(value<=rows[i-1][5])
    })
  }
}
assert.equal((await get(999999))[3].length,0)
assert.equal((await fetch(base+'/api/invalid')).status,404)
console.log('PASS',meta.run,users.length,sample,'cold, missing, invalid, ordering')
