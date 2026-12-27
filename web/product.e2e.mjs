// Independent checks on the isolated demo. The platform case prepares its own order.
import assert from 'node:assert/strict'
import {existsSync} from 'node:fs'
import {mkdir,writeFile} from 'node:fs/promises'
import {chromium} from 'playwright'
import {evidenceDir,preparedOrder,runCases,runId,webOrigin} from './browser-lab.mjs'

const url=webOrigin()
const clock=await fetch(url+'/api/public/clock').then(r=>r.json())
assert.ok(clock.fixed && clock.now.startsWith('2026-06-10T10:00'))
const dir=evidenceDir('round3','screens'), capture=process.env.CAPTURE==='1'
if(capture)await mkdir(dir,{recursive:true})
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||
  ['/usr/bin/chromium','/usr/bin/google-chrome'].find(existsSync)})
const checks={runId,passed:false,cases:{},browser:'Chromium '+browser.version(),mode:'offline',screens:[],chat:[]}
const errors=[]
const mobile={width:390,height:844},desktop={width:1440,height:960}
const click=(p,name)=>p.getByRole('button',{name,exact:true}).click()
const nav=(p,name)=>p.getByRole('navigation').getByRole('link',{name,exact:true}).click()
async function open(path,viewport=desktop){
  const p=await browser.newPage({locale:'zh-CN',viewport})
  p.setDefaultTimeout(14000)
  p.on('pageerror',e=>errors.push(e.message))
  p.on('console',e=>{if(e.type()==='warning'&&e.text().includes('Vue warn'))errors.push('Vue warning')})
  await p.goto(url+path)
  return p
}
async function snap(p,name){
  await p.locator('.progress').waitFor({state:'hidden'})
  await p.locator('.toast').evaluateAll(nodes=>nodes.forEach(n=>n.click()))
  await p.evaluate(()=>document.fonts.ready)
  assert.ok(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),name+' overflow')
  if(capture){
    await p.screenshot({path:dir+'/'+name+'.png',animations:'disabled'})
    checks.screens.push({name,...p.viewportSize()})
  }
  console.log('✓',name)
}
async function sign(p,account){
  await click(p,account)
  await click(p,'登录')
  await p.locator('.admin nav').waitFor()
}
async function discovery(){
  const p=await open('/',mobile)
  await p.locator('.venue').first().waitFor()
  await snap(p,'explore-mobile')
  await click(p,'对比岩馆')
  const compare=p.getByRole('dialog',{name:'对比岩馆'})
  const columns=compare.locator('article')
  assert.equal(await columns.count(),2)
  const names=await columns.locator('h3').allTextContents()
  assert.deepEqual(names,await p.locator('.venue h3').allTextContents().then(items=>items.slice(0,2)))
  await compare.getByLabel('左侧岩馆').selectOption('1')
  assert.deepEqual(await columns.locator('h3').allTextContents(),names.reverse())
  await snap(p,'compare-mobile')
  await click(compare,'关闭')
  await p.setViewportSize(desktop)
  await snap(p,'explore-desktop')
  await click(p,'位置图')
  await click(p,'下一家')
  await p.locator('.pick').filter({hasText:'江湾馆'}).waitFor()
  await p.locator('.map-view').evaluate(el=>el.scrollIntoView({block:'center'}))
  await snap(p,'location')
  await p.locator('.pick').click()
  await p.getByText('潮汐垂壁').first().waitFor()
  await p.locator('.back').click()
  await p.locator('.pick').filter({hasText:'江湾馆'}).waitFor()
  await click(p,'列表')
  await p.setViewportSize(mobile)
  await click(p,'筛选')
  await click(p,'明天 14:00–17:00')
  await p.getByLabel('设施',{exact:true}).fill('淋浴、停车场')
  await p.getByLabel('单次票上限 (元)').fill('100')
  await click(p,'查找岩馆')
  await p.locator('.venue').filter({hasText:'江湾馆'}).waitFor()
  assert.equal(await p.locator('.venue').count(),1)
  await p.locator('.venue').click()
  await p.getByText(/2026-06-11 14:00 至 2026-06-11 17:00/).first().waitFor()
  await snap(p,'detail')
  const [day]=await Promise.all([
    p.waitForResponse(r=>new URL(r.url()).pathname==='/api/public/shops/2'),
    p.getByRole('button',{name:/^2026-06-12 计划开放/}).click()
  ])
  assert.equal(day.status(),200)
  assert.equal(new URL(day.url()).searchParams.get('until'),'2026-06-12T17:00')
  await p.getByText(/2026-06-12 14:00 至 2026-06-12 17:00/).waitFor()
  await p.locator('.calendar').evaluate(el=>el.scrollIntoView({block:'start'}))
  await snap(p,'calendar')
  await nav(p,'票卡商城')
  await p.locator('.good').first().waitFor()
  await snap(p,'market')
  await click(p,'下一个活动')
  await p.locator('.controls small').filter({hasText:/2 \/ /}).waitFor()
  await click(p,'次数卡')
  await p.locator('.good').first().waitFor()
  assert.ok((await p.locator('.good p').allTextContents()).every(t=>/^\d+ 次 ·/.test(t)))
  await p.close()
}
async function guide(){
  assert.equal((await fetch('http://127.0.0.1:18741/health').then(r=>r.json())).mode,'offline')
  const p=await open('/#chat',mobile)
  await p.getByLabel('助手版本').selectOption('1')
  await click(p,'登录后可授权查询本人次卡')
  await p.getByText(/user1/).click()
  const check=p.getByRole('checkbox')
  // Read the wire result and verify the actual DOM independently. Do not persist conversation IDs.
  await p.evaluate(()=>{
    const send=window.fetch.bind(window)
    window.fetch=async(...args)=>{
      const response=await send(...args)
      if(new URL(response.url).pathname==='/api/chat/stream')window.finalEvent=response.clone().text()
      return response
    }
  })
  let thread
  async function ask(text,status,shopId,allowed) {
    await p.getByLabel('找馆需求').fill(text)
    await click(p,'发送')
    await p.locator('.answer').nth(checks.chat.length).waitFor()
    const data=await p.evaluate(async()=>JSON.parse((await window.finalEvent).trim().split('\n').at(-1)).data)
    assert.equal(data.mode,'offline')
    thread??=data.conversationId
    assert.equal(data.conversationId,thread)
    assert.equal(data.shopId,shopId,text+' '+data.answer)
    assert.equal(data.trace.status,status,text)
    assert.equal(await check.isChecked(),allowed)
    assert.equal(data.access.allowed,allowed)
    const tools=data.trace.calls.map(c=>c.name)
    assert.equal(tools.includes('my_passes'),allowed)
    const answer=p.locator('.answer').last()
    if(shopId){
      const jump=answer.locator('.jump')
      assert.match(await jump.innerText(),shopId===1?/云栖馆/:/江湾馆/)
      assert.match(await jump.innerText(),/09:00–22:00/)
    }
    if(status==='denied')assert.match(await answer.innerText(),/授权/)
    checks.chat.push({text,status,shopId,allowed,tools,instance:data.trace.instance,traceId:data.trace.id})
  }
  await check.check()
  await ask('杭州明天下午有哪些我的次卡能用的岩馆？','ok',2,true)
  await ask('不再查询我的次卡','clarify',null,false)
  await p.getByText(/已停止读取次卡/).waitFor()
  await ask('清空找馆条件','clarify',null,false)
  await ask('杭州明天下午抱石预算100元','ok',1,false)
  await ask('如果只考虑我现有次卡可以使用的馆呢？','denied',null,false)
  await snap(p,'consent')
  await check.check()
  await ask('重新授权','ok',2,true)
  await ask('那改成后天下午呢？','ok',2,true)
  await snap(p,'recommendation')
  await p.locator('.jump').last().click()
  await p.getByText(/2026-06-12 15:00/).first().waitFor()
  await p.locator('.back').click()
  assert.equal(await check.isChecked(),true)
  await check.uncheck()
  await ask('杭州明天下午抱石','ok',1,false)
  await click(p,'新对话')
  await p.setViewportSize(desktop)
  await p.locator('.suggest').click()
  await p.locator('.jump').first().waitFor()
  await snap(p,'assistant')
  await nav(p,'我的')
  await p.getByText('到店记录与评价').click()
  await p.getByRole('heading',{name:'到店与评价'}).waitFor()
  await p.getByText(/全部票卡 ·/).click()
  await p.locator('.pass progress').first().waitFor()
  await p.setViewportSize(mobile)
  await snap(p,'passes')
  await p.locator('.profile').click()
  await click(p,'退出登录')
  await p.locator('.venue').first().waitFor()
  await p.close()
}
async function merchant(){
  const p=await open('/merchant/')
  await sign(p,'owner1')
  await p.getByLabel('当前门店').selectOption('2')
  await p.getByLabel('搜索类型').selectOption('CARD')
  await p.getByPlaceholder('会员名、会员编号或卡号').fill('1')
  await click(p,'查找会员')
  await p.locator('.target').filter({hasText:'江湾限定'}).waitFor()
  await snap(p,'merchant')
  await click(p,'退出')
  await p.locator('.auth').waitFor()
  await p.close()
}
async function platform(){
  const fixture=checks.fixture=await preparedOrder()
  const p=await open('/platform/')
  await sign(p,'platform')
  await p.locator('a[href="#shops/org/1"]').click()
  await p.locator('a[href="#transactions/shop/1"]').waitFor()
  assert.equal(await p.locator('a[href="#transactions/shop/4"]').count(),0)
  await snap(p,'platform')
  await p.getByRole('link',{name:'shop1',exact:true}).click()
  await p.locator('tbody tr').filter({hasText:'shop1'}).waitFor()
  assert.equal(await p.locator('tbody tr').count(),1)
  const [response]=await Promise.all([
    p.waitForResponse(r=>new URL(r.url()).pathname==='/api/platform/orders'),
    nav(p,'模拟交易')
  ])
  const {items}=await response.json()
  const order=items.find(o=>o.id===fixture.orderId)
  assert.ok(order,'平台订单页没有本用例刚创建的普通订单')
  assert.equal(order.cardId,fixture.cardId)
  const path='#operations/order/'+order.id
  const [events]=await Promise.all([
    p.waitForResponse(r=>r.url().includes('/api/platform/events?orderId='+order.id)),
    p.locator('a[href="'+path+'"]').click()
  ])
  assert.equal(events.status(),200)
  const data=await events.json()
  assert.equal(data.order.orderId,order.id)
  assert.equal(data.order.cardId,order.cardId)
  assert.equal(data.order.shopId,order.shopId)
  assert.equal(data.order.price,order.price)
  assert.equal(data.order.day,order.purchasedAt.slice(0,10))
  assert.ok(data.order.reportAmount>=order.price&&data.order.reportOrders>=1)
  assert.ok(data.order.noticeId)
  assert.equal(data.delivered,2)
  assert.deepEqual(data.events.map(e=>e.kind).sort(),['NOTICE','REPORT'])
  assert.ok(data.events.every(e=>e.orderId===order.id&&e.status==='DONE'))
  checks.delivery=data
  await p.getByText('查看原订单 →').waitFor()
  await snap(p,'order-impact')
  await p.getByText('查看原订单 →').click()
  await p.locator('tbody a[href="'+path+'"]').waitFor()
  assert.equal(await p.locator('tbody tr').count(),1)
  await nav(p,'消息与运行监控')
  await p.getByLabel('筛选本页事件').fill('1')
  await click(p,'按订单精确查')
  await p.getByText(/本单没有投递记录/).waitFor()
  assert.equal(await p.locator('tbody tr').count(),0)
  await click(p,'退出')
  await p.locator('.auth').waitFor()
  await p.close()
}
function isolated(action){
  return async()=>{
    const start=errors.length
    try{
      await action()
    }finally{
      // A timed-out guide page must not keep issuing requests during the platform case.
      await Promise.all(browser.contexts().map(context=>context.close()))
    }
    assert.deepEqual(errors.slice(start),[])
  }
}
try {
  await runCases({
    discovery:isolated(discovery),guide:isolated(guide),
    merchant:isolated(merchant),platform:isolated(platform)
  },checks.cases)
  assert.deepEqual(errors,[])
  checks.passed=true
} finally {
  await browser.close()
  if(capture){
    const file=checks.passed?'checks.json':'checks-failed.json'
    await writeFile(dir+'/'+file,JSON.stringify(checks,null,2)+'\n')
  }
}
