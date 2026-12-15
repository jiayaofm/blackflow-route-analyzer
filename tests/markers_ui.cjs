// Offline replays and synthetic snapshots only. No live game reads.
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const {spawn}=require('node:child_process');
const {mergeCandidates}=require('../web/merge.js');
const old={id:'old',x:.5,y:.5,type:'unknown_sly',confirmed:false,source:'memory',
  markerRead:{roamer:true},manualMarkers:{fruit:true}};
for(const preserve of [false,true]){
  const merged=mergeCandidates({oldNodes:[old],rawNodes:[{id:'new',x:.5,y:.5,type:'unknown_sly',
    source:'screenshot',confirmed:false}],preserve});
  assert.equal(merged.nodes[0].confirmed,false);
  assert.equal(merged.nodes[0].manualMarkers?.fruit,preserve?true:undefined);
  assert.ok(!merged.nodes[0].markerRead);
}
const server=spawn(process.env.RUNTIME_PY||'python',['-B','-u','-c',[
  'import json,memory_sync as m,server',
  'raw=json.load(open("tests/memory_visible.json"))',
  'sample=json.load(open("tests/memory_sample.json"))',
  'next(n for n in raw["nodes"] if n["key"]==300)["attach"]=["rogue_6_bubble_07"]',
  'next(n for n in raw["nodes"] if n["key"]==100)["attach"]=["rogue_6_bubble_01"]',
  'sample.update(session="A",map=dict(status="ok",value=raw),goods=dict(status="ok",value=dict(items=[],walking=True)))',
  'second=dict(sample,session="II",map=dict(status="ok",value=json.load(open("tests/memory_roamers.json"))),relics=dict(status="ok",value=[]))',
  'samples=iter([second])',
  'm.read_run=lambda:next(samples,sample)',
  's=server.build_server("127.0.0.1",0)',
  'print(s.server_port)',
  's.serve_forever()'
].join(';')],{cwd:require('node:path').resolve(__dirname,'..'),windowsHide:true,stdio:['ignore','pipe','inherit']});
let browser;
(async()=>{
 const port=await new Promise((ok,fail)=>{
   server.once('error',fail);server.once('exit',code=>fail(Error('Server stopped '+code)));
   server.stdout.once('data',buf=>ok(Number(String(buf).trim())));
 });
 browser=await chromium.launch({executablePath:process.env.CHROME_PATH||'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
 const p=await browser.newPage({viewport:{width:1620,height:950}});
 p.setDefaultTimeout(8500);
 const errors=[];p.on('pageerror',e=>{console.log(e);errors.push(e)});
 const state=()=>p.evaluate(()=>JSON.parse(localStorage.getItem('blackflow.route.v3')));
 const node=async id=>(await state()).nodes.find(n=>n.id===id);
 const dot=id=>p.locator('#layer-nodes [data-id='+id+'] .node-dot');
 const badge=(id,key)=>p.locator('#layer-nodes [data-id='+id+'] .atlas-badge[data-marker='+key+']');
 const card=p.locator('#atlas-card');
 const btn=key=>card.locator('[data-marker='+key+']');
 let variant='base';
 await p.route('**/api/memory/snapshot',async route=>{
   const response=await route.fetch(),json=await response.json();
   const read=(id,value)=>json.map.nodes.find(n=>n.id===id).markerRead=value;
   if(variant==='move'){
     read('m100',{roamer:false,fruit:false});
     read('m201',{roamer:true,fruit:false});
     read('m300',null);
   }
   if(variant==='agree')read('m300',{roamer:true,fruit:true});
   if(variant==='other')json.session='B';
   await route.fulfill({response,json});
 });
 const sync=async v=>{
   variant=v;await p.click('#mem-read');
   await p.waitForFunction(()=>document.querySelector('#mem-note').textContent.includes('已同步'));
 };
 await p.goto('http://127.0.0.1:'+port);
 await p.waitForFunction(()=>!!document.querySelector('#mem-read').onclick);
 await sync('second');
 const occupied=['m103','m201','m300'];
 await badge('m103','roamer').waitFor();
 assert.equal((await state()).memoryNodeCount,17);
 assert.deepEqual(await p.locator('#layer-nodes .atlas-badge[data-marker=roamer]').evaluateAll(
   list=>list.map(b=>b.closest('[data-id]').dataset.id).sort()),occupied);
 assert.match(await p.locator('#mem-result').textContent(),/流窜“居民” 3 · 藏果地（16 格待核）/);
 assert.match(await p.locator('#marker-advice').innerText(),/m103、m201、m300/);
 for(const id of occupied){
   assert.equal((await node(id)).type,'forest_empty');
   assert.deepEqual((await node(id)).markerRead,{roamer:true});
 }
 assert.equal(await p.locator('#layer-nodes .atlas-badge[data-marker=fruit]').count(),0);
 await p.click('#atlas-wide');
 if(process.env.ROAMER_MAP)await p.screenshot({path:process.env.ROAMER_MAP});
 await dot('m201').hover();
 await card.waitFor();
 assert.match(await btn('roamer').innerText(),/读取到标记/);
 assert.match(await btn('fruit').innerText(),/未读取/);
 assert.match(await card.innerText(),/可能拦路/);
 if(process.env.ROAMER_PREVIEW)await p.screenshot({path:process.env.ROAMER_PREVIEW});
 await p.evaluate(()=>localStorage.clear());
 await p.reload();
 await p.waitForFunction(()=>!!document.querySelector('#mem-read').onclick);
 await sync('base');
 await badge('m100','roamer').waitFor();
 await badge('m300','fruit').waitFor();
 await p.locator('#marker-advice').waitFor();
 await dot('m300').hover();
 await card.waitFor();
 assert.match(await btn('fruit').innerText(),/读取到标记/);
 assert.match(await btn('roamer').innerText(),/读取无标记/);
 await btn('roamer').click();
 await badge('m300','roamer').waitFor();
 assert.equal(await btn('fruit').getAttribute('aria-pressed'),'true');
 assert.match(await btn('roamer').innerText(),/手动添加/);
 assert.equal((await node('m300')).type,'unknown_sly');
 assert.equal((await node('m300')).confirmed,false);
 assert.equal(await card.locator('.atlas-type').count(),3);
 if(process.env.MARK_PREVIEW)await p.screenshot({path:process.env.MARK_PREVIEW});
 await btn('fruit').click();
 assert.equal(await badge('m300','fruit').count(),0);
 assert.equal(await badge('m300','roamer').count(),1);
 await btn('fruit').click();
 assert.equal(await badge('m300','fruit').count(),1);
 await btn('roamer').click();
 assert.equal((await node('m300')).manualMarkers,null);
 await card.locator('[data-type=random_event]').click();
 await card.getByText('撤销本格假设').waitFor();
 await btn('roamer').click();
 assert.equal(await card.locator('[data-type=random_event]').getAttribute('aria-pressed'),'true');
 await p.click('#atlas-close');
 await p.reload();await p.waitForFunction(()=>!!document.querySelector('#mem-read').onclick);
 await badge('m300','roamer').waitFor();
 await sync('move');
 assert.match(await p.locator('#mem-result').textContent(),/流窜“居民” m100 → m201/);
 assert.equal(await badge('m100','roamer').count(),0);
 assert.equal(await badge('m201','roamer').count(),1);
 assert.equal(await badge('m300','roamer').count(),1);
 assert.equal(await badge('m300','fruit').count(),0);
 await p.click('#mem-undo');
 await badge('m300','fruit').waitFor();
 assert.equal(await badge('m201','roamer').count(),0);
 await sync('agree');
 assert.equal((await node('m300')).manualMarkers,null);
 await sync('base');
 assert.equal(await badge('m300','roamer').count(),0);
 await p.click('#atlas-style');
 await badge('m100','roamer').locator('svg').waitFor();
 await dot('m102').click();
 const side=p.locator('#node-markers [data-marker=fruit]');
 await p.keyboard.press('Escape');
 await dot('m102').click();
 await side.waitFor();
 assert.match(await side.innerText(),/未读取/);
 await side.click();
 assert.equal((await node('m102')).manualMarkers.fruit,true);
 variant='other';await p.click('#mem-read');
 await p.locator('#mem-result button').waitFor();
 assert.match(await p.innerText('#mem-note'),/手动修改/);
 assert.equal((await state()).memorySession,'A');
 await p.locator('#mem-result input[type=checkbox]').first().check();
 await p.locator('#mem-result button').click();
 assert.equal((await state()).memorySession,'B');
 assert.equal((await node('m102')).manualMarkers,null);
 // An exported map is also a restorable snapshot of the manual values.
 await p.click('#mem-undo');
 await badge('m102','fruit').waitFor();
 await p.click('.map-tools summary');
 const download=p.waitForEvent('download');
 await p.click('#btn-export');
 const file=await (await download).path();
 const json=JSON.parse(require('node:fs').readFileSync(file,'utf8'));
 assert.equal(json.nodes.find(n=>n.id==='m102').manualMarkers.fruit,true);
 await p.setInputFiles('#file-input',file);
 await p.waitForFunction(()=>JSON.parse(localStorage.getItem('blackflow.route.v3')).memorySession===null);
 await badge('m102','fruit').waitFor();
 assert.equal((await node('m300')).markerRead.fruit,true);
 assert.deepEqual(errors,[]);
 console.log('MARKERS PASS');
})().catch(e=>{console.error(e);process.exitCode=1}).finally(async()=>{await browser?.close();server.kill()});
