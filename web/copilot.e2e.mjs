// Local seeded demo only. No replacement responses. Changes user1's demo preferences
// after checking they are empty, and removes the draft on both success and failure.
import assert from 'node:assert/strict'
import {existsSync} from 'node:fs'
import {mkdir,writeFile} from 'node:fs/promises'
import {evidenceDir} from './browser-lab.mjs'
import {chromium} from 'playwright'

const onlyArena=process.argv.includes('--arena')
const port=process.env.CH_WEB_PORT||'18742'
assert.ok(['18742','18752','18753','18757'].includes(port))
const origin='http://127.0.0.1:'+port
const site={}
if(!onlyArena){
  const clock=await fetch(origin+'/api/public/clock').then(r=>r.json())
  assert.ok(clock.fixed&&clock.now.startsWith('2026-06-10T10:00'),'请使用固定时钟的独立演示环境')
  assert.equal((await fetch('http://127.0.0.1:18741/health').then(r=>r.json())).mode,'offline')
  Object.assign(site,{clock:clock.now,mode:'offline',turns:[]})
}
const capture=process.env.CAPTURE==='1',dir=evidenceDir('v2','web')
if(capture)await mkdir(dir,{recursive:true})
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||
  ['/usr/bin/chromium','/usr/bin/google-chrome'].find(existsSync)})
const desktop={width:1440,height:1000},mobile={width:390,height:844}
const result={browser:'Chromium '+browser.version(),...site,screens:[],checks:[]}
const page=await browser.newPage({locale:'zh-CN',viewport:desktop})
page.setDefaultTimeout(20000)
// CDP can discard streamed bodies. Observe a clone without touching the real reader.
await page.addInitScript(()=>{
  const send=window.fetch.bind(window)
  window.fetch=async(...args)=>{
    const response=await send(...args)
    if(new URL(response.url).pathname==='/api/chat/stream')window.latestWire=response.clone().text()
    return response
  }
})
const errors=[]
page.on('pageerror',e=>errors.push(e.name))
page.on('console',e=>{if(e.text().includes('Vue warn'))errors.push('Vue warning')})
const click=(name,root=page)=>root.getByRole('button',{name,exact:true}).click()
const modal=page.locator('dialog')
const answer=page.locator('.answer').last()
const note=message=>{result.checks.push(message);console.log('✓',message)}
async function widthCheck(){
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'page overflow '+page.viewportSize().width)
}
async function snap(name,viewport=desktop,position){
  await page.setViewportSize(viewport)
  await page.locator('.progress').waitFor({state:'hidden'})
  await page.locator('.toast').evaluateAll(nodes=>nodes.forEach(n=>n.click()))
  await page.evaluate(()=>document.fonts.ready)
  if(position)await position.evaluate(el=>el.scrollIntoView({block:'start'}))
  else if(!await modal.count())await page.evaluate(()=>window.scrollTo({top:0}))
  await widthCheck()
  if(capture){
    await page.screenshot({path:dir+'/'+name+'.png',animations:'disabled'})
    result.screens.push({name,...viewport})
  }
}
async function ask(action,expected='ok'){
  await page.evaluate(()=>{window.latestWire=null})
  const res=page.waitForResponse(origin+'/api/chat/stream')
  if(typeof action==='string'){
    await page.getByLabel('找馆需求').fill(action)
    await click('发送')
  }else await action()
  const response=await res
  assert.equal(response.status(),200)
  assert.equal(response.request().postDataJSON().version,2)
  await page.waitForFunction(()=>!!window.latestWire)
  const stream=(await page.evaluate(()=>window.latestWire)).trim().split('\n').map(s=>JSON.parse(s))
  assert.ok(stream.some(event=>event.type==='progress'))
  assert.equal(stream.at(-1).type,'result')
  const data=stream.at(-1).data
  await page.locator('.turn').last().locator('.answer').waitFor()
  assert.equal(data.mode,'offline')
  assert.equal(data.trace.status,expected,data.answer)
  result.turns.push({traceId:data.trace.id,task:data.trace.task,status:data.trace.status,strategy:data.trace.strategy,
    tools:data.trace.calls.map(c=>c.name),citations:data.citations.length,shop:data.shopId,
    cost:data.plan?.total,dates:data.plan?.sessions.map(s=>s.date),authorized:data.access.allowed})
  await widthCheck()
  return data
}
async function preferences(method,action){
  const got=page.waitForResponse(r=>r.url()===origin+'/api/guide/preferences'&&r.request().method()===method)
  await action()
  const res=await got
  assert.equal(res.status(),200,'偏好接口 '+method)
  const saved=await res.json()
  if(method!=='GET')await modal.waitFor({state:'detached'})
  else await modal.getByLabel('稳定水平').waitFor()
  return saved
}

async function knowledge(){
  await page.goto(origin+'/#chat')
  await page.locator('.welcome').waitFor()
  await snap('welcome')
  for(const width of [320,360,430,555,760,820,900,1100,1280]){
    await page.setViewportSize({width,height:850})
    await widthCheck()
  }
  await snap('mobile',mobile)
  const data=await ask(()=>page.locator('.samples button').first().click())
  assert.equal(data.trace.task,'knowledge')
  assert.ok(data.citations.length>=2)
  assert.equal(await answer.locator('.sources button').count(),data.citations.length)
  await snap('technique',mobile,answer)
  await answer.locator('.footnote').first().click()
  await modal.getByText(data.citations[0].text,{exact:true}).waitFor()
  assert.ok((await modal.innerText()).includes(data.citations[0].id))
  await snap('source',mobile)
  await click('关闭')
  await click('新对话')
  await page.getByLabel('工具发现方式').selectOption('discover')
  const joint=await ask(()=>page.locator('.suggest').click())
  assert.equal(joint.trace.task,'joint')
  assert.equal(joint.shopId,1)
  assert.equal(joint.trace.strategy,'discover')
  assert.ok(joint.trace.model[0].tools.includes('discover'))
  assert.ok(joint.citations.length)
  assert.match(await answer.locator('.jump').innerText(),/云栖馆/)
  await snap('joint',desktop)
  const reviews=await ask('看看岩友评价')
  assert.ok(reviews.trace.calls.some(c=>c.name==='discover'))
  assert.ok(reviews.trace.calls.some(c=>c.name==='peer_samples'))
  await answer.locator('.proof summary').click()
  await answer.getByText('实际调用').waitFor()
  await snap('trace',desktop,answer.locator('.proof'))
  await click('查看结构化条件')
  assert.match(await answer.locator('.proof pre').innerText(),/杭州/)
  await click('调整条件')
  await modal.getByLabel('调整项').selectOption('facility')
  const parked=await ask(()=>click('更新并查询',modal))
  assert.equal(parked.shopId,2)
  assert.equal(parked.trace.at,joint.trace.at)
  note('专业练习、引用原文、按需发现、联合找馆及停车条件修改')
}

async function schedule(){
  await click('新对话')
  await click('登录后可授权查询本人次卡')
  await modal.getByText(/user1/).click()
  const check=page.getByRole('checkbox')
  await check.check()
  await page.getByLabel('工具发现方式').selectOption('dynamic')
  const data=await ask(()=>page.locator('.samples button').last().click())
  assert.equal(data.trace.task,'plan')
  assert.ok(data.trace.calls.some(c=>c.name==='my_passes'))
  assert.equal(data.plan.budget,100)
  assert.equal(data.plan.total,0)
  const rows=data.plan.sessions
  assert.deepEqual(rows.map(s=>s.remaining),[4,3,2])
  assert.equal(await answer.locator('.itinerary article').count(),rows.length)
  for(const [i,s] of rows.entries()){
    assert.ok(data.citations.some(c=>c.id===s.citationId))
    const card=await answer.locator('.itinerary article').nth(i).innerText()
    for(const text of [s.wall,s.shop,s.start,s.topic,'¥'+s.cost,'余 '+s.remaining+' 次'])assert.ok(card.includes(text),text)
  }
  await snap('weekly',desktop,answer)
  await snap('schedule-mobile',mobile,answer)
  await answer.locator('.destination').first().click()
  await page.getByText(/2026-06-10 19:00 至 2026-06-10 20:00/).waitFor()
  await page.locator('.calendar .chosen').waitFor()
  await page.locator('.back').click()
  await answer.locator('.itinerary').waitFor()
  assert.ok(await check.isChecked())
  await click('第3次改期')
  await modal.locator('input[type=date]').fill('2026-06-14')
  await modal.getByLabel('时段').selectOption({label:'下午'})
  const changed=await ask(()=>click('更新并查询',modal))
  assert.equal(changed.plan.sessions[2].date,'2026-06-14')
  assert.deepEqual(changed.plan.sessions.slice(0,2),rows.slice(0,2))
  assert.ok(changed.plan.changes.length)
  await snap('rescheduled',desktop,answer)
  await answer.locator('.cost button').click()
  await modal.locator('input[type=number]').fill('0')
  assert.equal((await ask(()=>click('更新并查询',modal))).plan.budget,0)
  assert.equal((await ask('取消预算限制')).plan.budget,null)
  const again=await ask(()=>click('重新规划'))
  assert.ok(again.trace.calls.some(c=>c.name==='confirm_gym'))
  await click('新对话')
  assert.equal(await check.isChecked(),false)
  const denied=await ask('我在杭州，周三和周五晚上练两次脚法，总预算100元。','none')
  assert.equal(denied.plan,null)
  assert.equal(denied.trace.calls.some(c=>c.name==='my_passes'),false)
  assert.match(await answer.innerText(),/预算/)
  note('共享余次、跨页保留、指定场次改期、调整总预算、重新取证及无解提示')
}

async function memory(){
  await page.reload()
  await page.locator('.welcome').waitFor()
  const initial=await preferences('GET',()=>click('攀岩偏好'))
  assert.ok(Object.values(initial).every(v=>v===null||v===false),'请使用偏好为空的独立演示身份 user1')
  await click('关闭')
  const data=await ask('以后帮我记住，稳定 V3，不喜欢大仰角，通常周末下午有空，找馆时最好有停车场。')
  assert.equal(data.suggestedProfile.grade,'V3')
  assert.deepEqual(await preferences('GET',()=>click('核对并保存偏好')),initial)
  assert.equal(await modal.getByLabel('稳定水平').inputValue(),'V3')
  await modal.getByLabel('在对话中使用偏好').check()
  await modal.getByLabel('训练目标').fill('静态平衡')
  await modal.getByLabel('常驻城市').fill('杭州')
  await snap('preferences',mobile)
  await page.setViewportSize(desktop)
  try{
    const saved=await preferences('PUT',()=>click('保存偏好'))
    assert.ok(saved.parking&&saved.avoidOverhang&&saved.enabled)
    assert.equal(saved.city,'杭州')
    await click('新对话')
    const personal=await ask('杭州明天下午想去抱石')
    assert.equal(personal.shopId,2)
    assert.equal(personal.trace.calls.some(c=>c.name==='my_passes'),false)
    assert.deepEqual(await preferences('GET',()=>click('攀岩偏好')),saved)
    await modal.getByLabel('在对话中使用偏好').uncheck()
    await modal.getByLabel('稳定水平').fill('V4')
    const paused=await preferences('PUT',()=>click('保存偏好'))
    assert.equal(paused.enabled,false)
    assert.equal(paused.grade,'V4')
    await click('新对话')
    assert.equal((await ask('杭州明天下午想去抱石')).shopId,1)
  }finally{
    if(await modal.count())await click('关闭')
    await preferences('GET',()=>click('攀岩偏好'))
    await click('删除偏好')
    assert.deepEqual(await preferences('DELETE',()=>click('确认删除')),initial)
    assert.deepEqual(await preferences('GET',()=>click('攀岩偏好')),initial)
    await click('关闭')
  }
  note('保存前无写入，跨对话偏好、编辑、暂停、删除后回读')
}

async function dashboard(){
  const loaded=page.waitForResponse(origin+'/arena-summary.json')
  if(onlyArena){
    page.on('request',req=>{if(new URL(req.url()).pathname.startsWith('/api/'))errors.push('独立看板访问业务接口')})
    await page.goto(origin+'/arena.html')
  }else await page.getByRole('link',{name:'评测看板'}).click()
  const reports=await(await loaded).json()
  await page.locator('.arena .sheet').waitFor()
  const cards=page.locator('.records article')
  const select=page.getByLabel('数据集')
  const tabs=page.locator('.tabs button')
  const labels=await tabs.allTextContents()
  assert.equal(labels.length,5)
  const rates=async values=>{
    assert.deepEqual(await cards.locator('strong').allTextContents(),values.map(x=>(100*x).toFixed(1)+'%'))
    await widthCheck()
  }
  if(onlyArena){
    assert.ok(reports.rag.some(r=>r.split==='holdout'),'缺少检索留出集汇总')
    assert.ok(reports.agent.some(g=>g.path==='arena'&&g.runs.some(r=>r.split==='holdout')),'缺少 Agent 留出集汇总')
    await tabs.first().click()
    for(const split of ['holdout','dev']){
      await select.selectOption(split)
      for(const method of ['heading','fixed']){
        await page.getByLabel('切分策略').selectOption(method)
        const subset=reports.rag.filter(r=>r.split===split&&r.chunking===method)
        await rates(subset.map(r=>r.recall5))
        if(split==='holdout'&&method==='heading'&&subset.length)await snap('retrieval',desktop,page.locator('.tabs'))
      }
    }
    result.ragRows=reports.rag.length
    result.agentRuns=[]
    for(const [i,g] of reports.agent.entries()){
      const record=page.getByLabel('实验记录')
      await tabs.nth(1).click()
      await record.selectOption(String(i))
      for(const split of new Set(g.runs.map(r=>r.split))){
        await select.selectOption(split)
        for(const [n,experiment] of ['B','C','D','E'].entries()){
          await tabs.nth(1+n).click()
          const subset=g.runs.filter(r=>r.split===split&&r.experiment===experiment)
          await rates(subset.map(r=>r.passed/r.n))
          if(subset.length&&experiment==='B'){
            await cards.first().locator('summary').click()
            assert.ok((await cards.first().locator('details').getAttribute('open'))!=null)
            if(g.model!=='offline'){
              const warning=await cards.first().locator('.notice').innerText()
              assert.ok(warning.includes('降级'))
              if(!subset[0].providerOnly?.[1])assert.ok(warning.includes('无法判断模型表现'))
            }
            if(g.path==='arena'&&split==='holdout')await snap('arena',desktop,page.locator('.arena'))
            if(g.path==='arena/local')await snap('local',desktop,page.locator('.tabs'))
            if(g.path==='checks/local-retest')await snap('local-retest',desktop,page.locator('.tabs'))
            await page.setViewportSize(mobile)
            await widthCheck()
            await page.setViewportSize(desktop)
          }
        }
      }
      result.agentRuns.push({path:g.path,rows:g.runs.length,mode:g.model})
    }
    note('逐组核对汇总文件与显示百分比、检查模型降级标注与手机宽度')
    return
  }
  await page.getByRole('link',{name:'返回助手'}).click()
  await answer.waitFor()
  note('评测入口与返回助手')
}

try{
  if(!onlyArena){
    await knowledge()
    await schedule()
    await memory()
  }
  await dashboard()
  assert.deepEqual(errors,[])
  if(capture)await writeFile(dir+(onlyArena?'/dashboard.json':'/browser.json'),JSON.stringify(result,null,2)+'\n')
}finally{await browser.close()}
