import assert from 'node:assert/strict'
import {beforeEach,test} from 'node:test'
import {readFileSync} from 'node:fs'
import ts from 'typescript'

// Node 20 and 22 share this isolated, type-only-dependency module. No browser or dev server required.
const source=readFileSync(new URL('./src/market/paymentRecovery.ts',import.meta.url),'utf8')
const {outputText}=ts.transpileModule(source,{compilerOptions:{module:ts.ModuleKind.ESNext,target:ts.ScriptTarget.ES2022}})
const {clearPayment,confirmed,outstanding,recovered,rejected,remember}=
  await import('data:text/javascript;base64,'+Buffer.from(outputText).toString('base64'))

class Storage {
  entries=new Map()
  get length(){return this.entries.size}
  key(i){return [...this.entries.keys()][i]??null}
  getItem(k){return this.entries.get(k)??null}
  setItem(k,v){this.entries.set(k,v)}
  removeItem(k){this.entries.delete(k)}
}

const quote={requestId:'61adb793-3474-43cb-85b5-d152cb54c5be',productId:5,revision:2,price:60}
const card={id:7,memberId:4,orderId:8,name:'模拟单次票',price:60}
const order={id:8,memberId:4,cardId:7,productId:5,campaignId:null,price:60,status:'PAID'}

beforeEach(()=>{
  for(const name of ['localStorage','sessionStorage']){
    Object.defineProperty(globalThis,name,{configurable:true,writable:true,value:new Storage()})
  }
})

test('closing a tab retains the quote for this buyer only and preserves independent requests',()=>{
  const second={...quote,requestId:'e7afc249-7248-435d-8450-76eabf014a99'}
  remember(101,quote)
  globalThis.sessionStorage=new Storage()
  assert.equal(outstanding(102),null)
  assert.deepEqual(outstanding(101),quote)
  remember(101,second)
  clearPayment(101,quote)
  assert.deepEqual(outstanding(101),second)
  clearPayment(101,second)
  assert.equal(outstanding(101),null)
})

test('older session quote can be recovered and corrupt storage cannot supply a new request',()=>{
  const key='ch-reference-open-payment-101'
  sessionStorage.setItem(key,JSON.stringify(quote))
  assert.deepEqual(outstanding(101),quote)
  clearPayment(101,quote)
  assert.equal(outstanding(101),null)
  sessionStorage.setItem(key,'{}')
  assert.throws(()=>outstanding(101))
})

test('only explicit ordinary business decisions can retire an uncertain payment',()=>{
  for(const status of [0,400,401,403,404,409,429,500,503])assert.equal(rejected(quote,status),false)
  assert.equal(rejected(quote,409,'PURCHASE_REJECTED'),true)
  assert.equal(rejected(quote,503,'PURCHASE_REJECTED'),false)
})

test('malformed success and a different order never confirm the pending quote',()=>{
  assert.throws(()=>confirmed(quote,{replay:false,card:{id:7}}))
  assert.throws(()=>recovered(quote,{order:{...order,productId:2},card}))
  assert.throws(()=>recovered(quote,{order:{...order,campaignId:1},card}))
  assert.deepEqual(recovered(quote,{order,card}),{card,replay:true})
})
