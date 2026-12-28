export type Pair=[number,number]
export interface ReviewRun {
  kind:'independent'|'local'
  stage:'first'|'regression'|'acceptance'
  split:'independent'|'paired'
  path:string
  model:string
  variant:string
  n:number
  passed:number
  turns:number
  calls:number
  meanMs:number
  p50Ms:number
  p95Ms:number
  hard:Pair
  support:Pair
  toolAccuracy:Pair
  parameterAccuracy:Pair
  providerCases:number
  providerTurns:number
  providerCalls:number
  decisionOnly:Pair
  providerOnly:Pair
  afterFallback:Pair
  noFallbackTask:Pair
  firstResponse?:{meanMs:number,p50Ms:number,p95Ms:number}
  fallbackTurns:number
  reportedRequests:number
  reportedUsageTurns:number
  unnecessary:number
  duplicates:number
  usage?:Record<string,number>
  issues:Record<string,number>
  failed:string[]
  choices?:{
    selectedWhenSingle:Pair
    selectedWhenMultiple:Pair
    parametersWhenMultiple:Pair
    strictCompletionWithChoice:Pair
  }
}
interface Support {
  method:'v2_course'|'standard'|'local'|'adaptive'
  n:number
  direct:number
  partial:number
  insufficient:number
  mean_ms:number
  p95_ms:number
}
interface Scenario {
  plan:boolean
  alias?:string
  n?:number
  eligible?:number
  reason?:string
  status:string
  kind:string
  payment?:string
  selected?:number
  pages?:number
  scanned?:number
  truncated?:boolean
}
type Payload={full:number,compact:number}
export interface ReviewData {
  reports:ReviewRun[]
  rag:Support[]
  reviewed:Support[]
  later:Support[]
  fixtures:{current:Scenario,prior:Scenario}[]
  before?:Payload
  after?:Payload
}
export const percent=(value:number,total:number)=>total?(100*value/total).toFixed(1)+'%':'—'
export const format=(n:number)=>n?.toLocaleString('zh-CN',{maximumFractionDigits:2})??'—'
