// The demo serves only precomputed aggregate reports. Neither the browser nor Vite
// needs access to raw turns, holdout questions or a directory outside the web root.
import {readFileSync} from 'node:fs'
import {fileURLToPath} from 'node:url'
import {join} from 'node:path'
import {reviewData} from './review-data.js'

const dir=fileURLToPath(new URL('../evidence/v2',import.meta.url))
function report(path){
  try{return JSON.parse(readFileSync(join(dir,path,'summary.json'),'utf8'))}
  catch(e){if(e.code!=='ENOENT')throw e;return null}
}
function results(){
  const folders=['arena','arena/pilot','arena/dev-hybrid','arena/regression',
    'arena/local','checks/local-retest','checks/local-k01','checks/local-range',
    'checks/local-all-tools','checks/local-j-pass','checks/final-arena',
    'checks/review-arena','checks/depleted-retry','arena/remote']
  const agent=[]
  for(const path of folders){
    const summary=report(path)
    if(summary?.runs?.length)agent.push({path,clock:summary.clock,model:summary.model,runs:summary.runs})
  }
  return JSON.stringify({agent,rag:report('rag')??[],review:reviewData()})
}

const fileName='arena-summary.json'
export function arenaData(){
  return {
    name:'climbhub-arena',
    configureServer(server){
      server.middlewares.use('/'+fileName,(_req,res)=>{
        res.setHeader('Content-Type','application/json; charset=utf-8')
        res.setHeader('Cache-Control','no-store')
        res.end(results())
      })
    },
    generateBundle(){this.emitFile({type:'asset',fileName,source:results()})}
  }
}
