// Uses only offline map fixtures. The optional fifth-floor snapshot stays local.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const {chromium} = require('playwright');
const {spawn} = require('node:child_process');
const {createInterface} = require('node:readline');
const {resolve} = require('node:path');
const server = spawn(process.env.RUNTIME_PY || 'python', ['-B','-u','-c',`
import json, sys, memory_sync, server
sys.path.insert(0, "tests")
from test_ending_marks import board, row
memory_sync.sync = lambda *a, **kw: dict(status="unknown", reason="offline")
def ok(value):
    return dict(status="ok", value=value)
def sample(count):
    raw = board(4)
    raw["ap"] = 1
    row(raw,100).update(type=0x400,attach=[])
    stock = [dict(id="rogue_6_scrap_M_03",key="engine",value=1,useCnt=1,equipped=False)]
    stock += [dict(id="rogue_6_scrap_P_06",key="paint"+str(i),value=1,useCnt=0,
                   equipped=False) for i in range(count)]
    return memory_sync.format_snapshot(dict(theme="rogue_6", grade=16, status="ok",
        session="concepts", map=ok(raw), relics=ok([]),
        goods=ok(dict(walking=True, limit=10, items=stock))))
s=server.build_server("127.0.0.1",0)
print(json.dumps([s.server_port, sample(3), sample(0)]))
s.serve_forever()
`],{cwd:resolve(__dirname,'..'),windowsHide:true,stdio:['ignore','pipe','ignore']});
let browser;
(async()=>{
  const [port, paint, empty]=await new Promise((ok,fail)=>{
    server.once('error',fail);
    server.once('exit',v=>fail(Error('Server exited '+v)));
    createInterface({input:server.stdout}).once('line',line=>ok(JSON.parse(line)));
  });
  browser=await chromium.launch({executablePath:process.env.CHROME_PATH||
    'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
  const p=await browser.newPage({viewport:{width:1920,height:1100}});
  p.setDefaultTimeout(30000);
  const errors=[];
  p.on('pageerror',e=>errors.push(e.message));
  let snapshot;
  await p.route('**/api/memory/snapshot',route=>route.fulfill({json:snapshot}));
  await p.goto('http://127.0.0.1:'+port);
  await p.waitForFunction(()=>!!document.querySelector('#mem-read').onclick);
  const read=async data=>{
    snapshot={...data,sampledAt:new Date().toISOString()};
    const pending=p.waitForResponse(r=>{
      if(!r.url().endsWith('/api/plan'))return false;
      const s=r.request().postDataJSON().state;
      return s.layer===data.map.layer && s.ownedParts.length===data.goods.length;
    });
    await p.click('#mem-read');
    return (await pending).json();
  };
  const boosted=await read(paint);
  assert.equal(boosted.primary.steps[0].mode,'item');
  assert.equal(boosted.primary.steps[0].conceptBonus,9);
  await p.waitForFunction(()=>document.querySelector('#concept-advice').innerText.includes('失与得 +9 分'));
  await p.locator('.steps .item-effect').filter({hasText:'涂装阿戈尔 ×3'}).first().waitFor();
  if(process.env.CONCEPT_SCREENSHOT)await p.screenshot({path:process.env.CONCEPT_SCREENSHOT});
  const plain=await read(empty);
  assert.equal(plain.primary.steps[0].mode,'move');
  await p.locator('#concept-advice').waitFor({state:'hidden'});
  if(process.env.FIFTH_REPLAY){
    const fifth=JSON.parse(fs.readFileSync(process.env.FIFTH_REPLAY,'utf8'));
    const actual=await read(fifth);
    assert.equal(actual.mobilityReserve.landing, fifth.map.endingMarks.target);
    assert.equal(actual.primary.nodes.at(-1), actual.itinerary?.checkpoint || fifth.map.endingMarks.target);
    await p.waitForFunction(id=>document.querySelector('#reserve-advice').textContent.includes(id),
      actual.itinerary?.checkpoint || fifth.map.endingMarks.target);
    if (actual.itinerary) {
      const trip = actual.itinerary;
      assert.equal(trip.nodes.at(-1), fifth.map.endingMarks.entry);
      assert.equal(await p.locator('.trip-line').count(), trip.steps.length + (trip.alternative ? 2 : 0));
      assert.equal(await p.locator('.trip-main > .trip-step').count(), trip.steps.length);
      assert.ok(await p.locator('.trip-caption').count() >= 2);
      assert.equal(await p.locator('.edge-on-path').count(), 0);
      assert.equal(await p.locator('.trip-main > .trip-step .trip-fog').count(),
        trip.steps.filter(s=>s.fog).length);
      assert.equal(await p.locator('.trip-after .trip-line').first().evaluate(n=>getComputedStyle(n).strokeDasharray),'none');
      if (trip.alternative) assert.match(await p.innerText('.trip-main'), /只选一格/);
      if (trip.checkpoint) assert.equal(await p.innerText('.card-primary .card-label'), '当前可走段');
    }
    console.log(actual.primary.nodes, await p.textContent('#concept-advice'));
    if(process.env.FIFTH_SCREENSHOT) await p.screenshot({path:process.env.FIFTH_SCREENSHOT});
    if (actual.itinerary?.alternative) {
      // Replay at the shop and after the pact without saving any player data.
      const trip = actual.itinerary, sample = structuredClone(fifth);
      const visit = async index => {
        for (const n of sample.map.nodes) {
          const i = trip.nodes.indexOf(n.id);
          if (i>=0 && i<=index) Object.assign(n,{completed:true,completionStatus:i===index?'current':'completed'});
        }
        sample.map.current=trip.nodes[index];
        sample.map.ap=trip.steps[index-1].apAfter;
        sample.goods=structuredClone(fifth.goods);
        for(const step of trip.steps.slice(0,index)) {
          if (!step.item) continue;
          const part=sample.goods.find(v=>v.name===step.item && v.remainingUses>0);
          part.useCnt=--part.remainingUses;
        }
        sample.goods=sample.goods.filter(v=>v.remainingUses!==0);
        const result=await read(sample);
        await p.waitForFunction(id=>document.querySelector('#reserve-advice').textContent.includes(id),
          result.itinerary.checkpoint);
        assert.equal(await p.innerText('.card-primary .card-label'),'当前可走段');
        assert.equal(result.itinerary.checkpoint,result.primary.nodes.at(-1));
        assert.equal(result.primary.nodes[1],result.itinerary.nodes[1]);
        return result;
      };
      const shop=trip.steps.findIndex(s=>s.role==='branch');
      const island=await visit(shop);
      assert.equal(island.primary.nodes[2],fifth.map.endingMarks.fourth);
      assert.match(await p.innerText('#reserve-advice'), /拿契后重新读取/);
      Object.assign(sample.map.endingMarks,{pact:true,fourth:null,target:fifth.map.endingMarks.entry});
      const after=await visit(trip.steps.findIndex(s=>s.role==='fourth')+1);
      const eye=trip.steps.find(s=>s.role==='ideal');
      assert.equal(after.primary.nodes[1],eye.nodeId);
      assert.equal(after.primary.nodes.at(-1),fifth.map.endingMarks.entry);
      assert.match(await p.innerText('#reserve-advice'), /回程路线抵达真入口/);
      assert.match(await p.innerText('.trip-main'), /清除理想源返还 2 AP/);
      assert.ok(after.flight.items.find(i=>i.name===eye.item).currentTargets.includes(eye.nodeId));
      if (process.env.RETURN_SCREENSHOT) await p.screenshot({path:process.env.RETURN_SCREENSHOT});
      assert.equal(await p.locator('.trip-before .trip-line').count(),0);
    }
  }
  assert.deepEqual(errors,[]);
  console.log('CONCEPT UI PASS');
})().catch(e=>{console.error(e);process.exitCode=1}).finally(async()=>{await browser?.close();server.kill()});
