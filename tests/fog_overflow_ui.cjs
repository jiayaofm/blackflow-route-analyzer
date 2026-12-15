// Offline regression for the 11-node floor 1.2 map. No game or saved run is needed.
const assert = require('node:assert/strict');
const {spawn} = require('node:child_process');
const {resolve} = require('node:path');
const {createInterface} = require('node:readline');
const {chromium} = require('playwright');

function floor12() {
  // Three visible normal battles leave just one slot in the historical table
  // for two fierce fog cells, both at distance 3. The labels stay unknown.
  const types = {
    m1:'combat_normal', m100:'forest_empty', m101:'forest_empty', m102:'combat_normal',
    m200:'unknown_sly', m201:'combat_normal', m202:'forest_empty',
    m300:'unknown_fierce', m301:'unknown_sly', m302:'unknown_fierce', m401:'dangerous_end',
  };
  const nodes = Object.entries(types).map(([id,type])=>{
    const index = Number(id.slice(1)), x = Math.floor(index/100), y = index%100;
    const revealed = !type.startsWith('unknown');
    return {id,type,x:0.1+x*0.2,y:0.8-y*0.3,gridXY:[x,y],source:'memory',
      existsConfirmed:true,confirmed:revealed,revealed,
      knowledgeReason:revealed?'confirmed':'game-fog',
      completionStatus:id==='m101'?'current':'not-started'};
  });
  const edges = [[1,101],[101,201],[101,100],[101,102],[100,200],[200,300],
    [102,202],[202,302],[300,301],[302,301],[301,401]].map(([a,b])=>({
    from:'m'+a,to:'m'+b,cells:1,observed:true,cellsKnown:true,source:'memory',
    structureStatus:'confirmed',cellsStatus:'confirmed',
  }));
  return {schemaVersion:2,layer:1,difficulty:16,ap:6,nodes,edges,current:'m101',
    currentConfirmed:true,memoryZoneId:'zone_1',squadId:'civilization',goal:{requireExit:true}};
}

const server = spawn(process.env.RUNTIME_PY || 'python',['-B','-u','-c',
  'import server; s=server.build_server("127.0.0.1",0); print(s.server_port); s.serve_forever()'],
  {cwd:resolve(__dirname,'..'),windowsHide:true,stdio:['ignore','pipe','inherit']});
let browser;
(async()=>{
  const port = await new Promise((ok,fail)=>{
    server.once('error',fail);
    server.once('exit',code=>fail(Error('Server stopped: '+code)));
    createInterface({input:server.stdout}).once('line',line=>ok(Number(line)));
  });
  browser = await chromium.launch({headless:true,
    executablePath:process.env.CHROME_PATH || 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe'});
  const page = await browser.newPage({viewport:{width:1620,height:950}});
  page.setDefaultTimeout(9000);
  const errors = [];
  page.on('pageerror',e=>errors.push(e.message));
  await page.addInitScript(map=>localStorage.setItem('blackflow.route.v3',JSON.stringify(map)),floor12());
  const planResponse = ()=>page.waitForResponse(r=>r.url().endsWith('/api/plan'));
  const fogResponse = ()=>page.waitForResponse(r=>r.url().endsWith('/api/fog'));
  const initialPlan = planResponse(), initialFog = fogResponse();
  await page.goto('http://127.0.0.1:'+port);
  const first = await initialPlan;
  assert.equal(first.status(),200);
  const stateBefore = first.request().postDataJSON().state;
  const routeBefore = (await first.json()).primary;
  assert.ok(routeBefore?.nodes.length > 1,'Fixture should have a recommended route');
  const saved = ()=>page.evaluate(()=>localStorage.getItem('blackflow.route.v3'));
  const mapBefore = await saved();
  const info = await (await initialFog).json();
  assert.equal(info.template,'1.2');
  assert.equal(info.start,'m101');
  assert.equal(info.feasible,true,info.reason);
  for (const id of ['m300','m302']) {
    assert.equal(info.rows[id].distance,3);
    assert.deepEqual(info.rows[id].candidates,['combat_elite']);
  }
  assert.ok(info.rows.m301.candidates.length>0);
  const panel = page.locator('#fog-panel');
  const card = page.locator('#atlas-card');
  const candidates = async container=>
    container.locator('button[data-type]:visible').evaluateAll(btns=>btns.map(b=>b.dataset.type).sort());
  await page.click('#fog-title');
  await page.locator('#fog-grid button').filter({hasText:'m300'}).click();
  const choices = page.locator('#fog-choices');
  assert.match(await panel.innerText(),/上限/);
  assert.deepEqual(await candidates(choices),['combat_elite']);
  const node = page.locator('#layer-nodes [data-id=m300] .node-dot');
  await node.hover();
  await card.waitFor();
  assert.match(await card.innerText(),/上限/);
  assert.equal(await page.innerText('#atlas-name'),'未知的凶戾');
  assert.deepEqual(await candidates(card),['combat_elite']);
  assert.equal(await card.locator('[data-type=combat_elite]').getAttribute('aria-pressed'),'false');
  await page.keyboard.press('Escape');
  await panel.locator('.fog-options > summary').click();
  const unfiltered = fogResponse();
  await page.uncheck('#fog-hide-seen');
  const full = await (await unfiltered).json();
  const both = ['combat_elite','combat_normal'];
  for (const id of ['m300','m302']) assert.deepEqual(full.rows[id].candidates.slice().sort(),both);
  await choices.locator('[data-type=combat_normal]').waitFor();
  assert.deepEqual(await candidates(choices),both);
  await node.hover();
  await card.locator('[data-type=combat_normal]').waitFor();
  assert.deepEqual(await candidates(card),both);
  await card.locator('[data-type=combat_elite]').click();
  await card.getByText('撤销本格假设').waitFor();
  await page.keyboard.press('Escape');
  // Explicit replanning persists a normalized map. Check storage before that save.
  assert.ok((await saved())===mapBefore,'Fog hypotheses must not overwrite the saved map');
  const replan = planResponse();
  await page.keyboard.press('Control+Enter');
  const second = await replan;
  assert.equal(second.status(),200);
  assert.deepEqual(second.request().postDataJSON().state,stateBefore);
  assert.deepEqual((await second.json()).primary.nodes,routeBefore.nodes);
  assert.deepEqual(errors,[]);
  console.log('FOG OVERFLOW UI PASS');
})().catch(e=>{console.error(e);process.exitCode=1}).finally(async()=>{
  await browser?.close();
  server.kill();
});
