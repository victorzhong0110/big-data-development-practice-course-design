import {spawn} from 'node:child_process'
import {mkdtempSync,rmSync} from 'node:fs'
import {setTimeout as sleep} from 'node:timers/promises'
import {once} from 'node:events'
import {resolve} from 'node:path'
import assert from 'node:assert/strict'
const dir=mkdtempSync(resolve('../tmp/ui-check-'))
const proc=spawn('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',['--headless','--no-first-run','--disable-sync','--disable-gpu','--disable-background-networking','--disable-crash-reporter','--disable-component-update','--remote-debugging-pipe','--user-data-dir='+dir],{stdio:['ignore','ignore','ignore','pipe','pipe']})
let id=0, sessionId,buf='',pending=new Map()
proc.stdio[4].setEncoding('utf8').on('data',s=>{let a=(buf+s).split('\0');buf=a.pop();for(let x of a){let m=JSON.parse(x);if(pending.has(m.id)){pending.get(m.id)(m.result);pending.delete(m.id)}}})
function call(method,params={}){return new Promise(resolve=>{pending.set(++id,resolve);proc.stdio[3].write(JSON.stringify({id,method,params,sessionId})+'\0')})}
async function run(expression){let v=await call('Runtime.evaluate',{expression,returnByValue:true});if(v.exceptionDetails)throw Error(expression);return v.result.value}
async function waitFor(x){for(let i=0;i<100;i++){if(await run(x))return;await sleep(100)}throw Error(x)}
const ended=once(proc,'exit')
const timer=setTimeout(()=>{
  process.exitCode=1
  proc.kill()
  for(const done of pending.values())done(null)
},60000)
try{
const {targetId}=await call('Target.createTarget',{url:'about:blank'})
sessionId=(await call('Target.attachToTarget',{targetId,flatten:true})).sessionId
await call('Page.navigate',{url:'http://127.0.0.1:18767/'})
await waitFor("document.querySelectorAll('#top button').length===10")
await run("document.querySelector('#open').click(); document.querySelector('[name=title]').value='浏览器上架测试'; document.querySelector('#types input').click(); document.querySelector('#add').requestSubmit()")
await waitFor("document.querySelector('#fresh').textContent.includes('浏览器上架测试')")
await run("document.querySelector('#top button').click();document.querySelector('#stars button:last-child').click()")
await waitFor("document.querySelector('#toast').textContent.includes('已记录')")
await run("document.querySelector('#reset').click()")
await waitFor("document.querySelector('#toast').textContent.includes('复位')")
await run("document.querySelector('[data-mode=B]').click()")
await waitFor("document.querySelector('#recTitle').textContent==='候选池内重排'")
await run("document.querySelector('#charts').click()")
await waitFor("!document.querySelector('#lab').hidden")
console.log('PASS desktop interaction')
await call('Emulation.setDeviceMetricsOverride',{width:390,height:844,deviceScaleFactor:1,mobile:true})
console.log('mobile width',await run("document.documentElement.scrollWidth"))
await run("document.querySelector('#home').click();document.querySelector('#guest').click()")
await waitFor("document.querySelector('#hint').textContent.includes('热门榜')")
console.log('PASS mobile guest width',await run("document.documentElement.scrollWidth"))
assert.ok(await run("document.documentElement.scrollWidth<=390"))
}finally{
 clearTimeout(timer)
 if(proc.exitCode===null && proc.signalCode===null)proc.kill()
 await ended
 rmSync(dir,{recursive:true,force:true,maxRetries:5,retryDelay:300})
}
