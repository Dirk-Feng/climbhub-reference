// Only the owned V1.1 supervisor may open this mutating test.
import assert from 'node:assert/strict'
import {existsSync} from 'node:fs'
import {mkdir,writeFile} from 'node:fs/promises'
import {evidenceDir,runId,webOrigin,preparedOrder} from './browser-lab.mjs'
import {chromium} from 'playwright'

const url=webOrigin()
const clock=await fetch(url+'/api/public/clock').then(r=>r.json())
assert.ok(clock.fixed&&clock.now.startsWith('2026-06-10T10:00'))
const capture=process.env.CAPTURE==='1',dir=evidenceDir('screens')
if(capture)await mkdir(dir,{recursive:true})
const fixture=await preparedOrder()
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||
  ['/usr/bin/chromium','/usr/bin/google-chrome'].find(existsSync)})
const p=await browser.newPage({locale:'zh-CN',viewport:{width:1500,height:1050}})
const errors=[]
p.on('pageerror',e=>errors.push(e.message))
p.setDefaultTimeout(15000)
const click=name=>p.getByRole('button',{name,exact:true}).click()
async function response(action,path,params={}){
  const [result]=await Promise.all([p.waitForResponse(r=>{
    const u=new URL(r.url())
    return u.pathname===path&&Object.entries(params).every(([k,v])=>u.searchParams.get(k)===v)
  }),action()])
  assert.equal(result.status(),200)
  const data=await result.json()
  if(path==='/api/platform/events')assert.equal(data.partial,false)
  return data
}
async function snap(name){
  await p.locator('.progress').waitFor({state:'hidden'})
  await p.evaluate(()=>document.fonts.ready)
  assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),name+' overflow')
  if(capture)await p.screenshot({path:dir+'/'+name+'.png',animations:'disabled'})
}
try {
  await p.goto(url+'/platform/')
  await click('platform')
  await click('登录')
  const route='/api/platform/events'
  const initial=await response(()=>p.getByRole('link',{name:'消息与运行监控'}).click(),route)
  assert.ok(initial.delivered>=2)
  const pending=await response(()=>click('查看待发送事件'),route,{status:'PENDING'})
  assert.ok(pending.events.every(e=>e.status==='PENDING'))
  await response(()=>click('查看已消费事件'),route,{status:'DONE'})
  const reports=await response(()=>p.getByLabel('事件类型').selectOption('REPORT'),route,{kind:'REPORT',status:'DONE'})
  assert.ok(reports.events.length>0&&reports.events.every(e=>e.kind==='REPORT'&&e.receiver))
  await p.locator('tbody').getByText('经营统计',{exact:true}).first().waitFor()
  await snap('event-filters')
  assert.ok(reports.events.some(e=>e.orderId===fixture.orderId))
  const orderId=String(fixture.orderId)
  const order=await response(()=>p.locator('tbody a[href="#operations/order/'+orderId+'"]').click(),route,{orderId})
  assert.equal(order.events.length,2)
  assert.equal(order.order.cardId,fixture.cardId)
  assert.ok(order.events.every(e=>e.orderId===fixture.orderId&&e.status==='DONE'))
  const report='/api/platform/reports/'+order.order.shopId
  const check=await response(()=>click('核对日报'),report+'/check',{day:order.order.day})
  assert.ok(check.consistent)
  await p.getByText('已入账金额与笔数一致').waitFor()
  await snap('report-check')
  const rebuilt=await response(()=>click('确认重建日报'),report+'/rebuild',{day:order.order.day})
  assert.deepEqual(rebuilt.after,check.expected)
  await p.getByText(/重建前.*重建后/).waitFor()
  assert.deepEqual(errors,[])
  const checks={runId,fixture,browser:browser.version(),pending:pending.pending,delivered:reports.delivered,orderId,check,rebuilt}
  if(capture)await writeFile(dir+'/events.json',JSON.stringify(checks,null,2)+'\n')
  console.log('PASS server-side event filters, order drill-down, report check and audited rebuild',checks)
} finally {
  await browser.close()
}
