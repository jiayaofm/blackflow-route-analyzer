/* Only the view should change. Keep the planner, saved floor and journal isolated. */
const assert = require('node:assert/strict');
const { spawn } = require('node:child_process');
const { mkdtempSync, rmSync, rmdirSync } = require('node:fs');
const { tmpdir } = require('node:os');
const path = require('node:path');
const { createInterface } = require('node:readline');
const { chromium } = require('playwright');

const node = (id,type,x,y) => ({id,type,x,y,confirmed:true,existsConfirmed:true,revealed:true,
  completionStatus:id==='m0'?'current':'not-started'});
const edge = (from,to) => ({from,to,cells:1,observed:true,cellsKnown:true,
  structureStatus:'confirmed',cellsStatus:'confirmed'});
const floor = {schemaVersion:2,layer:4,difficulty:16,current:'m0',currentConfirmed:true,ap:2,
  comboReserve:false,riskMode:'conservative',huntPolicy:{mode:'avoid'},goal:{requireExit:false},
  nodes:[node('m0','forest_empty',.1,.38),node('m10','combat_elite',.4,.15),
    node('m20','lose_and_gain',.4,.46),node('m30','dangerous_end',.8,.15),
    node('m200','winding_path',.2,.78),node('m400','winding_path',.64,.78),
    {...node('m50','unknown_fierce',.84,.5),revealed:false,confirmed:false,knowledgeReason:'game-fog'}],
  edges:[edge('m0','m10'),edge('m10','m30'),edge('m0','m20'),edge('m20','m30'),
    edge('m20','m50'),edge('m400','m50')],
  flight:{name:'测试引擎',uses:1,apCost:1,reachKind:'list',targets:['m200']}};

// Stable two-step plans, independent of route scoring. A transfer is part of the first action.
function route(first, explore=false) {
  const last = explore ? {nodeId:'m50',name:'未知',exploration:true} : {nodeId:'m30',name:'险路尽头'};
  return {nodes:['m0',first.teleportTo || first.nodeId,last.nodeId],score:6,apLeft:0,
    routeClass:explore?'exploration':'legal',endKind:explore?'hunt':'exit',
    steps:[first,last].map((s,i)=>({cost:1,apBefore:2-i,apAfter:1-i,value:3,
      mode:s.item?'item':'move',typeId:floor.nodes.find(n=>n.id===s.nodeId).type,...s}))};
}
const primary = route({nodeId:'m10',name:'紧急作战'});
const trade = {nodeId:'m20',name:'失与得'};
const exploration = [route({nodeId:'m200',name:'曲折密道',item:floor.flight.name,teleportTo:'m400'},true),
  route(trade,true)];
const meta = {layer:4,ap:2,exit:{known:true,distance:2,path:['m0','m20','m30']}};

const tmp = mkdtempSync(path.join(tmpdir(),'bf-next-'));
const server = spawn(process.env.RUNTIME_PY || 'python',['-B','-u','-c',[
  'from pathlib import Path',
  'import server, history_db, sys',
  'history_db.DB = Path(sys.argv[1]) / "isolated.sqlite3"',
  's = server.build_server("127.0.0.1", 0)',
  'print(s.server_port)',
  's.serve_forever()'
].join('\n'),tmp],{cwd:path.resolve(__dirname,'..'),windowsHide:true,stdio:['ignore','pipe','inherit']});
const closed = new Promise(resolve=>server.once('close',resolve));
let browser;
(async()=>{
  const port = await new Promise((resolve,reject)=>{
    server.once('error',reject);
    server.once('exit',code=>reject(Error('Server stopped '+code)));
    createInterface({input:server.stdout}).once('line',line=>resolve(Number(line)));
  });
  browser = await chromium.launch({headless:true,executablePath:process.env.CHROME_PATH ||
    'C:/Program Files/Google/Chrome/Application/chrome.exe'});
  const page = await browser.newPage({viewport:{width:1580,height:990}});
  page.setDefaultTimeout(7000);
  const errors = [], requests = [];
  let result = {meta,primary,exploration,routes:[primary]};
  page.on('pageerror',e=>errors.push(e.message));
  await page.route('**/api/capture/pending',r=>r.fulfill({json:{pending:null}}));
  let snapshot = {status:'failed',reason:'no-game'};
  await page.route('**/api/memory/**',r=>r.fulfill({json:snapshot}));
  await page.route('**/api/plan',r=>{
    requests.push(r.request().postDataJSON().state);
    return r.fulfill({json:result});
  });
  await page.addInitScript(map=>{
    Object.defineProperty(window,'documentPictureInPicture',{value:undefined});
    localStorage.setItem('blackflow.route.v3',JSON.stringify(map));
  },floor);
  await page.goto('http://127.0.0.1:'+port+'/');
  await page.locator('#primary .steps').waitFor();
  const saved = ()=>page.evaluate(()=>localStorage.getItem('blackflow.route.v3'));
  const original = await saved();
  const toggle = page.locator('#next-step-toggle'), panel = page.locator('#next-step-panel');
  const walk = page.locator('#walk-exit button'), previews = page.locator('#exploration-list .explore-toggle');
  async function checkMap(nodes,legs) {
    const ids = await page.locator('#layer-nodes .node-on-route').evaluateAll(els=>els.map(e=>e.dataset.id));
    assert.deepEqual(ids.sort(),[...nodes].sort());
    const edges = await page.locator('.edge-on-path, .edge-exit-preview, .trip-overlay [data-from]')
      .evaluateAll(els=>els.map(e=>e.dataset.from+'-'+e.dataset.to));
    assert.deepEqual(edges.sort(),[...legs].sort());
  }
  async function fullRoute() {
    assert.equal(await toggle.getAttribute('aria-pressed'),'false');
    assert.ok(await panel.isHidden());
    await checkMap(primary.nodes,['m0-m10','m10-m30']);
  }
  async function firstStep(plan,source=/主推荐|主路线/) {
    const [step,later] = plan.steps;
    assert.equal(await toggle.getAttribute('aria-pressed'),'true');
    await panel.waitFor();
    const text = await panel.innerText();
    assert.match(text,source);
    for (const word of [step.nodeId,step.name,step.item || '步行']) assert.ok(text.includes(word),text);
    assert.match(text,/行动力|AP/);
    assert.ok(!text.includes(later.nodeId),text);
    const nodes = ['m0',step.nodeId], legs = ['m0-'+step.nodeId];
    if (step.teleportTo) {
      assert.ok(text.includes(step.teleportTo),text);
      nodes.push(step.teleportTo);
      legs.push(step.nodeId+'-'+step.teleportTo);
      assert.equal(await page.locator('.trip-jump').count(),1);
      assert.equal(await page.locator('.trip-transfer').count(),1);
      assert.equal(await page.locator('.trip-order').count(),1);
    }
    await checkMap(nodes,legs);
  }

  await fullRoute();
  await toggle.click();
  await firstStep(primary);
  const [popup] = await Promise.all([page.waitForEvent('popup'), panel.locator('.step-pop').click()]);
  const windowStep = popup.locator('.step-panel');
  await windowStep.filter({hasText:'紧急作战'}).waitFor();
  assert.match(await windowStep.innerText(),/零件掉落/);
  await previews.nth(0).click();
  await firstStep(exploration[0],/探索方案\s*1/);
  assert.match(await windowStep.innerText(),/曲折密道/);
  assert.match(await windowStep.innerText(),/传送至 m400/);
  await previews.nth(1).click();
  await firstStep(exploration[1],/探索方案\s*2/);
  await page.click('#explore-back');
  await firstStep(primary);
  await walk.click();
  assert.ok(await panel.isHidden());
  assert.equal(await walk.getAttribute('aria-pressed'),'true');
  assert.equal(await page.locator('.edge-exit-preview').count(),2);
  await checkMap(meta.exit.path,['m0-m20','m20-m30']);
  await walk.click();
  await firstStep(primary);
  await Promise.all([popup.waitForEvent('close'), toggle.click()]);
  await fullRoute();
  assert.equal(await saved(),original);
  assert.equal(requests.length,1);

  // A new result must replace the visible step, including when no route remains.
  await toggle.click();
  const updated = route(trade);
  result = {meta,primary:updated,routes:[updated]};
  await page.click('#btn-plan');
  await panel.filter({hasText:updated.steps[0].name}).waitFor();
  await firstStep(updated);
  assert.deepEqual(requests[1],requests[0]);
  result = {meta,primary:null,routes:[],blocked:'no-legal-route'};
  await page.click('#btn-plan');
  await page.locator('#blocked').waitFor();
  if (await panel.isVisible()) assert.doesNotMatch(await panel.innerText(),/m20|失与得/);
  await checkMap([],[]);
  assert.equal(requests.length,3);
  // A failed read must not offer the last move. A good read starts a new plan
  // at the observed position, never at the assumed second node of the old plan.
  await page.getByText('示例、导入与导出',{exact:true}).click();
  await page.click('#btn-sample');
  await page.waitForFunction(()=>document.querySelector('#status').textContent.includes('规划完成'));
  const moved = {...floor, current:'m10', currentVerified:true, ap:1, zone:4, zoneId:'zone_4',
    nodes:floor.nodes.map(n=>({...n,source:'memory',typeVerified:n.revealed,
      completionStatus:n.id==='m10'?'current':n.id==='m0'?'completed':'not-started'})),
    edges:floor.edges.map(e=>({...e,source:'memory'}))};
  delete moved.flight;
  snapshot = {status:'ok',session:'offline',sampledAt:new Date().toISOString(),
    map:moved,grade:16,relics:[],goods:[],originium:12};
  const exit = {...primary,nodes:['m10','m30'],endKind:'exit',steps:[{...primary.steps[1],kind:'exit'}]};
  result = {meta:{layer:4,ap:1},primary:exit,routes:[exit]};
  await panel.locator('.step-read').click();
  await panel.filter({hasText:'从此处离层'}).waitFor();
  assert.equal(requests.at(-1).current,'m10');
  assert.match(await panel.innerText(),/m10 → m30/);
  snapshot = {status:'failed',reason:'no-game'};
  await panel.locator('.step-read').click();
  await panel.filter({hasText:'还没有更新位置'}).waitFor();
  assert.doesNotMatch(await panel.innerText(),/m10 → m30/);
  await checkMap([],[]);
  assert.deepEqual(errors,[]);
  console.log('NEXT STEP UI PASS');
})().catch(e=>{console.error(e);process.exitCode=1}).finally(async()=>{
  await browser?.close();
  if (server.exitCode===null) server.kill();
  await closed;
  for (const suffix of ['','-journal','-wal','-shm']) {
    rmSync(path.join(tmp,'isolated.sqlite3'+suffix),{force:true});
  }
  rmdirSync(tmp);
});
