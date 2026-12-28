import {request} from '../hub'

import type {modes,tasks,Strategy} from './labels'
export * from './labels'

export interface Citation {
  id:string
  doc_id:string
  title:string
  section:string
  text:string
  source:string
  version:string
  score:number
  method?:string
  ranks?:Record<string,number>
}
export interface Session {
  date:string
  start:string
  end:string
  shopId:number
  shop:string
  wall:string
  wallId:number
  topic:string
  exercise:string
  goal?:string
  practice?:string
  supported?:boolean
  price:number|null
  cost:number
  payment:string
  remaining:number|null
  expiresAt:string|null
  citationId:string|null
}
export interface Plan {
  sessions:Session[]
  total:number
  budget:number|null
  changes:string[]
  alternatives:string[]
}
export interface Preferences {
  enabled:boolean
  city?:string|null
  grade:string|null
  sport:'抱石'|'难度'|null
  goal:string|null
  wall:string|null
  avoidOverhang:boolean
  availability:string|null
  parking:boolean
  budget:number|null
}
export interface ChatInput {
  version:1|2
  message:string
  history:string[]
  consent:boolean
  renewConsent:boolean
  strategy:Strategy
  conversationId?:string
}
export interface Candidate {
  id:number
  name:string
  price:number|null
  cost?:number|null
  payment?:string
  remaining?:number|null
  expiresAt?:string|null
  distanceKm:number
  wall:string
  hours:string[]
  sport:string
  reason:string
}
interface ToolCall {
  name:string
  ms:number
  shopId?:number
  bytes?:number
  status:string
  batch:number
  summary?:string
  params?:string
  transport?:'direct'|'mcp'
}
interface ModelStep {
  mode?:keyof typeof modes
  phase:string
  inputBytes:number
  schemaBytes:number
  tools:string[]
  ms:number
  tokens?:Record<string,number>
}
export interface Trace {
  scope?:{
    days:{date:string,pages:number,scanned:number,eligibleBeforePayment:number}[]
    pageSize:number
    pageLimit:number
    modelLimit:number
    transitionLimit:number
    truncated:boolean
    eligibleAfterPayment?:number
    shownToPolicy?:number
  }
  grounding?:'supported'|'insufficient'|'partial'
  groundingDetail?:{initial:string[],additional:number,unresolved:number,transport:'direct'|'mcp',ms:number}
  decisionSource?:'model'|'offline'|'policy'|'fallback'
  transport?:'direct'|'mcp'
  task?:keyof typeof tasks
  skills?:string[]
  retrieval?:Citation[]
  constraints?:Record<string,unknown>
  contextBytes?:number
  knowledgeBytes?:number
  modelName?:string
  context?:string
  failure?:string
  allocations?:number
  required?:string[]
  usage?:Record<string,number>
  firstResponseMs?:number
  id:string
  status:string
  strategy:Strategy
  calls:ToolCall[]
  model:ModelStep[]
  rounds:number
  schemaBytes:number
  summaryBytes:number
  toolCount:number
  httpCalls:number
  retries:number
  excluded:Record<string,number>
  evidence:string[]
  ms:number
  fallback?:string
  instance:string
  passInstance?:string
  at?:string
  until?:string
}
export interface Reply {
  answer:string
  access:{allowed:boolean,revoked:boolean}
  mode:keyof typeof modes
  citations?:Citation[]
  plan?:Plan|null
  suggestedProfile?:Partial<Preferences>|null
  followUps?:string[]
  shopId:number|null
  conversationId:string
  conditions:string[]
  candidates:Candidate[]
  trace:Trace
}
type ChatEvent={type:'progress',stage:string}|{type:'result',data:Reply}|{type:'error',message:string}

// Transport chunks are arbitrary boundaries, including halfway through UTF-8 characters.
// Only a complete final event may become the answer. Never log raw payloads or thread IDs.
export async function streamTurn(input:ChatInput, progress:(stage:string)=>void,signal:AbortSignal) {
  const res=await request('/chat/stream',input,{},{signal})
  if(!res.body)throw new Error('服务未返回对话内容')
  const reader=res.body.pipeThrough(new TextDecoderStream()).getReader()
  let buffer='',count=0
  let completed:Reply|undefined
  try{
    while(true){
      const {value,done}=await reader.read()
      buffer+=value??''
      if(done)buffer+='\n'
      for(let newline=buffer.indexOf('\n');newline>=0;newline=buffer.indexOf('\n')){
        const line=buffer.slice(0,newline).trim()
        buffer=buffer.slice(newline+1)
        if(!line)continue
        if(completed)throw new Error('接收到重复或无效的结束事件')
        if(line.length>131072||++count>50) throw new Error('响应超过展示限制')
        let event:ChatEvent
        try {event=JSON.parse(line)}catch {throw new Error('查询响应格式异常')}
        if(event.type==='progress' && typeof event.stage==='string')progress(event.stage)
        else if(event.type==='error')throw new Error(event.message)
        else if(event.type==='result'&&event.data?.trace&&event.data.answer)completed=event.data
        else throw new Error('无法核实查询结果')
      }
      if(buffer.length>131072)throw new Error('响应超过展示限制')
      if(done&&completed)return completed
      if(done) throw new Error('查询中断，未接收到完整结果')
    }
  }catch(e){
    await reader.cancel().catch(()=>undefined)
    throw e
  }finally{reader.releaseLock()}
}
