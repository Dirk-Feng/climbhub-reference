// Run only on the isolated demo seed. Read NDJSON and assert the DOM independently.
// No preference mutation, payment, booking or merchant calls. CAPTURE never writes V2.
import assert from 'node:assert/strict'
import {existsSync} from 'node:fs'
import {mkdir,writeFile} from 'node:fs/promises'
import {evidenceDir} from './browser-lab.mjs'
import {chromium} from 'playwright'

const port=process.env.CH_WEB_PORT||'18742'
assert.ok(['18742','18752','18753','18757'].includes(port))
const origin='http://127.0.0.1:'+port
const capture=process.env.CAPTURE==='1'
const label=process.env.V21_WEB_RUN||''
assert.match(label,/^[a-z0-9-]{0,40}$/)
const dir=evidenceDir('v21','web')+(label?'/'+label:'')
const arena=process.argv.includes('--arena')
const report={screens:[],checks:[]}
if(!arena){
  const clock=await fetch(origin+'/api/public/clock').then(r=>r.json())
  assert.ok(clock.fixed&&clock.now.startsWith('2026-06-10T10:00'),'请使用固定演示时钟')
  const {mode}=await fetch('http://127.0.0.1:18741/health').then(r=>r.json())
  assert.equal(mode,'offline','请使用默认离线服务')
  Object.assign(report,{clock:clock.now,mode,turns:[]})
}
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||
  ['/usr/bin/chromium','/usr/bin/google-chrome'].find(existsSync)})
report.browser='Chromium '+browser.version()
const failures=[]
const images=new Map()
const note=message=>{report.checks.push(message);console.log('✓',message)}
const click=(root,name)=>root.getByRole('button',{name,exact:true}).click()
async function open(mobile=false){
  const viewport=mobile?{width:390,height:844}:{width:1440,height:1000}
  const page=await browser.newPage({viewport,locale:'zh-CN',isMobile:mobile,hasTouch:mobile})
  page.setDefaultTimeout(35000)
  page.on('pageerror',e=>failures.push(e.name))
  page.on('console',e=>{if(e.text().includes('Vue warn'))failures.push('Vue warning')})
  await page.route('**/api/**',r=>{
    const req=r.request()
    const path=new URL(req.url()).pathname
    if(!arena&&(req.method()==='GET'||req.method()==='POST'&&['/api/login','/api/chat/stream'].includes(path)))return r.continue()
    failures.push('禁止的业务请求 '+path)
    return r.abort()
  })
  if(arena)return page
  // A clone avoids depending on the duration of CDP's stream response cache.
  await page.addInitScript(()=>{
    const send=window.fetch.bind(window)
    window.fetch=async(...args)=>{
      const response=await send(...args)
      if(new URL(response.url).pathname==='/api/chat/stream')window.latestWire=response.clone().text()
      return response
    }
  })
  await page.goto(origin+'/#chat')
  await page.locator('.welcome').waitFor()
  return page
}
async function width(page){
  const size=page.viewportSize()
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth),'页面溢出 '+size.width)
}
async function snap(page,name,position){
  await page.locator('.progress').waitFor({state:'hidden'})
  await page.locator('.toast').evaluateAll(nodes=>nodes.forEach(n=>n.click()))
  await page.evaluate(()=>document.fonts.ready)
  if(position)await position.evaluate(el=>el.scrollIntoView({block:'start'}))
  await width(page)
  assert.equal(images.has(name),false)
  if(capture){
    images.set(name,await page.screenshot({animations:'disabled'}))
    report.screens.push({name,...page.viewportSize(),touch:await page.evaluate(()=>navigator.maxTouchPoints>0)})
  }
}
const response=page=>page.locator('.answer').last()
async function ask(page,action,status='ok'){
  await page.evaluate(()=>{window.latestWire=null})
  const received=page.waitForResponse(origin+'/api/chat/stream')
  if(typeof action==='string'){
    await page.getByLabel('找馆需求').fill(action)
    await click(page,'发送')
  }else await action()
  const wire=await received
  assert.equal(wire.status(),200)
  assert.equal(wire.request().postDataJSON().version,2)
  await page.waitForFunction(()=>!!window.latestWire)
  const stream=(await page.evaluate(()=>window.latestWire)).trim().split('\n').map(line=>JSON.parse(line))
  assert.equal(stream.at(-1).type,'result')
  const {data}=stream.at(-1)
  const {trace,candidates,plan,citations,access}=data
  await page.locator('.turn').last().locator('.answer').waitFor()
  assert.equal(data.mode,'offline')
  assert.equal(trace.status,status,data.answer)
  assert.match(await response(page).locator('.metadata').innerText(),/离线规则/)
  if(!access.allowed)assert.equal(trace.calls.some(c=>c.name==='my_passes'),false)
  await width(page)
  report.turns.push({traceId:trace.id,viewport:page.viewportSize().width,task:trace.task,status:trace.status,
    grant:access.allowed,payment:trace.constraints?.payment,kind:trace.constraints?.kind,
    tools:trace.calls.map(c=>c.name),grounding:trace.grounding,scope:trace.scope,
    selected:data.shopId,options:candidates.length,docs:citations.map(c=>c.doc_id),
    total:plan?.total,sessions:plan?.sessions.map(s=>({date:s.date,shop:s.shopId,
      goal:s.goal,topic:s.topic,supported:s.supported,citationId:s.citationId,
      payment:s.payment,cost:s.cost,remaining:s.remaining}))})
  return data
}
async function signIn(page){
  await click(page,'登录后可授权查询本人次卡')
  await page.locator('dialog').getByText(/user1/).click()
  await page.getByRole('checkbox').check()
}
async function payment(page,rule,kind){
  await click(page,'调整条件')
  const dialog=page.locator('dialog')
  await dialog.getByLabel('调整项').selectOption('payment')
  await dialog.getByLabel('用卡要求').selectOption({label:rule})
  if(kind)await dialog.getByLabel('票卡类型').selectOption({label:kind})
  assert.ok((await dialog.innerText()).includes(kind?rule+kind:'取消用卡条件'))
}
async function offers(){
  const page=await open()
  const current=response(page)
  const denied=await ask(page,'杭州明天下午只去我的次数卡能用的馆。','denied')
  assert.equal(denied.shopId,null)
  assert.match(await current.innerText(),/授权/)
  await signIn(page)
  await click(page,'新对话')
  const check=page.getByRole('checkbox')
  assert.equal(await check.isChecked(),false)
  await check.check()
  await page.getByLabel('工具发现方式').selectOption('discover')
  const first=await ask(page,'我在杭州，明天下午想去抱石，只使用次数卡。')
  assert.equal(first.shopId,2)
  assert.equal(first.trace.constraints.kind,'COUNT')
  assert.equal(first.trace.constraints.payment,'required')
  assert.equal(first.candidates[0].remaining,4)
  assert.match(await current.locator('.jump').innerText(),/预计用后余 4 次/)
  await current.locator('.jump').click()
  await page.getByText(/2026-06-11 15:00 至 2026-06-11 16:00/).first().waitFor()
  await page.locator('.calendar .chosen').waitFor()
  await page.locator('.back').click()
  await current.waitFor()
  assert.ok(await check.isChecked())
  await payment(page,'只使用','时间卡')
  const time=await ask(page,()=>click(page,'更新并查询'),'none')
  assert.equal(time.trace.constraints.kind,'TIME')
  assert.equal(time.candidates.length,0)
  assert.match(await current.innerText(),/时间卡/)
  await snap(page,'unavailable',current)
  await payment(page,'优先使用','时间卡')
  const prefer=await ask(page,()=>click(page,'更新并查询'))
  assert.equal(prefer.trace.constraints.kind,'TIME')
  assert.equal(prefer.trace.constraints.payment,'prefer')
  // Seed has no time pass. The soft preference admits a zero-cost count pass.
  assert.equal(prefer.candidates[0].cost,0)
  assert.equal(prefer.candidates[0].payment,'次卡')
  assert.match(await current.locator('.note').innerText(),/优先用时间卡.*改用次卡/)
  await snap(page,'substitution',current)
  await payment(page,'不限')
  const cancelled=await ask(page,()=>click(page,'更新并查询'))
  assert.equal(cancelled.trace.constraints.payment,'off')
  assert.equal(cancelled.candidates[0].cost,88)
  assert.equal(cancelled.candidates[0].payment,'单次票')
  assert.ok(!cancelled.trace.calls.some(c=>c.name==='my_passes'))
  assert.ok(await check.isChecked())
  const compare=await ask(page,'比较两家岩馆的票价。')
  assert.ok(compare.candidates.length>=2)
  await current.locator('.alternatives summary').click()
  const options=current.locator('.option')
  assert.equal(await options.count(),compare.candidates.length)
  for(const [i,c] of compare.candidates.entries()){
    const text=await options.nth(i).innerText()
    for(const value of [c.name,c.wall,'预计新增 ¥'+c.cost])assert.ok(text.includes(value),value)
  }
  await snap(page,'compare',current)
  const changed=await ask(page,'必须有停车场。')
  assert.equal(changed.shopId,2)
  const diff=await current.locator('.comparison').innerText()
  assert.ok(diff.includes(compare.candidates[0].name)&&diff.includes(changed.candidates[0].name))
  await snap(page,'changed-venue',current)
  await current.locator('.proof summary').click()
  const trace=current.locator('.proof')
  assert.equal(await trace.locator('.params').count(),changed.trace.calls.filter(c=>c.params||c.shopId).length)
  assert.ok(changed.trace.calls.some(c=>c.params))
  assert.ok(changed.trace.scope.days.length)
  assert.match(await trace.innerText(),/召回与筛选/)
  await snap(page,'scope',trace)
  await page.close()
  note('未授权拒绝、卡种切换、必要与优先、取消条件、费用对比、场地差异、详情返回与工具摘要')
}
async function lessons(){
  const page=await open(true)
  const current=response(page)
  await signIn(page)
  const dialogs=page.locator('dialog')
  for(const [technique,doc] of [['圆包握持','sloper'],['换脚','swap'],['捏点','pinch']]){
    if(doc!=='sloper'){
      await click(page,'新对话')
      await page.getByRole('checkbox').check()
    }
    const result=await ask(page,'杭州，稳定 V3，周三和周五晚上安排两场训练，想练'+technique+'，只使用次数卡。')
    const rows=result.plan.sessions
    assert.deepEqual(rows.map(s=>s.remaining),[4,3])
    assert.equal(result.plan.total,0)
    assert.notEqual(rows[0].topic,rows[1].topic)
    for(const [i,item] of rows.entries()){
      const source=result.citations.find(c=>c.id===item.citationId)
      assert.equal(source?.doc_id,doc)
      assert.equal(item.topic,source.section)
      assert.equal(item.exercise,source.text)
      assert.ok(item.supported&&item.goal.includes(technique)&&item.practice.includes('V3'))
      const visible=await current.locator('.itinerary article').nth(i).innerText()
      for(const expected of [item.goal,item.topic,item.practice,item.exercise,item.payment,'余 '+item.remaining+' 次'])
        assert.ok(visible.includes(expected),expected)
      await click(page,'第'+(i+1)+'次练习依据')
      await dialogs.getByText(source.text,{exact:true}).waitFor()
      assert.ok((await dialogs.innerText()).includes(source.id))
      if(doc==='sloper'&&!i){
        await snap(page,'source-touch')
        await click(dialogs,'下一条来源')
        await dialogs.getByText(rows[1].exercise,{exact:true}).waitFor()
        await click(dialogs,'上一条来源')
        await dialogs.getByText(item.exercise,{exact:true}).waitFor()
      }
      await click(page,'关闭')
    }
    if(doc==='sloper'){
      await snap(page,'course-touch',current)
      await click(page,'第2次改期')
      await dialogs.locator('input[type=date]').fill('2026-06-13')
      await dialogs.getByLabel('时段').selectOption({label:'下午'})
      const moved=await ask(page,()=>click(dialogs,'更新并查询'))
      assert.deepEqual(moved.plan.sessions[0],rows[0])
      assert.equal(moved.plan.sessions[1].date,'2026-06-13')
      assert.equal(moved.plan.sessions[1].citationId,rows[1].citationId)
      const changes=await current.locator('.comparison').innerText()
      for(const date of ['2026-06-12','2026-06-13'])assert.ok(changes.includes(date))
      await snap(page,'move-touch',current)
      await click(page,'调整用卡')
      await dialogs.getByLabel('用卡要求').selectOption({label:'不限'})
      await snap(page,'payment-touch')
      const updated=await ask(page,()=>click(dialogs,'更新并查询'))
      assert.equal(updated.plan.total,176)
      assert.ok(updated.plan.sessions.every(s=>s.payment==='单次票'))
      assert.match(await current.locator('.comparison').innerText(),/¥176/)
      await click(current,'查看全部')
      assert.match(await current.locator('.comparison').innerText(),/第 2 场/)
      await snap(page,'fees-touch',current)
    }
  }
  await click(page,'新对话')
  const uncertain=await ask(page,'我在杭州，周三和周五晚上安排两次训练，想练冰镐干攀。')
  assert.ok(uncertain.plan.sessions.every(s=>!s.supported&&!s.citationId))
  assert.equal(await current.locator('.drill').count(),0)
  assert.match(await current.innerText(),/资料不足/)
  await snap(page,'unsupported-touch',current)
  await click(page,'新对话')
  const question=await ask(page,'稳定 V3，缓板小脚点踩不稳，怎么练？')
  assert.ok(question.citations.length>=2)
  await current.locator('.footnote').first().tap()
  await dialogs.getByText(question.citations[0].text,{exact:true}).waitFor()
  await click(page,'关闭')
  for(const w of [320,360,390,430]){
    await page.setViewportSize({width:w,height:844})
    await width(page)
  }
  await click(page,'继续提问')
  assert.ok(await page.getByLabel('找馆需求').evaluate(el=>el===document.activeElement))
  await page.close()
  note('触屏逐场核对三种目标、六段原文、资料不足、改期与用卡前后差异、引用翻页、320 至 430 像素宽度')
}
try{
  if(arena){
    const {review}=await import('./arena-v21.e2e.mjs')
    await review({open,origin,snap,note,click,report,width})
  }else{
    await offers()
    await lessons()
  }
  assert.deepEqual(failures,[])
  if(capture){
    await mkdir(dir,{recursive:true})
    for(const [name,bytes] of images)await writeFile(dir+'/'+name+'.png',bytes)
    await writeFile(dir+(arena?'/arena.json':'/browser.json'),JSON.stringify(report,null,2)+'\n')
  }
}finally{await browser.close()}
