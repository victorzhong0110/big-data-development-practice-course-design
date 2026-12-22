import assert from 'node:assert/strict'
import {randomUUID} from 'node:crypto'
const origin='http://127.0.0.1:18767'
async function api(path,params){
 const r=await fetch(origin+path,params?{method:'POST',headers:{'X-MovieLab':'1'},body:new URLSearchParams(params)}:{})
 assert.ok(r.ok,path);return r.json()
}
const feed=(uid,mode='C',l=0.5)=>api('/feed?uid='+uid+'&mode='+mode+'&lambda='+l+'&lang=zh')
const ids=list=>list.map(x=>x[0][0])
const {users}=await api('/meta')
for(const uid of [users[0],users[300],users[900],users.at(-1)]){
 const a=await feed(uid,'A'),b=await feed(uid,'B'),c=await feed(uid)
 assert.deepEqual(ids(a.list),ids(b.list))
 assert.deepEqual(ids(c.als),ids(c.exact))
 assert.ok(c.list.some(x=>x[2].startsWith('池外'))||c.size>100)
}
let uid=users[0], a=await feed(uid,'B'),id=ids(a.list)[0],k=randomUUID()
for(let i=0;i<2;i++)await api('/vote',{uid,id,value:5,k})
let b=await feed(uid,'B')
assert.equal(b.feedback,1);assert.ok(!ids(b.list).includes(id))
assert.ok((await feed(uid)).list.some(x=>x[2]==='反馈 · 邻居'))
await api('/vote',{uid,id:0,value:0,k:randomUUID()})
assert.deepEqual(ids((await feed(uid,'B')).list),ids(a.list))
const title='临时测试-'+randomUUID()
await api('/add',{title:'未上映-'+title,genres:'Drama',lang:'zh',date:'2099-01-01'})
const entry={title,genres:'Drama|Mystery',lang:'zh',date:'2020-01-01'}
await api('/add',entry);await api('/add',entry)
const demo=await feed(uid)
assert.equal(demo.newfilms.filter(x=>x[0][1]===title).length,1)
assert.ok(demo.list.some(x=>x[2]==='新片探索'))
assert.ok(!demo.newfilms.some(x=>x[0][1]==='未上映-'+title))
assert.ok((await feed(0)).list.some(x=>x[2]==='新片探索'))
const film=demo.newfilms.find(x=>x[0][1]===title)[0]
await api('/vote',{uid,id:film[0],value:5,k:randomUUID()})
assert.ok(!(await feed(uid)).newfilms.some(x=>x[0][1]===title))
assert.equal((await feed(0)).newfilms.find(x=>x[0][1]===title)[0][3],1)
await api('/vote',{uid,id:0,value:0,k:randomUUID()})
assert.equal((await feed(0)).newfilms.find(x=>x[0][1]===title)[0][3],0)
console.log('PASS aligned, exact, extension, feedback, duplicate, reset, add, scheduled, cold, unseen')
