import {modes,type Citation,type Reply} from './stream'

// A configured provider is not evidence that a request was made on this turn.
export function decision(reply:Reply) {
  const {trace,mode}=reply
  if(mode==='offline'||trace.decisionSource==='offline')return modes.offline
  const label=modes[mode]||mode
  // V1 records provider attempts without per-step modes. Correction asks the same provider again.
  if(!trace.decisionSource){
    if(!trace.model.length)return '本轮未调用模型'
    return label+(trace.usage?'参与决策':'已尝试调用')
  }
  if(trace.fallback||trace.decisionSource==='fallback')return label+' → 离线回退'
  if(trace.decisionSource==='policy'||!trace.model.some(step=>step.mode&&step.mode!=='offline'))return '本轮未调用模型'
  return label+'参与决策'
}

export function limitation({trace,plan,shopId}:Reply) {
  const {status,scope,grounding}=trace
  if(status==='denied')return '未执行这项请求'
  if(status==='clarify')return '还需确认条件'
  if(status==='timeout')return '查询超时，请重新核对'
  if(status==='error')return '本次核对未完成'
  if(scope?.truncated)return plan||shopId?'仅比较已核对的场馆':'搜索范围有限，未能确认是否有解'
  if(plan&&(grounding==='insufficient'||plan.sessions.some(s=>s.supported===false))){
    return plan.sessions.some(s=>s.supported===true)?'部分场次缺少教材依据':'日程已核对，暂缺对应练习资料'
  }
  if(grounding==='partial')return '部分问题缺少直接的教材依据'
  if(grounding==='insufficient'){
    if(shopId)return '已核对场馆，练习资料不足'
    if(trace.task==='knowledge')return '教材依据不足'
  }
  if(status==='partial')return '仅完成部分查询'
  if(status==='none')return trace.task==='knowledge'?'教材依据不足':'当前条件下暂无匹配'
  return ''
}

// Compare visible outcomes only. No replay of authorization or previous private
// facts after a new account/session, opt-out, interruption or non-business turn.
export interface Change {label:string,before:string,after:string}
export function changes(reply:Reply,prior?:Reply) {
  const rows:Change[]=[]
  if(!prior||!prior.conversationId||prior.conversationId!==reply.conversationId||
    (prior.access.allowed&&!reply.access.allowed))return rows
  const add=(label:string,before:string,after:string)=>{
    if(before!==after)rows.push({label,before,after})
  }
  const money=(value?:number|null)=>value==null?'不限':'¥'+value
  if(prior.plan&&reply.plan){
    const past=prior.plan,current=reply.plan
    add('预算上限',money(past.budget),money(current.budget))
    add('新增合计',money(past.total),money(current.total))
    add('训练场次',past.sessions.length+' 场',current.sessions.length+' 场')
    current.sessions.forEach((s,i)=>{
      const a=past.sessions[i]
      if(!a)return
      const label='第 '+(i+1)+' 场 · '
      add(label+'时间',a.date+' '+a.start+'–'+a.end,s.date+' '+s.start+'–'+s.end)
      add(label+'场地',a.shop+' · '+a.wall,s.shop+' · '+s.wall)
      add(label+'练习',a.topic,s.topic)
      add(label+'费用',a.payment+' ¥'+a.cost,s.payment+' ¥'+s.cost)
      if(s.remaining!=null&&a.remaining!=null)add(label+'用后余次',a.remaining+' 次',s.remaining+' 次')
    })
  }else if(!prior.plan&&!reply.plan&&prior.shopId&&reply.shopId){
    const from=prior.candidates.find(c=>c.id===prior.shopId)
    const to=reply.candidates.find(c=>c.id===reply.shopId)
    if(from&&to){
      add('推荐场地',from.name+' · '+from.wall,to.name+' · '+to.wall)
      const slot=(r:Reply)=>r.trace.at?.replace('T',' ')+'–'+r.trace.until?.slice(11,16)
      if(prior.trace.at&&prior.trace.until&&reply.trace.at&&reply.trace.until)add('到访时间',slot(prior),slot(reply))
      if(from.payment&&to.payment)add('支付方式',from.payment,to.payment)
      if(from.cost!=null&&to.cost!=null)add('预计新增',money(from.cost),money(to.cost))
    }
  }
  return rows
}

// Headings and complete, verbatim quotations are the two citation formats.
// Plain numbers or a shop name containing "[1]" are never treated as evidence.
export function citedClaim(before:string,source?:Citation){
  if(!source)return ''
  const line=before.trim().split('\n').at(-1)
  return line===source.section||(source.text&&before.trim().endsWith(source.text))?source.section:''
}

export function claimFor(reply:Reply,index:number){
  const source=reply.citations?.[index]
  if(!source)return ''
  const visits=reply.plan?.sessions.filter(s=>s.supported!==false&&s.citationId===source.id)
  if(visits?.length)return visits.map(s=>s.date+' '+s.start+' · '+s.topic).join('\n')
  const parts=reply.answer.split('['+(index+1)+']')
  return parts.slice(0,-1).some(t=>citedClaim(t,source))?source.section:''
}

export function paymentNote(reply:Reply){
  const filters=reply.trace.constraints
  if(filters?.payment!=='prefer')return ''
  const names:Record<string,string>={COUNT:'次卡',TIME:'时间卡',SINGLE:'已有单次票'}
  const requested=names[String(filters.kind)]
  if(!requested)return ''
  const selected=reply.candidates.find(c=>c.id===reply.shopId)
  const payments=reply.plan?.sessions.map(s=>s.payment)??[selected?.payment]
  const other=[...new Set(payments.filter(p=>p&&p!==requested))]
  if(!other.length)return ''
  const subject=payments.includes(requested)?'部分场次':'本次方案'
  return '你希望优先用'+requested+'。'+subject+'改用'+other.join('、')+'，可将用卡要求改成「只使用」后再查。'
}
