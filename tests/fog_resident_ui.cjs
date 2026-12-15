// Offline floor 2.1 regression. All 17 cells were read, with no roaming residents.
const assert = require('node:assert/strict');
const {spawn} = require('node:child_process');
const {resolve} = require('node:path');
const {createInterface} = require('node:readline');
const {chromium} = require('playwright');

function floor21() {
  const types = {
    m3:'unknown_sly', m103:'unknown_sly', m203:'dangerous_end', m303:'unknown_fierce',
    m2:'forest_empty', m202:'unknown_sly', m302:'forest_empty',
    m1:'combat_normal', m101:'forest_empty', m201:'unknown_sly', m301:'unknown_sly', m401:'unknown_sly',
    m0:'forest_empty', m100:'combat_normal', m200:'forest_empty', m300:'forest_empty', m400:'unknown_sly',
  };
  const nodes = Object.entries(types).map(([id,type])=>{
    const code=Number(id.slice(1)), x=Math.floor(code/100), y=code%100;
    const revealed=!type.startsWith('unknown');
    return {id,type,gridXY:[x,y],x:.1+x*.2,y:.85-y*.23,source:'memory',
      existsConfirmed:true,confirmed:revealed,revealed,markerRead:{roamer:false},
      knowledgeReason:revealed?'confirmed':'game-fog',
      completionStatus:id==='m0'?'current':'not-started'};
  });
  const edges = [[3,103],[103,203],[203,303],[202,302],[1,101],[101,201],[201,301],[301,401],
    [0,100],[100,200],[200,300],[300,400],[3,2],[2,1],[1,0],[303,302],[302,301],[301,300],
    [401,400]].map(([a,b])=>({from:'m'+a,to:'m'+b,cells:1,observed:true,cellsKnown:true,
      source:'memory',structureStatus:'confirmed',cellsStatus:'confirmed'}));
  return {schemaVersion:2,layer:2,difficulty:16,ap:6,nodes,edges,current:'m0',currentConfirmed:true,
    memoryZoneId:'zone_2',memoryStart:'m0',squadId:'civilization',goal:{requireExit:true}};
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
  browser=await chromium.launch({headless:true,
    executablePath:process.env.CHROME_PATH || 'C:/Program Files/Google/Chrome/Application/chrome.exe'});
  const page=await browser.newPage({viewport:{width:1620,height:950}});
  page.setDefaultTimeout(9000);
  const errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  await page.addInitScript(map=>localStorage.setItem('blackflow.route.v3',JSON.stringify(map)),floor21());
  const dot=id=>page.locator('#layer-nodes [data-id='+id+'] .node-dot');
  const card=page.locator('#atlas-card'), choices=page.locator('#fog-choices');
  const roamer=card.locator('[data-marker=roamer]');
  async function hover(id) {
    await dot(id).hover();
    await card.locator('#atlas-meta').filter({hasText:id}).waitFor();
  }
  const candidates=box=>box.locator('button[data-type]:visible').evaluateAll(
    buttons=>buttons.map(b=>b.dataset.type).sort());
  async function recompute(action, expected) {
    const [response]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('/api/fog')),action()]);
    const data=await response.json();
    assert.equal(data.template,'2.1');
    assert.equal(data.start,'m0');
    assert.equal(data.feasible,true,data.reason);
    assert.equal(data.rows.m303.distance,6);
    assert.deepEqual(data.rows.m303.candidates.slice().sort(),expected);
    await page.keyboard.press('Escape');
    if (!await page.locator('#fog-grid').isVisible()) await page.click('#fog-title');
    await page.locator('#fog-grid button').filter({hasText:'m303'}).click();
    assert.deepEqual(await candidates(choices),expected);
    await hover('m303');
    assert.equal(await page.innerText('#atlas-name'),'未知的凶戾');
    assert.match(await roamer.innerText(),/读取无标记/);
    assert.deepEqual(await candidates(card),expected);
    for (const box of [choices,card]) {
      assert.equal(/本层没有流窜.*居民.*已排除居民据点/.test(await box.innerText()), !expected.includes('resident'));
      assert.equal(await box.locator('[data-type][aria-pressed=true]').count(),0);
    }
    assert.equal(await page.locator('#fog-clear').isVisible(),false);
    assert.equal(await page.locator('#fog-status.conflict').count(),0);
    await page.keyboard.press('Escape');
  }
  const elite=['combat_elite'];
  await recompute(()=>page.goto('http://127.0.0.1:'+port),elite);
  await page.locator('#fog-panel .fog-options > summary').click();
  await recompute(()=>page.uncheck('#fog-hide-seen'),['combat_elite','combat_normal']);
  await recompute(()=>page.check('#fog-hide-seen'),elite);
  // The marker elsewhere on the floor matters even though m303 itself stays unmarked.
  await hover('m302');
  await recompute(()=>roamer.click(),['combat_elite','resident']);
  // Removing the last marker must also clear a now impossible resident hypothesis.
  await choices.locator('[data-type=resident]').click();
  await choices.locator('[data-type=resident][aria-pressed=true]').waitFor();
  await page.locator('#fog-clear').waitFor();
  await hover('m302');
  assert.match(await roamer.innerText(),/手动添加/);
  await recompute(()=>roamer.click(),elite);
  assert.deepEqual(errors,[]);
  console.log('FOG RESIDENT UI PASS');
})().catch(e=>{console.error(e);process.exitCode=1}).finally(async()=>{
  await browser?.close();
  server.kill();
});
