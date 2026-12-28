// Shared setup for browser checks in the private rendered demo.
import assert from 'node:assert/strict'
import {randomUUID} from 'node:crypto'
import {resolve} from 'node:path'
import {setTimeout as sleep} from 'node:timers/promises'

export const runId=process.env.CH_RUN_ID
export const evidenceDir=(...parts)=>resolve(process.env.CH_ACCEPTANCE_DIR || '..','evidence',...parts)

export function webOrigin(){
  assert.equal(process.env.CH_RUNTIME_ROOT,resolve('..'),'Use the isolated demo runner')
  assert.equal(process.env.CLIMBHUB_MODEL_MODE,'offline')
  return 'http://127.0.0.1:18742'
}

async function api(path,body,token){
  const headers={'Content-Type':'application/json'}
  if(token)headers.Authorization='Bearer '+token
  const response=await fetch(webOrigin()+'/api'+path,{
    method:body?'POST':'GET',body:JSON.stringify(body),headers,redirect:'error',signal:AbortSignal.timeout(30000)
  })
  assert.equal(response.status,200,path+' HTTP status')
  return response.json()
}

async function session(credentials,action){
  const {token}=await api('/login',credentials)
  assert.ok(token,'缺少准备数据所需的本次演示会话')
  try{
    return await action(token)
  }finally{
    await api('/logout',{},token)
  }
}

// One unmetered ordinary ticket, never a campaign slot or user1's guide pass.
// Poll only the projections of this specific new order. Never repeat the purchase.
export async function preparedOrder(){
  const {card,replay}=await session({username:'user2'},token=>api('/pay',{
    productId:1,price:88,revision:1,requestId:randomUUID()
  },token))
  assert.equal(replay,false)
  assert.ok(Number.isSafeInteger(card.orderId)&&card.orderId>1)
  assert.equal(card.price,88)
  return session({username:'platform',password:'Climb123!'},async token=>{
    const end=performance.now()+25000
    for(;;){
      const result=await api('/platform/events?orderId='+card.orderId,undefined,token)
      assert.equal(result.partial,false)
      assert.equal(result.order.orderId,card.orderId)
      assert.equal(result.order.cardId,card.id)
      assert.deepEqual(result.events.map(e=>e.kind).sort(),['NOTICE','REPORT'])
      assert.ok(result.events.every(e=>e.orderId===card.orderId&&e.status!=='DEAD'))
      if(result.delivered===2){
        assert.ok(result.events.every(e=>e.status==='DONE'&&e.receiver))
        assert.ok(result.order.noticeId&&result.order.reportOrders>=1&&result.order.reportAmount>=card.price)
        return {orderId:card.orderId,cardId:card.id}
      }
      assert.ok(performance.now()<end,'订单 #'+card.orderId+' 双事件未按时消费')
      await sleep(250)
    }
  })
}

// Pages and sessions are independent. A failed case remains a failure even if every later case passes.
export async function runCases(cases,outcomes){
  const failures=[]
  for(const [name,action] of Object.entries(cases)){
    try{
      await action()
      outcomes[name]='passed'
    }catch(error){
      outcomes[name]='failed'
      failures.push(error)
      console.error('FAIL',name,error.name)
    }
  }
  if(failures.length)throw new AggregateError(failures,'独立浏览器检查未全部通过')
}

// 刷新时表格暂时保留旧行。卡号、会员号和流水号可相同，必须匹配流水列自己的文本节点。
export function visitRow(page,visit,member,card){
  for(const id of [visit,member,card])assert.ok(Number.isSafeInteger(id)&&id>0)
  return page.locator('tbody tr')
    .filter({has:page.locator(`td:first-child:text-is("#${visit}")`)})
    .filter({has:page.getByRole('cell',{name:`#${member} / #${card}`,exact:true})})
}
