// Offline Playwright regression. Render the same cells as Desk.vue during a pending refresh.
import assert from 'node:assert/strict'
import {existsSync} from 'node:fs'
import test from 'node:test'
import {chromium} from 'playwright'
import {visitRow} from './browser-lab.mjs'

test('旧行的卡号与新流水同号时不允许撤销旧行',async()=>{
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||
    ['/usr/bin/chromium','/usr/bin/google-chrome'].find(existsSync)})
  try{
    const page=await browser.newPage()
    const row=(id,member,card)=>`<tr><td>#${id}<small>训练票</small></td><td></td><td></td>
      <td>#${member} / #${card}</td><td>有效到店</td>
      <td><button onclick="document.title='${id}'">撤销</button></td></tr>`
    await page.setContent(`<table><tbody>${row(5,1,6)}${row(60,1,6)}</tbody></table>`)
    const stale=page.locator('tbody tr').filter({hasText:'#1 / #6'}).first()
    assert.equal(await stale.getByText('#6').count(),1)
    assert.equal(await stale.locator('td:first-child').innerText().then(s=>s.startsWith('#5')),true)
    const target=visitRow(page,6,1,6)
    assert.equal(await target.count(),0)
    await page.locator('tbody').evaluate((body,html)=>body.insertAdjacentHTML('beforeend',html),row(6,1,6))
    assert.equal(await visitRow(page,6,1,60).count(),0)
    assert.equal(await visitRow(page,6,10,6).count(),0)
    await target.getByRole('button',{name:'撤销',exact:true}).click({timeout:12000})
    assert.equal(await page.title(),'6')
  }finally{await browser.close()}
})
