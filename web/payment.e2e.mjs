// A fresh tab loses sessionStorage. The buyer must sign in again and query the original number.
import assert from 'node:assert/strict'
import {existsSync} from 'node:fs'
import {mkdir,writeFile} from 'node:fs/promises'
import {chromium} from 'playwright'
import {evidenceDir,runId,webOrigin} from './browser-lab.mjs'

const url=webOrigin()
assert.deepEqual(await fetch(url+'/api/public/clock').then(r=>r.json()),{fixed:true,now:'2026-06-10T10:00:00'})
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||
  ['/usr/bin/chromium','/usr/bin/google-chrome'].find(existsSync)})
const button=(p,name)=>p.getByRole('button',{name,exact:true}).click()
const pending='有一笔模拟支付待确认 · 查询结果'
try {
  const context=await browser.newContext({locale:'zh-CN'})
  context.setDefaultTimeout(15000)
  let payments=0
  context.on('request',r=>{if(r.url()===url+'/api/pay')payments++})
  async function login(account){
    const page=await context.newPage()
    await page.goto(url+'/')
    await button(page,'模拟登录')
    await page.getByText(new RegExp(account)).click()
    await page.locator('dialog').waitFor({state:'detached'})
    return page
  }
  const first=await login('user2')
  await first.locator('.venue').filter({hasText:'云栖馆'}).click()
  await button(first.locator('.divided').filter({hasText:'5 次卡'}).first(),'模拟购票')
  let id, issued
  await first.route(url+'/api/pay',async route=>{
    id=route.request().postDataJSON().requestId
    const response=await route.fetch()
    if(response.ok())issued=(await response.json()).card
    await route.abort('connectionreset')
  },{times:1})
  await button(first,'确认模拟支付 ¥368')
  await first.getByText(/上次请求尚未确认/).waitFor()
  assert.ok(issued?.orderId && issued.remaining===5 && id)
  await first.close()
  const other=await login('user1')
  assert.equal(await other.getByText(pending).count(),0)
  await other.close()
  const returned=await login('user2')
  const [receipt]=await Promise.all([
    returned.waitForResponse(r=>r.url()===url+'/api/orders/request/'+id),
    button(returned,pending)
  ])
  assert.equal(receipt.status(),200)
  assert.deepEqual((await receipt.json()).card,issued)
  await returned.getByText('已查到原交易，不重复扣款').waitFor()
  await returned.getByText('订单 #'+issued.orderId+' · 卡号 #'+issued.id).waitFor()
  assert.equal(payments,1)
  assert.equal(await returned.evaluate(()=>Object.keys(localStorage).some(k=>k.startsWith('ch-reference-open-payment-'))),false)
  const proof={runId,payments,order:issued.orderId,card:issued.id,recoveredByOriginalRequest:true}
  if(process.env.CAPTURE==='1'){
    const dir=evidenceDir('screens')
    await mkdir(dir,{recursive:true})
    await writeFile(dir+'/payment.json',JSON.stringify(proof,null,2)+'\n')
  }
  console.log('PASS payment after tab close and account switch',proof)
} finally {
  await browser.close()
}
