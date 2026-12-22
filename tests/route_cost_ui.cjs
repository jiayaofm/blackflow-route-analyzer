/* Isolated browser and ledger. Review cost separately from route utility. */
const assert = require('node:assert/strict');
const { spawn } = require('node:child_process');
const { mkdtempSync, rmSync, rmdirSync } = require('node:fs');
const { tmpdir } = require('node:os');
const path = require('node:path');
const { chromium } = require('playwright');
const tmp = mkdtempSync(path.join(tmpdir(),'bf-price-'));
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
  page.setDefaultTimeout(15000);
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
  // Isolate rendering, even if the underlying heuristic or its defaults change.
  const reason='特殊落点 <限定> & "鸣笛"';
  await page.route('**/api/plan',async route=>{
    const resp=await route.fetch();
    const data=await resp.json();
    const customize=(plan,weight)=>{
      if (!plan) return;
      plan.movementWeight=weight;
      for(const step of plan.steps||[]){
        step.movementWeight=step.item ? weight : 0;
        if(step.item)step.keepReason=reason;
      }
    };
    customize(data.primary,0);
    customize(data.flight.walkBest,0);
    customize(data.flight.itemBest,0.5);
    for(const plan of data.routes) customize(plan,0);
    for(const plan of data.exploration){
      customize(plan,0.5);
      plan.score=12.25;
    }
    data.flight.items=[
      {name:'大飞',configured:true,source:'memory',movementWeight:4,uses:1,apCost:1},
      {name:'鸣笛',configured:true,source:'memory',movementWeight:0.5,uses:1,apCost:1},
      {name:'待核',configured:false,source:'manual'}
    ];
    await route.fulfill({response:resp,json:data});
  });
  await page.goto('http://127.0.0.1:'+port+'/');
  const card=page.locator('#exploration-list .card-explore').first();
  await card.waitFor();
  const initial=plans;
  assert.equal(await page.innerText('#primary .route-weight b'),'0.00');
  assert.equal(await page.locator('.route-row .route-score small').first().innerText(),'代价 0.00');
  assert.match(await page.innerText('#route-method'),/不扣路线收益/);
  assert.match(await card.locator('.score').innerText(),/路线收益\s*12\.25/);
  assert.equal(await card.locator('.route-weight b').innerText(),'0.50');
  const price=card.locator('details.step-weight');
  assert.equal(await price.locator('summary').innerText(),'代价 0.50');
  assert.equal(await price.locator('summary').getAttribute('title'),reason);
  await price.locator('summary').click();
  assert.equal(await price.locator('span').innerText(),reason);
  assert.equal(await page.innerText('#map-title'),'主地图');
  await card.locator('.explore-toggle').click();
  assert.equal(await page.innerText('#map-title'),'探索方案 1');
  await price.locator('summary').press('Space');
  assert.equal(await page.innerText('#map-title'),'探索方案 1');
  assert.equal(plans,initial);
  await page.locator('#flight-body').scrollIntoViewIfNeeded();
  assert.deepEqual(await page.locator('#flight-body .mem-compare b').allTextContents(),['鸣笛','大飞','待核']);
  assert.deepEqual(await page.locator('#flight-body .single-cost').allTextContents(),['代价 0.50','代价 4.00']);
  if(process.env.COST_SCREEN)await page.screenshot({path:process.env.COST_SCREEN});
  const tripValues=await page.evaluate(()=>{
    const box=document.createElement('div');
    const step={nodeId:'m1',name:'险路尽头',apAfter:0,cost:1,item:'大飞',movementWeight:4};
    const trip={apLeft:0,movementWeight:4,steps:[step],
      alternative:{apLeft:0,movementWeight:0.5,steps:[{...step,nodeId:'m2',item:'鸣笛',movementWeight:0.5}]}};
    window.Itinerary.render(box,trip,{nodes:[]});
    return [...box.querySelectorAll('.trip-total,.trip-cost')].map(el=>el.textContent);
  });
  assert.deepEqual(tripValues,['移动总代价 4.00','代价 4.00','备选全程代价 0.50','代价 0.50']);
  // Exercise the real API as well. The same reachable path must keep its score.
  await page.unroute('**/api/plan');
  let reference;
  const manual=page.locator('#flight-keep');
  await manual.evaluate(el=>el.closest('details').open=true);
  const config=()=>page.evaluate(()=>JSON.parse(localStorage.getItem('blackflow.route.v3')).flight);
  assert.equal(await manual.inputValue(),'');
  for (const [input,expected] of [['0',0],['1.25',1.25],['',undefined]]){
    const planned=page.waitForResponse(r=>r.url().endsWith('/api/plan'));
    await manual.fill(input);
    await manual.blur();
    assert.equal((await config()).keepCost,expected);
    const response=await planned;
    const payload=response.request().postDataJSON();
    assert.equal(payload.state.movementItems[0].keepCost,expected);
    const data=await response.json();
    const selected=data.exploration[0], amount=expected??0.75;
    const route={nodes:selected.nodes,score:selected.score};
    reference??=route;
    assert.deepEqual(route,reference);
    assert.equal(selected.movementWeight,amount);
    assert.equal(data.flight.items[0].movementWeight,amount);
    assert.equal(selected.steps[0].movementWeight,amount);
    await page.waitForFunction(expected=>document.querySelector('#exploration-list .route-weight b')?.textContent===expected,
      amount.toFixed(2));
    assert.equal(await card.locator('.step-weight').first().innerText(),'代价 '+amount.toFixed(2));
  }
  assert.deepEqual(errors,[]);
  console.log('ROUTE COST UI PASS');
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
