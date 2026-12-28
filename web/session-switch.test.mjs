// Offline timing tests against the built Vue app. The real lifecycle runs in e2e.mjs.
import assert from 'node:assert/strict'
import {existsSync} from 'node:fs'
import test from 'node:test'
import {chromium} from 'playwright'

async function fixture(t,path,api){
  assert.ok(existsSync('dist/index.html'),'npm run build before running session-switch.test.mjs')
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||
    ['/usr/bin/chromium','/usr/bin/google-chrome'].find(existsSync)})
  t.after(()=>browser.close())
  const page=await browser.newPage({viewport:{width:390,height:844}})
  page.setDefaultTimeout(10000)
  const errors=[]
  page.on('pageerror',e=>errors.push(e.message))
  await page.route('**/*',route=>{
    const req=route.request()
    const name=new URL(req.url()).pathname
    if(name==='/api/public/clock')return route.fulfill({json:{fixed:true,now:'2026-06-10T10:00:00'}})
    if(name.startsWith('/api/'))return api(name,route,req)
    return route.fulfill({path:'dist'+(name.endsWith('/')?'/index.html':name)})
  })
  await page.goto('http://127.0.0.1'+path)
  const click=name=>page.getByRole('button',{name,exact:true}).click()
  const field=name=>page.getByLabel(name,{exact:true})
  return {page,click,field,errors}
}

test('店长退出后迟到的门店列表和注销响应不得覆盖新负责人',{timeout:30000},async t=>{
  const oldList=Promise.withResolvers(),logout=Promise.withResolvers()
  let count=0
  const {page,click,field,errors}=await fixture(t,'/merchant/#campaigns',(name,route,req)=>{
    if(name==='/api/login'){
      const owner=req.postDataJSON().username==='owner1'
      return route.fulfill({json:{token:owner?'new':'old',actor:owner?
        {id:20,name:'负责人',role:'OWNER',orgId:2}:{id:10,name:'店长',role:'SHOP',orgId:1,shopId:1}}})
    }
    if(name==='/api/logout')return logout.resolve(route)
    if(name==='/api/manage/shops'){
      if(req.headers().authorization==='Bearer new')return route.fulfill({json:[{id:2,name:'新店'}]})
      if(++count===2)return oldList.resolve(route)
      return route.fulfill({json:[{id:1,name:'旧店'}]})
    }
    return route.fulfill({json:[]})
  })
  await click('shop1')
  await click('登录')
  const shops=field('当前门店')
  await shops.waitFor()
  assert.equal(await shops.inputValue(),'1')
  await click('刷新门店')
  await oldList.promise
  await click('退出')
  await page.getByRole('form',{name:'管理端登录'}).waitFor()
  assert.equal(await field('密码').inputValue(),'')
  assert.equal(new URL(page.url()).hash,'')
  await click('owner1')
  await click('登录')
  await page.getByRole('link',{name:'人员与授权'}).waitFor()
  await shops.waitFor()
  assert.equal(await shops.inputValue(),'2')
  const retired=await logout.promise
  assert.equal(retired.request().headers().authorization,'Bearer old')
  await retired.fulfill({status:401,json:{message:'旧会话失效'}})
  await (await oldList.promise).fulfill({json:[{id:1,name:'旧店'}]})
  await page.locator('.progress').waitFor({state:'hidden'})
  assert.equal(await shops.inputValue(),'2')
  assert.equal(await page.evaluate(()=>sessionStorage.getItem('ch-reference-merchant')),'new')
  assert.deepEqual(errors,[])
})

test('切换助手版本不重用旧会话、原话、工具发现策略或读卡授权',async t=>{
  const requests=[]
  const {page,click,field,errors}=await fixture(t,'/#chat',(name,route,req)=>{
    if(name==='/api/login')return route.fulfill({json:{token:'user',actor:{id:42,name:'岩友',role:'USER'}}})
    if(name==='/api/chat/stream'){
      const input=req.postDataJSON()
      requests.push(input)
      const data={answer:'查询已完成',mode:'offline',access:{allowed:input.consent,revoked:false},
        conditions:[],candidates:[],conversationId:'thread-'+input.version,
        trace:{id:'fixture',status:'ok',strategy:input.strategy,calls:[],model:[],excluded:{},evidence:[]}}
      return route.fulfill({contentType:'application/x-ndjson',body:JSON.stringify({type:'result',data})+'\n'})
    }
    return route.fulfill({json:{ok:true}})
  })
  await click('登录后可授权查询本人次卡')
  await page.locator('dialog').getByText(/user1/).click()
  const consent=page.getByRole('checkbox')
  await consent.check()
  await field('工具发现方式').selectOption('discover')
  await page.locator('.suggest').click()
  await page.locator('.answer').waitFor()
  assert.equal(requests[0].version,2)
  assert.equal(requests[0].consent,true)
  await field('助手版本').selectOption('1')
  await page.locator('.welcome').waitFor()
  assert.equal(await consent.isChecked(),false)
  await field('找馆需求').fill('杭州有抱石馆吗？')
  await click('发送')
  await page.locator('.answer').waitFor()
  assert.deepEqual(requests[1],{version:1,message:'杭州有抱石馆吗？',history:[],
    consent:false,renewConsent:false,strategy:'dynamic'})
  await click('历史')
  await page.locator('dialog .thread .plain').last().click()
  assert.equal(await field('助手版本').inputValue(),'2')
  assert.equal(await consent.isChecked(),false)
  await page.locator('.profile').click()
  await click('退出登录')
  await page.getByRole('navigation').getByRole('link',{name:'找馆助手'}).click()
  await page.locator('.welcome').waitFor()
  assert.equal(await page.locator('.answer').count(),0)
  assert.deepEqual(errors,[])
})

test('旧版轨迹的请求纠正与离线回退分开显示',async t=>{
  const {page,field,errors}=await fixture(t,'/#chat',(name,route,req)=>{
    if(name!=='/api/chat/stream')return route.fulfill({json:{ok:true}})
    assert.equal(req.postDataJSON().version,1)
    const data={answer:'模拟接口返回',mode:'live',access:{allowed:false,revoked:false},
      conditions:[],candidates:[],conversationId:'fixture',
      trace:{id:'fixture',status:'ok',strategy:'dynamic',calls:[],excluded:{},evidence:[],
        model:[{phase:'choose',tools:[],ms:1,inputBytes:1,schemaBytes:2}],
        usage:{total_tokens:8},fallback:'request_correction'}}
    return route.fulfill({contentType:'application/x-ndjson',body:JSON.stringify({type:'result',data})+'\n'})
  })
  await field('助手版本').selectOption('1')
  await page.locator('.suggest').click()
  await page.locator('.answer').waitFor()
  assert.match(await page.locator('.metadata').innerText(),/外部模型参与决策/)
  await page.locator('.proof summary').click()
  const trace=await page.locator('.proof').innerText()
  assert.match(trace,/请求纠正/)
  assert.doesNotMatch(trace,/离线回退/)
  assert.deepEqual(errors,[])
})
