// Run from the isolated demo after commerce.py. Only the product created here is edited.
import assert from 'node:assert/strict'
import {randomUUID} from 'node:crypto'
import {existsSync} from 'node:fs'
import {mkdir,writeFile} from 'node:fs/promises'
import {resolve} from 'node:path'
import {chromium} from 'playwright'

assert.equal(process.env.CH_RUNTIME_ROOT,resolve('..'),'Use the isolated demo runner')
const url='http://127.0.0.1:18742'
assert.deepEqual(await fetch(url+'/api/public/clock').then(r=>r.json()),{fixed:true,now:'2026-06-10T10:00:00'})
const dir='../evidence/screens'
const capture=process.env.CAPTURE==='1'
if(capture)await mkdir(dir,{recursive:true})
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||
  ['/usr/bin/chromium','/usr/bin/google-chrome'].find(existsSync)})
const name='同价权益核对 '+randomUUID().slice(0,8)
const catalog='/api/merchant/1/products'
const steps=[],errors=[]
const button=(p,label)=>p.getByRole('button',{name:label,exact:true}).click()
const field=(p,label)=>p.locator('dialog').getByLabel(label,{exact:true})
const row=p=>p.locator('tbody tr').filter({hasText:name})
const close=p=>p.locator('dialog').waitFor({state:'detached'})
const visible=(p,text)=>p.locator('dialog').getByText(text).first().waitFor()
async function open(route,mobile=false){
  const page=await browser.newPage({locale:'zh-CN',viewport:mobile?{width:390,height:844}:{width:1366,height:860}})
  page.setDefaultTimeout(15000)
  page.on('pageerror',e=>errors.push(e.name))
  await page.goto(url+route)
  return page
}
async function staff(account){
  const page=await open('/merchant/')
  await button(page,account)
  await button(page,'登录')
  await page.getByRole('navigation').getByRole('link',{name:'票卡管理'}).click()
  await page.getByRole('button',{name:'新建票卡'}).waitFor()
  assert.equal(await page.getByLabel('当前门店').inputValue(),'1')
  return page
}
async function post(page,path,label,expected){
  const [r]=await Promise.all([
    page.waitForResponse(res=>new URL(res.url()).pathname===path&&res.request().method()==='POST'),
    button(page,label)
  ])
  assert.equal(r.status(),expected,path)
  steps.push({path,status:r.status(),instance:r.headers()['x-instance'],trace:r.headers()['x-request-id']})
  return r.json()
}
async function screenshot(page,kind){
  if(!capture)return
  await page.locator('.toast').evaluateAll(rows=>rows.forEach(row=>row.click()))
  await page.evaluate(()=>document.fonts.ready)
  await page.screenshot({path:dir+'/revision-'+kind+'.png',animations:'disabled'})
}

try{
  const owner=await staff('owner1')
  await button(owner,'新建票卡')
  await field(owner,'票卡名称').fill(name)
  await field(owner,'类型').selectOption('COUNT')
  await field(owner,'售价 (元)').fill('179')
  await field(owner,'可用次数').fill('5')
  await field(owner,'激活后有效天数').fill('30')
  await owner.locator('dialog').getByRole('checkbox',{name:/江湾馆/}).check()
  const original=await post(owner,catalog,'保存票卡',200)
  assert.deepEqual(original.shopIds,[1,2])
  await close(owner)

  // Two authorized staff accounts and one shopper hold the very same revision.
  const manager=await staff('shop1')
  await button(row(manager),'编辑')
  await field(manager,'激活后有效天数').fill('90')
  const shopper=await open('/#product/'+original.id,true)
  await button(shopper,'登录查询购买资格')
  await shopper.locator('dialog').getByText(/user2/).click()
  await close(shopper)
  await button(shopper,'模拟购买')
  await visible(shopper,'共 5 次')
  await visible(shopper,'江湾馆')

  let payments=0
  shopper.on('request',r=>{
    if(r.method()==='POST'&&new URL(r.url()).pathname==='/api/pay')payments++
  })
  await shopper.evaluate(()=>{
    const original=Storage.prototype.setItem
    Storage.prototype.setItem=function(k,v){
      if(k.startsWith('ch-reference-open-payment-')){
        Storage.prototype.setItem=original
        throw new DOMException('storage full','QuotaExceededError')
      }
      return original.call(this,k,v)
    }
  })
  await button(shopper,'确认模拟支付 ¥179')
  await shopper.getByText(/无法保存支付编号，本次未提交/).first().waitFor()
  assert.equal(payments,0)
  assert.equal(await shopper.getByRole('button',{name:'确认模拟支付 ¥179'}).isEnabled(),true)
  steps.push({storage:'QuotaExceededError',payments})
  console.log('PASS unavailable payment storage sends no POST and leaves the original quote visible')

  await button(row(owner),'编辑')
  await field(owner,'可用次数').fill('3')
  await field(owner,'激活后有效天数').fill('20')
  await owner.locator('dialog').getByRole('checkbox',{name:/江湾馆/}).uncheck()
  const latest=await post(owner,catalog,'保存票卡',200)
  await close(owner)
  assert.equal(latest.revision,original.revision+1)
  assert.equal(latest.price,original.price)
  assert.deepEqual(latest.shopIds,[1])

  await post(manager,catalog,'保存票卡',409)
  await visible(manager,'输入已保留')
  assert.equal(await field(manager,'激活后有效天数').inputValue(),'90')
  await screenshot(manager,'merchant')
  await button(manager,'放弃本次修改并载入最新版本')
  assert.equal(await field(manager,'激活后有效天数').inputValue(),'20')
  assert.equal(await field(manager,'可用次数').inputValue(),'3')

  await post(shopper,'/api/pay','确认模拟支付 ¥179',409)
  assert.equal(payments,1)
  await visible(shopper,'权益已变化')
  await screenshot(shopper,'shopper')
  await button(shopper,'重新查看最新权益')
  await visible(shopper,'共 3 次')
  await visible(shopper,'有效期 20 天')
  assert.equal(await shopper.locator('dialog').getByText(/江湾馆/).count(),0)
  await button(shopper,'关闭')

  // Loading new terms is not consent. Assert zero sales and retire this fixture.
  await field(manager,'在售').uncheck()
  const retired=await post(manager,catalog,'保存票卡',200)
  assert.equal(retired.id,original.id)
  assert.equal(retired.revision,latest.revision+1)
  assert.equal(retired.enabled,false)
  assert.equal(retired.sold,0)
  assert.deepEqual(errors,[])
  if(capture)await writeFile(dir+'/revision.json',JSON.stringify({steps,sold:retired.sold},null,2)+'\n')
  console.log('PASS unchanged price, stale merchant and shopper both receive 409, latest terms reloaded, zero sales')
}finally{
  await browser.close()
}
