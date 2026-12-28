// Called by copilot-v21.e2e.mjs --arena. Only aggregate files are read.
import assert from 'node:assert/strict'
import {readFile} from 'node:fs/promises'
const numbers=(n,d)=>d?(100*n/d).toFixed(1)+'%':'—'
const saved=async path=>JSON.parse(await readFile('../evidence/v21/'+path,'utf8'))
const allowed=/^((independent|local)\/(first|regression)|acceptance\/(independent|local))\/summary\.json$/
export async function review({open,origin,snap,note,click,report,width}){
  const page=await open()
  const payload=page.waitForResponse(origin+'/arena-summary.json')
  await page.goto(origin+'/arena.html')
  const data=await(await payload).json()
  const {reports,fixtures,after,before,rag,reviewed}=data.review
  const panel=page.locator('.revision')
  await panel.waitFor()
  report.grades=[]
  for(const kind of ['independent','local']){
    const runs=reports.filter(r=>r.kind===kind)
    assert.ok(runs.some(r=>r.stage==='first'),'缺少 '+kind+' 首次归档')
    assert.deepEqual([...new Set(runs.map(r=>r.stage))],['first','regression','acceptance'])
    await click(panel,kind==='local'?'本地模型':'独立任务')
    for(const [i,r] of runs.entries()){
      assert.match(r.path,allowed)
      if(i)await panel.getByLabel('复核记录').selectOption(String(i))
      const source=(await saved(r.path)).runs.find(s=>s.split===r.split&&s.variant===r.variant)
      assert.ok(source)
      const value=await panel.locator('.headline strong').innerText()
      assert.equal(value,numbers(source.passed,source.n))
      for(const key of ['hard','support','toolAccuracy','parameterAccuracy',
        ...(kind==='local'?['decisionOnly','providerOnly','noFallbackTask','afterFallback']:[])]){
        const pair=source[key]
        assert.deepEqual(r[key],pair)
        assert.equal(await panel.locator('[data-key="'+key+'"] b').innerText(),pair[1]?pair.join(' / '):'无样本')
      }
      if(kind==='local'){
        const choices=await saved(r.path.replace('summary.json','decisions.json'))
        assert.equal(r.reportedRequests,source.reportedRequests)
        assert.ok((await panel.innerText()).includes(source.reportedRequests+' / '+source.providerCalls+' 次请求'))
        for(const key of ['selectedWhenSingle','selectedWhenMultiple','parametersWhenMultiple','strictCompletionWithChoice']){
          assert.deepEqual(r.choices[key],choices[key])
          assert.equal(await panel.locator('[data-choice="'+key+'"] b').innerText(),choices[key][1]?choices[key].join(' / '):'无样本')
        }
        assert.match(await panel.innerText(),/回退/)
        assert.ok((await panel.innerText()).includes('回退 '+source.fallbackTurns+' 轮'))
      }
      if(r.stage!=='first')assert.match(await panel.innerText(),/同题复测/)
      if(r.stage==='acceptance'){
        assert.match(await panel.innerText(),/干净副本/)
        if(kind==='local')await snap(page,'arena-final',panel)
      }
      await width(page)
      report.grades.push({path:r.path,split:r.split,n:source.n,passed:source.passed})
      if(i===0){
        await snap(page,'arena-'+kind,panel)
        if(source.failed.length){
          await panel.locator('.failed summary').click()
          assert.equal(await panel.locator('.failed p').first().innerText(),source.failed.join(' · '))
          await panel.locator('.failed summary').click()
        }
      }
    }
  }
  note('核对独立、配对、真实模型与回退分母，确认失败编号和同题复测标签')
  await click(panel,'引用支持')
  assert.ok(reviewed.length&&rag.length)
  for(const key of ['reviewed','summary',...(data.review.later.length?['after/reviewed']:[])]){
    await panel.getByLabel('支持度评审方法').selectOption(key)
    const source=await saved('rag/'+key+'.json')
    for(const row of source){
      const card=panel.locator('article[data-method="'+row.method+'"]')
      assert.ok((await card.innerText()).includes(row.direct+' 条直接 · '+row.partial+' 条部分 · '+row.insufficient+' 条不足'))
      assert.equal(await card.locator('strong').innerText(),'直接支持 '+numbers(row.direct,row.n))
      assert.equal(row.n,row.direct+row.partial+row.insufficient)
    }
    if(key==='reviewed')await snap(page,'arena-evidence',panel)
  }
  report.reviewed=reviewed.length
  report.automatic=rag.length
  report.later=data.review.later.length
  note('对照复核原文与冻结映射，验证首条支持度三分类与比例')
  await click(panel,'业务边界')
  assert.equal(fixtures.length,86)
  assert.ok(!fixtures.some(({prior,current})=>'message' in prior||'answer' in current))
  assert.equal(before.full,before.compact)
  assert.ok(after.compact<after.full)
  assert.ok((await panel.innerText()).includes(after.compact.toLocaleString('zh-CN')+' B'))
  await snap(page,'arena-boundary',panel)
  for(const plan of [false,true]){
    await click(panel,plan?'多日训练':'单次找馆')
    for(const n of [8,9,25,26,50,100,180,220]){
      await panel.getByLabel('场馆规模').selectOption(String(n))
      await panel.getByLabel('适用馆排名').selectOption(String(n))
      const pair=fixtures.find(f=>f.current.plan===plan&&f.current.pages&&f.current.n===n&&f.current.eligible===n)
      assert.ok(pair)
      assert.equal(pair.prior.pages,1)
      assert.equal(pair.current.pages,Math.min(8,Math.floor(n/25)+1))
      assert.equal(pair.current.scanned,Math.min(n,200))
      assert.equal(pair.prior.status,n<=8?'ok':'none')
      assert.equal(pair.current.status,n<=180?'ok':'partial')
      const values=await panel.locator('.duel strong').allTextContents()
      assert.equal(values[0],n<=8?'第 8 家 · 次卡':'未找到')
      assert.equal(values[1],n<=180?'第 '+n+' 家 · 次卡':'范围不足，无法确定')
    }
  }
  report.fixtures=fixtures.length
  await click(panel,'失败复盘')
  const failures=await panel.innerText()
  for(const word of ['次数卡','第九家','sport-override','depleted'])assert.ok(failures.includes(word))
  await snap(page,'arena-failures',panel)
  await click(panel,'V2 历史基线')
  assert.equal(await page.locator('.tabs button').count(),5)
  assert.ok(data.agent.some(g=>g.path==='checks/review-arena'))
  await page.close()
  note('对照单次、多日的八种规模及查询上限，核对响应体积、历史失败与 V2 基线入口')
  const phone=await open(true)
  await phone.goto(origin+'/arena.html')
  const mobile=phone.locator('.revision')
  await mobile.waitFor()
  for(const tab of ['独立任务','本地模型','引用支持','业务边界','失败复盘']){
    await mobile.getByRole('button',{name:tab,exact:true}).tap()
    if(tab==='本地模型'){
      await mobile.getByLabel('复核记录').selectOption({index:2})
      assert.match(await mobile.innerText(),/干净副本/)
    }
    for(const w of [320,390]){
      await phone.setViewportSize({width:w,height:844})
      await width(phone)
    }
    if(tab==='业务边界'){
      await mobile.getByLabel('场馆规模').selectOption('220')
      await mobile.getByLabel('适用馆排名').selectOption('220')
      await snap(phone,'arena-limits-touch',mobile)
    }
  }
  await phone.close()
  note('独立看板无需业务接口，触屏切换五个分区并核对 320 与 390 像素宽度')
}
