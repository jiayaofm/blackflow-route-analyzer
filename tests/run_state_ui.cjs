// Local fixtures only. The test never calls the live reader.
const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const {spawn} = require('node:child_process');
const {createInterface} = require('node:readline');
const server = spawn(process.env.RUNTIME_PY || 'python', ['-B','-u','-c',`
import json, memory_sync, server
def ok(value):
    return dict(status="ok",value=value)
fixture = json.load(open("tests/memory_sample.json"))
fixture.update(map=ok(json.load(open("tests/memory_visible.json"))),
    session="saved-game", goods=ok(dict(items=[],walking=True,limit=10)))
memory_sync.read_run=lambda:None
s=server.build_server("127.0.0.1",0)
print(json.dumps([s.server_port, memory_sync.format_snapshot(fixture)]))
s.serve_forever()
`], {cwd:require('node:path').resolve(__dirname,'..'),windowsHide:true,stdio:['ignore','pipe','inherit']});
let browser;
(async()=>{
  const [port, data]=await new Promise((ok,fail)=>{
    server.once('error',fail);
    server.once('exit',v=>fail(Error('Server exited '+v)));
    createInterface({input:server.stdout}).once('line',line=>ok(JSON.parse(line)));
  });
  browser = await chromium.launch({executablePath:process.env.CHROME_PATH ||
    'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
  const p = await browser.newPage({viewport:{width:1440,height:800}});
  const errors=[];
  p.setDefaultTimeout(8000);
  p.on('pageerror',e=>errors.push(e.message));
  await p.route('**/api/memory/snapshot',route=>route.fulfill({json:{...data,sampledAt:new Date().toISOString()}}));
  const url='http://127.0.0.1:'+port;
  await p.goto(url);
  const ready = ()=>p.waitForFunction(()=>!!document.querySelector('#mem-read').onclick);
  await ready();
  const state = ()=>p.evaluate(()=>JSON.parse(localStorage.getItem('blackflow.route.v3')));
  const read = async()=>{
    const old=(await state())?.revision || 0;
    const payload=p.waitForRequest(r=>r.url().endsWith('/api/plan') && r.postDataJSON().state.revision > old);
    await p.click('#mem-read');
    await p.waitForFunction(()=>document.querySelector('#mem-note').textContent.includes('已同步'));
    return (await payload).postDataJSON().state;
  };
  const band = data.relics.find(r=>r.kind==='band');
  const bands = (...ids)=>{ data.relics=ids.map(id=>({...band,id:'rogue_6_band_'+id})); };
  const check=(s,grade,squad,level)=>assert.deepEqual([s.difficulty,s.squadId,s.civilization.tier],[grade,squad,level]);
  assert.equal(band.id,'rogue_6_band_25');
  check(await read(),16,'civilization',2);
  assert.equal(await p.innerText('#run-grade'),'N16');
  assert.match(await p.innerText('#run-tier'),/Ⅱ/);
  assert.match(await p.innerText('#run-effect'),/\+2 AP.*4 件/);
  assert.equal(await p.locator('#run-panel details[open]').count(),0);
  assert.ok(await p.locator('#squad').isHidden());
  assert.ok(await p.locator('#combo-panel').isVisible());
  assert.ok(await p.locator('#run-panel').evaluate(el=>el.scrollWidth<=el.clientWidth));
  assert.ok(await p.locator('#btn-plan').evaluate(el=>el.getBoundingClientRect().bottom<=innerHeight));
  await p.click('#adjust-run');
  await p.selectOption('#difficulty','13');
  await p.selectOption('#civ-tier','0');
  check(await state(),13,'civilization',0);
  await p.reload();
  await ready();
  check(await read(),13,'civilization',0);
  assert.match(await p.innerText('#run-tier'),/未强化/);
  await p.click('#adjust-run');
  await p.click('#reset-run');
  check(await state(),16,'civilization',2);
  await p.selectOption('#civ-tier','1');
  data.session='another-game';
  data.grade=data.map.difficulty=9;
  bands(2);
  check(await read(),9,'commander','unknown');
  assert.equal(await p.innerText('#run-squad'),'指挥分队');
  assert.equal(await p.innerText('#run-tier'),'强化 Ⅰ');
  assert.doesNotMatch(await p.innerText('#run-panel'),/清除理想源/);
  await p.click('#mem-undo');
  check(await state(),16,'civilization',1);
  data.session='no-band';
  data.grade=data.map.difficulty=15;
  bands();
  check(await read(),15,'','unknown');
  assert.equal(await p.innerText('#run-squad'),'分队待补');
  await p.selectOption('#squad','civilization');
  await p.selectOption('#civ-tier','2');
  check(await read(),15,'civilization',2);
  await p.click('#reset-run');
  check(await state(),15,'','unknown');
  bands(16,25);
  check(await read(),15,'','unknown');
  bands(15);
  data.grade=data.map.difficulty=0;
  check(await read(),0,'civilization',0);
  // Migrate a saved map from before the sidebar supported automatic tiers.
  await p.evaluate(band=>{
    const key='blackflow.route.v3', m=JSON.parse(localStorage.getItem(key));
    delete m.profile;
    m.civilization.tier='unknown';
    m.memoryRelics=[band];
    localStorage.setItem(key, JSON.stringify(m));
  },band);
  await p.reload();
  await ready();
  assert.equal(await p.innerText('#run-tier'),'强化 Ⅱ');
  assert.deepEqual(errors,[]);
  console.log('RUN STATE UI PASS');
})().catch(e=>{console.error(e);process.exitCode=1;}).finally(async()=>{
  if(browser)await browser.close();
  server.kill();
});
