/* Isolated browser and ledger. The exploration preview must never replace the recommendation. */
const assert = require('node:assert/strict');
const { spawn } = require('node:child_process');
const { mkdtempSync, rmSync, rmdirSync } = require('node:fs');
const { tmpdir } = require('node:os');
const path = require('node:path');
const { chromium } = require('playwright');
const tmp = mkdtempSync(path.join(tmpdir(),'bf-explore-'));
const server = spawn(process.env.RUNTIME_PY||'python', ['-B','-u','-c',[
  'from pathlib import Path',
  'import server, history_db, sys',
  'history_db.DB = Path(sys.argv[1]) / "isolated.sqlite3"',
  's=server.build_server("127.0.0.1",0)',
  'print(s.server_port)',
  's.serve_forever()'
].join('\n'),tmp], {cwd:path.resolve(__dirname,'..'),windowsHide:true,stdio:['ignore','pipe','inherit']});
let browser;
(async()=>{
  const port = await new Promise((ok,fail)=>{
    server.once('error',fail);
    server.once('exit',code=>fail(Error('Server stopped '+code)));
    server.stdout.once('data',data=>ok(Number(data.toString().trim())));
  });
  browser=await chromium.launch({headless:true,executablePath:process.env.CHROME_PATH||
    'C:/Program Files/Google/Chrome/Application/chrome.exe'});
  const page=await browser.newPage({viewport:{width:1580,height:990}});
  page.setDefaultTimeout(7000);
  const errors=[];
  let plans=0;
  page.on('pageerror',e=>errors.push(e.message));
  page.on('request',r=>{if (r.url().endsWith('/api/plan')) ++plans});
  await page.addInitScript(()=>{
    const node=(id,type,x,y)=>({id,type,x,y,confirmed:true,existsConfirmed:true,revealed:true,
      completionStatus:id==='m0'?'current':'not-started'});
    const fog=(id,x,y)=>({...node(id,'unknown_fierce',x,y),source:'memory',confirmed:false,
      revealed:false,knowledgeReason:'game-fog',unknownKind:'combat',typeStatus:'unknown'});
    const edge=(from,to)=>({from,to,cells:1,observed:true,cellsKnown:true,
      structureStatus:'confirmed',cellsStatus:'confirmed'});
    const floor={schemaVersion:2,layer:4,difficulty:16,current:'m0',currentConfirmed:true,ap:2,
      riskMode:'conservative',huntPolicy:{mode:'avoid'},comboReserve:false,goal:{requireExit:false},
      nodes:[node('m0','forest_empty',.12,.32),node('m1','dangerous_end',.12,.72),
        node('m200','winding_path',.42,.32),node('m400','winding_path',.72,.32),
        fog('m500',.9,.32),fog('m401',.72,.72)],
      edges:[edge('m0','m1'),edge('m400','m500'),edge('m400','m401')],
      memoryGoods:[{id:'rogue_6_scrap_G_18',value:4,name:'无缘果',kind:'goods'}],
      flight:{name:'测试移动',uses:1,apCost:1,reachKind:'list',targets:['m200']}};
    localStorage.setItem('blackflow.route.v3',JSON.stringify(floor));
  });
  const planned=page.waitForResponse(r=>r.url().endsWith('/api/plan'));
  await page.goto('http://127.0.0.1:'+port+'/');
  const result=await (await planned).json();
  const cards=page.locator('#exploration-list .card-explore');
  await cards.first().waitFor();
  assert.equal(await cards.count(),2);
  const primaryText=await page.innerText('#primary');
  const saved=()=>page.evaluate(()=>localStorage.getItem('blackflow.route.v3'));
  const start=await saved(), initial=plans;
  const back=page.locator('#explore-back'),walk=page.locator('#walk-exit button');
  const button=i=>cards.nth(i).locator('.explore-toggle');
  const selected=async i=>{
    assert.equal(await cards.nth(i).evaluate(el=>el.classList.contains('is-preview')),true);
    assert.equal(await button(i).getAttribute('aria-pressed'),'true');
    assert.equal(await button(1-i).getAttribute('aria-pressed'),'false');
    assert.equal(await page.innerText('#map-title'),'探索方案 '+(i+1));
    assert.equal(await back.isVisible(),true);
    assert.equal(await page.locator('.trip-overlay .trip-order').count(),2);
    assert.equal(await page.locator('[data-from=m0][data-to=m200] .trip-jump').count(),1);
    assert.equal(await page.locator('.trip-transfer[data-from=m200][data-to=m400]').count(),1);
    const dest=result.exploration[i].nodes.at(-1);
    assert.equal(await page.locator('.trip-overlay [data-from=m400][data-to='+dest+']').count(),1);
    assert.equal(await page.locator('.node-on-route[data-id=m1]').count(),0);
  };
  const reset=async()=>{
    assert.equal(await page.locator('.card-explore.is-preview, .trip-overlay').count(),0);
    assert.equal(await back.isVisible(),false);
    assert.equal(await page.locator('.node-on-route[data-id=m1]').count(),1);
  };
  await reset();
  await cards.first().locator('.card-label').click();
  await selected(0);
  await cards.first().locator('summary').first().click();
  await cards.first().locator('button[data-target=m200]').click();
  await selected(0);
  assert.equal(await page.locator('.node-selected[data-id=m200]').count(),1);
  await button(1).press('Enter');
  await selected(1);
  if(process.env.EXPLORE_PREVIEW)await page.screenshot({path:process.env.EXPLORE_PREVIEW});
  await button(1).press('Space');
  await reset();
  await cards.first().locator('.steps li').last().click();
  await selected(0);
  await walk.click();
  assert.equal(await walk.getAttribute('aria-pressed'),'true');
  assert.equal(await page.locator('.edge-exit-preview').count(),1);
  assert.equal(await back.isVisible(),false);
  await button(1).click();
  await selected(1);
  assert.equal(await walk.getAttribute('aria-pressed'),'false');
  await back.click();
  await reset();
  assert.equal(await page.innerText('#primary'),primaryText);
  assert.equal(await saved(),start);
  assert.equal(plans,initial);
  await button(0).click();
  await page.click('#history-open');
  assert.match(await page.innerText('#hist-current'),/主推荐 m1\b/);
  await page.click('#history-close');
  await page.click('#btn-plan');
  await back.waitFor({state:'hidden'});
  await reset();
  assert.deepEqual(errors,[]);
  console.log('EXPLORATION PREVIEW UI PASS');
})().catch(e=>{console.error(e);process.exitCode=1}).finally(async()=>{
  await browser?.close();
  if(server.exitCode===null){
    const closed=new Promise(resolve=>server.once('close',resolve));
    server.kill();
    await closed;
  }
  for (const suffix of ['', '-journal', '-wal', '-shm']) {
    rmSync(path.join(tmp,'isolated.sqlite3'+suffix),{force:true});
  }
  rmdirSync(tmp);
});
