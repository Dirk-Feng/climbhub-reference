// Invoked from tests/desk.py. Pause for real MySQL assertions between browser actions.
import assert from 'node:assert/strict'
import {existsSync} from 'node:fs'
import {createInterface} from 'node:readline'
import {chromium} from 'playwright'
import {evidenceDir,webOrigin} from './browser-lab.mjs'

const {card,member,otherCard,otherMember,baseline,extraCard}=JSON.parse(process.argv[2])
const replies=createInterface({input:process.stdin})[Symbol.asyncIterator]()
const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||
  ['/usr/bin/chromium','/usr/bin/google-chrome'].find(existsSync)})
const page=await browser.newPage({locale:'zh-CN',viewport:{width:1366,height:860}})
page.setDefaultTimeout(12000)
const issues=[], posts=[]
const url=webOrigin()
const verify='**/api/merchant/1/verify'
page.on('pageerror',error=>issues.push(error.message))
page.on('request',r=>{if(r.url().endsWith('/verify')&&r.method()==='POST')posts.push(r.postDataJSON())})
const click=(scope,name)=>scope.getByRole('button',{name,exact:true}).click()
const button=name=>click(page,name)
const row=id=>page.locator('tbody tr').filter({hasText:'卡号 #'+id+' ·'})
const person=id=>page.locator('.people button').filter({hasText:'会员 #'+id+' ·'})
const modal=page.locator('dialog')
const closed=()=>modal.waitFor({state:'detached'})
const waitText=(scope,text)=>scope.getByText(text).first().waitFor()
async function checkpoint(step,expected,missing=false,phase) {
  const request=posts.at(-1).requestId
  console.log(JSON.stringify({step,expected,missing,phase,request,lost:lostByRequest.get(request)}))
  assert.equal((await replies.next()).value,'ok')
}
async function search(by='ANY',id=card){
  if(!baseline)await page.getByLabel('搜索类型').selectOption(by)
  await page.getByPlaceholder('会员名、会员编号或卡号').fill(String(id))
  const [response]=await Promise.all([
    page.waitForResponse(r=>r.url().includes('/merchant/')&&new URL(r.url()).searchParams.get('q')===String(id)),
    button('查找会员')
  ])
  assert.equal(response.status(),200)
  await response.finished()
  await page.locator('.progress').waitFor({state:'hidden'})
  if(by==='CARD')await row(id).waitFor()
}
const lostByRequest=new Map()
let lostVisit,inFlight
async function loseResponse(commit=true){
  await page.route(verify,async route=>{
    if(commit==='hold'){
      // Browser loses its connection while this original request is still
      // waiting on a real InnoDB lock. Keep the upstream request alive.
      inFlight=page.request.fetch(route.request())
    }else if(commit){
      const response=await route.fetch()
      assert.equal(response.status(),200)
      lostVisit=(await response.json()).visit
      if(!baseline){
        const instance=Number(response.headers()['x-instance'])
        assert.ok([18740,18744].includes(instance))
        lostByRequest.set(route.request().postDataJSON().requestId,{instance,visit:lostVisit.id})
      }
    }
    await route.abort('failed')
  },{times:1})
  await click(row(card),'核销')
  await button('确认核销')
  await modal.getByRole('alert').waitFor()
  await click(modal,'关闭')
}
async function capture(name){
  if(process.env.CAPTURE!=='1')return
  await page.locator('.toast').evaluateAll(nodes=>nodes.forEach(node=>node.click()))
  await page.screenshot({path:evidenceDir('round3','desk',name+'.png'),animations:'disabled'})
}
async function run(){
  await page.goto(url+'/merchant/')
  await button('owner1')
  await button('登录')
  await page.locator('.desk').waitFor()
  await search()
  await person(otherMember).waitFor()
  await person(member).waitFor()
  if(baseline){
    await row(otherCard).waitFor()
    assert.equal(await row(card).count(),0,'R2 默选编号相同的另一名会员')
  }else{
    assert.equal(await page.locator('.desk tbody tr').count(),0)
    await waitText(person(otherMember),'会员编号匹配')
    await waitText(person(member),'卡号匹配')
    await capture('collision')
  }
  await person(member).click()
  await loseResponse()
  await checkpoint('服务器已提交，浏览器未收到回包',[4,1,1,1])
  await page.reload()
  if(baseline){
    await search()
    await person(member).click()
    await click(row(card),'核销')
    await button('确认核销')
    await closed()
    await waitText(row(card),'余 3 次')
    assert.notEqual(posts[0].requestId,posts[1].requestId)
    return checkpoint('旧版刷新后重开弹窗，新编号再次扣减',[3,2,2,2])
  }
  await recover()
}
async function recover(){
  await waitText(page,'待核对核销')
  await button('退出')
  await button('shop1')
  await button('登录')
  await page.locator('.desk').waitFor()
  assert.equal(await page.locator('.recovery').count(),0)
  await button('退出')
  await button('owner1')
  await button('登录')
  await waitText(page,'待核对核销')
  // Other members and cards remain usable. The same card at a different shop
  // must point back to the operator's pending action, not silently re-issue it.
  await search('MEMBER')
  await click(row(otherCard),'核销')
  await waitText(modal,'夏宁')
  await click(modal,'关闭')
  await page.getByLabel('当前门店').selectOption('2')
  await page.locator('.recovery').waitFor({state:'detached'})
  await search('CARD')
  await waitText(row(card),'请切回门店 #1 核对')
  await page.getByLabel('当前门店').selectOption('1')
  await waitText(page,'待核对核销')
  await search('CARD')
  assert.equal(await page.locator('.desk tbody tr').count(),1)
  await click(row(card),'核对结果')
  await waitText(modal,'当前余 4 次')
  await waitText(modal,'流水 #'+lostVisit.id+' · 已核销')
  await capture('recovery')
  await click(modal,'关闭')
  await button('查询原结果')
  await button('已核对')
  assert.equal(posts.length,1)
  await checkpoint('换会员、切店、刷新与重开只查原结果',[4,1,1,1])
  await click(row(card),'核销')
  await waitText(modal,'林小满')
  await waitText(modal,'从 4 次变为 3 次')
  await button('确认核销')
  await closed()
  assert.notEqual(posts[0].requestId,posts[1].requestId)
  await checkpoint('合法下一次到店独立计账',[3,2,2,2])
  await loseResponse(false)
  await button('查询原结果')
  await waitText(modal,'暂未查到流水')
  await checkpoint('请求未送达，无额外流水',[3,2,2,2],true)
  await button('用原编号重试')
  await waitText(modal,'当前余 2 次')
  await button('已核对')
  assert.deepEqual(posts[2],posts[3])
  await checkpoint('原编号重试仅扣一次',[2,3,3,3])
  await loseResponse()
  await button('刷新记录')
  const latest=page.locator('tbody tr').filter({hasText:'#'+member+' / #'+card}).first()
  await waitText(latest,'#'+lostVisit.id)
  await click(latest,'撤销')
  await modal.getByLabel('撤销原因').fill('补查前已撤销')
  await button('确认撤销')
  await closed()
  await button('查询原结果')
  await waitText(modal,'流水 #'+lostVisit.id+' · 已撤销')
  await waitText(modal,'当前余 2 次')
  await button('已核对')
  assert.equal(posts.length,5)
  await checkpoint('撤销后恢复显示已撤销，不再扣减',[2,3,4,4],false,'hold')
  await loseResponse('hold')
  await button('查询原结果')
  await waitText(modal,'暂未查到流水')
  const second=page.waitForResponse(verify)
  await button('用原编号重试')
  await checkpoint('两笔同编号请求均等待同一卡行锁，查询暂未可见',[2,3,4,4],true,'release')
  const receipts=await Promise.all([inFlight,second])
  assert.deepEqual(receipts.map(r=>r.status()),[200,200])
  const pair=await Promise.all(receipts.map(r=>r.json()))
  assert.deepEqual(pair.map(r=>r.replay).sort(),[false,true])
  assert.equal(pair[0].visit.id,pair[1].visit.id)
  assert.deepEqual(posts[5],posts[6])
  await waitText(modal,'当前余 1 次')
  await button('已核对')
  await checkpoint('释放锁后共享一张回执与一次扣减',[1,4,5,5])
  await loseResponse()
  await page.reload()
  await button('查询原结果')
  await waitText(modal,'当前余 0 次')
  await button('已核对')
  await checkpoint('最后一次已扣完，刷新后仍能核对',[0,5,6,6])
  await search('CARD')
  await waitText(row(card),'已用完')
  await page.getByLabel('到店记录类型').selectOption('reversals')
  await waitText(page,'补查前已撤销')
  await button('查看全部票卡')
  await row(extraCard).waitFor()
  await button('只看匹配票卡')
  await waitText(row(card),'已用完')
  assert.equal(await row(extraCard).count(),0)
  assert.equal(await row(card).getByRole('button').count(),0)
  await checkpoint('已用完的卡片不能发起新核销',[0,5,6,6])
  await search('MEMBER')
  await page.evaluate(()=>{
    const save=Storage.prototype.setItem
    Storage.prototype.setItem=function(name,value){
      if(name.startsWith('ch-reference-desk-'))throw new DOMException('No room','QuotaExceededError')
      save.call(this,name,value)
    }
  })
  await click(row(otherCard),'核销')
  await button('确认核销')
  await waitText(modal,'无法保存核销编号')
  assert.equal(posts.length,8)
  await checkpoint('浏览器存储不可写，未发送核销',[0,5,6,6])

  // Store 2 consumes the only credit while store 1 still sees the stale card. Discard the 409.
  await page.reload()
  await search('CARD',extraCard)
  await page.route(verify,async route=>{
    const command=route.request().postDataJSON()
    const winner=await route.fetch({
      url:route.request().url().replace('/1/verify','/2/verify'),
      postData:{...command,requestId:'other-'+command.requestId}
    })
    assert.equal(winner.status(),200)
    const refused=await route.fetch()
    assert.equal(refused.status(),409)
    assert.equal((await refused.json()).status,'REJECTED')
    await route.abort('failed')
  },{times:1})
  await click(row(extraCard),'核销')
  await button('确认核销')
  await modal.getByRole('alert').waitFor()
  await page.reload()
  await button('查询原结果')
  await waitText(modal,'上次核销已拒绝')
  await button('用原编号重试')
  await waitText(modal,'上次核销已拒绝')
  assert.deepEqual(posts.at(-1),posts.at(-2))
  await capture('rejected')
  await checkpoint('跨店余次被用尽，拒绝响应丢失后查回并原号重试',[0,5,6,6],false,'rejected')
  await button('结束本次核销')
  await waitText(modal,'本次核销已取消')
  await capture('cancelled')
  await checkpoint('主动取消后同号不能再核销，即使另一家店撤销恢复余额',[0,5,6,6],false,'cancelled')
  await button('已核对')
  await closed()
  assert.equal(await page.locator('.recovery').count(),0)
}
try{
  await run()
  assert.deepEqual(issues,[])
}finally{
  await browser.close()
  process.stdin.destroy()
}
