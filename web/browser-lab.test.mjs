import assert from 'node:assert/strict'
import {resolve} from 'node:path'
import {test} from 'node:test'
import {evidenceDir,preparedOrder,runCases} from './browser-lab.mjs'

function mockApi(t,{status=200,mismatch=false}={}){
  const purchases=[],sessions=[],lookups=[]
  const original={...process.env}
  process.env.CH_RUNTIME_ROOT=resolve('..')
  process.env.CLIMBHUB_MODEL_MODE='offline'
  t.after(()=>{process.env=original})
  t.mock.method(globalThis,'fetch',async(url,{body,headers})=>{
    const {pathname,hostname,searchParams}=new URL(url)
    assert.equal(hostname,'127.0.0.1')
    switch(pathname){
      case '/api/login':
        return Response.json({token:JSON.parse(body).username})
      case '/api/logout':
        sessions.push(headers.Authorization)
        return Response.json({ok:true})
      case '/api/pay':
        assert.equal(headers.Authorization,'Bearer user2')
        purchases.push(JSON.parse(body))
        return Response.json({replay:false,card:{id:12,orderId:20+purchases.length,price:88}},{status})
      case '/api/platform/events': {
        assert.equal(headers.Authorization,'Bearer platform')
        const orderId=Number(searchParams.get('orderId'))
        lookups.push(orderId)
        const pending=lookups.length===1
        const events=['NOTICE','REPORT'].map(kind=>({kind,orderId,status:pending?'SENT':'DONE',receiver:'jvm'}))
        const order={orderId:mismatch?3:orderId,cardId:12,noticeId:32,reportOrders:1,reportAmount:88}
        return Response.json({partial:false,delivered:pending?0:2,events,order})
      }
      default: throw new Error('unexpected route')
    }
  })
  return {purchases,sessions,lookups}
}

test('guide failure still runs both later cases and still fails the suite',async t=>{
  t.mock.method(console,'error',()=>{})
  const observed={}
  await assert.rejects(runCases({
    guide(){throw new Error('timeout')},
    merchant(){},
    platform(){}
  },observed),AggregateError)
  assert.deepEqual(observed,{guide:'failed',merchant:'passed',platform:'passed'})
})

test('two independent fixtures wait only for their own events and submit payment once each',async t=>{
  const {purchases,sessions,lookups}=mockApi(t)
  assert.deepEqual(await preparedOrder(),{orderId:21,cardId:12})
  assert.deepEqual(await preparedOrder(),{orderId:22,cardId:12})
  assert.deepEqual(lookups,[21,21,22])
  assert.equal(purchases.length,2)
  assert.notEqual(purchases[0].requestId,purchases[1].requestId)
  assert.deepEqual(sessions,['Bearer user2','Bearer platform','Bearer user2','Bearer platform'])
})

test('a payment refusal cannot be replaced with a historical order',async t=>{
  const {purchases,sessions,lookups}=mockApi(t,{status:503})
  await assert.rejects(preparedOrder(),/HTTP status/)
  assert.equal(purchases.length,1)
  assert.deepEqual(lookups,[])
  assert.deepEqual(sessions,['Bearer user2'])
})

test('order-specific drill-down rejects data from another order',async t=>{
  const {lookups}=mockApi(t,{mismatch:true})
  await assert.rejects(preparedOrder(),{name:'AssertionError'})
  assert.deepEqual(lookups,[21])
})

test('browser output is namespaced by the current acceptance directory',t=>{
  const original={...process.env}
  t.after(()=>{process.env=original})
  process.env.CH_ACCEPTANCE_DIR=resolve('acceptance','current')
  assert.equal(evidenceDir('screens'),resolve('acceptance','current','evidence','screens'))
  assert.equal(evidenceDir('round3','desk'),resolve('acceptance','current','evidence','round3','desk'))
})
