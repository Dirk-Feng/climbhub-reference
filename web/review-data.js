// Build-time projection. No browser paths enter the filesystem APIs. Never load
// independent items, transcripts or gold answers, even on the development server.
import {readFileSync} from 'node:fs'
const dir=new URL('../evidence/v21/',import.meta.url)
function read(name){
  try{return readFileSync(new URL(name,dir),'utf8')}
  catch(e){if(e.code!=='ENOENT')throw e;return ''}
}
const fields=(row,names)=>Object.fromEntries(names.filter(k=>Object.hasOwn(row,k)).map(k=>[k,row[k]]))

// Before/after business fixtures are separate from the independent task set.
// Project only the tested dimensions and result codes, excluding all free text.
function business(){
  const project=stage=>{
    const content=read('business/'+stage+'.jsonl').trim()
    if(!content)return []
    return content.split('\n').map(line=>{
      const row=JSON.parse(line)
      const plan=row.message.includes('两场')
      const alias=row.wallet==='TIME'?(row.message.includes('次数卡')?'次数卡':'次卡'):undefined
      return {plan,alias,...fields(row,['n','eligible','reason','status','kind']),
        payment:row.visits[0]?.[1],selected:row.visits[0]?.[0],
        // The page log restarts at 1 for each day. Count pages per time slot.
        pages:row.pages?.length?Math.max(...row.pages):undefined,
        scanned:row.scope?.days[0]?.scanned,truncated:row.scope?.truncated}
    })
  }
  const before=project('before'),after=project('after')
  const key=r=>[r.plan,r.alias,r.n,r.eligible,r.reason].join('-')
  const index=new Map(before.map(r=>[key(r),r]))
  if(index.size!==before.length||before.length!==after.length||after.some(r=>!index.has(key(r))))return []
  return after.map(current=>({current,prior:index.get(key(current))}))
}
function payload(stage){
  const hit=read('business/payload-'+stage+'.txt').match(/shop-list bytes full=(\d+) compact=(\d+)/)
  return hit?{full:Number(hit[1]),compact:Number(hit[2])}:null
}
const metrics=['split','model','variant','n','passed','turns','calls','meanMs','p50Ms','p95Ms',
  'hard','support','toolAccuracy','parameterAccuracy','providerCases','providerTurns',
  'providerCalls','decisionOnly','providerOnly','afterFallback','noFallbackTask','firstResponse',
  'fallbackTurns','reportedRequests','reportedUsageTurns','usage','unnecessary','duplicates','issues','failed']
export function reviewData(){
  const reports=[]
  for(const kind of ['independent','local']){
    for(const stage of ['first','regression','acceptance']){
      const folder=stage==='acceptance'?'acceptance/'+kind:kind+'/'+stage
      const path=folder+'/summary.json'
      const summary=JSON.parse(read(path)||'null')
      const counts=kind==='local'?JSON.parse(read(folder+'/decisions.json')||'null'):null
      const choices=counts?fields(counts,['selectedWhenSingle','selectedWhenMultiple',
        'parametersWhenMultiple','strictCompletionWithChoice']):undefined
      for(const run of summary?.runs||[]){
        if(run.experiment==='V21')reports.push({kind,stage,path,...fields(run,metrics),choices})
      }
    }
  }
  const rag=path=>JSON.parse(read(path)||'[]').map(row=>fields(row,[
    'method','n','direct','partial','insufficient','mean_ms','p95_ms'
  ]))
  return {reports,rag:rag('rag/summary.json'),reviewed:rag('rag/reviewed.json'),later:rag('rag/after/reviewed.json'),
    fixtures:business(),before:payload('before'),after:payload('after')}
}
