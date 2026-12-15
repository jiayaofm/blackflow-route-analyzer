const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const {spawn}=require('node:child_process');
const server=spawn((process.env.RUNTIME_PY || 'python'),['-B','-u','-c',[
  'import json,memory_sync as m,server',
  'j=json.load(open("tests/memory_sample.json"))',
  'j["session"]="test"',
  'screen=dict(j,map=dict(status="ok",value=json.load(open("tests/memory_visible.json"))),session="screen",goods=dict(status="ok",value=dict(items=[],walking=True)))',
  'm.read_run=lambda:screen',
  'original=server.Handler.do_POST',
  'server.Handler.do_POST=lambda h:(setattr(m,"use_screen",h.headers.get("X-Screen")=="yes"),original(h))[1]',
  's=server.build_server("127.0.0.1",0)',
  'print(s.server_port)',
  's.serve_forever()'
].join(';')],{cwd:require('node:path').resolve(__dirname,'..'),windowsHide:true,stdio:['ignore','pipe','inherit']});
let browser;
(async()=>{
 const port=await new Promise((ok,fail)=>{
   server.once('error',fail);
   server.once('exit',code=>fail(new Error('Test server stopped, exit '+code)));
   server.stdout.once('data',v=>ok(Number(String(v).trim())));
 });
 browser=await chromium.launch({executablePath:process.env.CHROME_PATH || 'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe',headless:true});
 const p=await browser.newPage({viewport:{width:1440,height:900}});
 p.setDefaultTimeout(8000);
 const errors=[];p.on('pageerror',e=>{console.log(e);errors.push(e)});
 let plan;
 p.on('request',r=>{if(r.url().endsWith('/api/plan'))plan=r.postDataJSON().state});

 let variant='normal';
 await p.route('**/api/memory/snapshot',async route=>{
   const response=await route.fetch();
   const json=await response.json();
   assert.equal(json.map.memoryStart,'m201');
   if (variant==='partial') {json.status='partial';json.errors={goods:'missing'};delete json.goods}
   if (variant==='legacy') delete json.map.currentVerified;
   if (variant==='other') json.session='new-run';
   if (variant==='moved') {json.map.current='m200';json.map.ap=4}
   if (variant==='odd') {
     json.map.edges[0].twoWay=false;
     json.map.edges[0].unitCandidate=false;
     json.map.memoryStart=null;
   }
   await route.fulfill({response,json});
 });
 const ready=async()=>p.waitForFunction(()=>!!document.querySelector('#mem-read').onclick);
 const sync=async v=>{
   variant=v;
   await p.click('#mem-read');
   await p.waitForFunction(()=>document.querySelector('#mem-note').textContent.includes('已同步'));
   await p.waitForTimeout(500);
 };
 await p.goto('http://127.0.0.1:'+port);
 await ready();
 await sync('normal');
 await p.locator('#walk-exit button').waitFor();
 assert.equal(plan.current,'m201');
 assert.ok(plan.currentConfirmed);
 assert.equal(plan.edges.length,12);
 assert.ok(plan.edges.every(e=>e.observed && e.cells===1));
 assert.equal(plan.nodes.filter(n=>n.confirmed).length,7);
 assert.equal(plan.nodes.filter(n=>!n.confirmed && n.knowledgeReason==='game-fog').length,6);
 assert.equal(await p.locator('#prereq details[open]').count(),0);
 assert.equal(await p.locator('#mem-result button').count(),0);
 assert.match(await p.innerText('#walk-exit'), /最短 5 格/);
 await p.click('#layer-nodes [data-id=m0] .node-dot');
 await p.locator('#fog-grid button').first().waitFor();
 assert.match(await p.innerText('#fog-origin'),/模板 1.3.*m201/);
 assert.match(await p.innerText('#fog-choices'),/距起点 5 步/);
 assert.match(await p.innerText('#fog-choices'),/暂无新类型/);
 assert.match(await p.innerText('#fog-grid'),/m0 仅重复/);
 assert.equal(await p.locator('#fog-choices [data-type]').count(),0);
 await p.click('#layer-nodes [data-id=m1] .node-dot');
 await p.locator('#fog-choices [data-type=combat_elite]').waitFor();
 assert.equal(await p.locator('#fog-choices [data-type=combat_normal]').count(),0);
 assert.match(await p.innerText('#fog-grid'),/m1 1 种/);
 await p.click('.fog-options summary');
 await p.uncheck('#fog-hide-seen');
 await p.click('#fog-choices [data-type=combat_normal]');
 await p.getByText(/已假设 1 格/).waitFor();
 await p.check('#fog-hide-seen');
 await p.locator('#fog-choices [data-type=combat_elite]').waitFor();
 assert.equal(await p.locator('#fog-choices [data-type=combat_normal]').count(),0);
 assert.ok(await p.locator('#fog-clear').isHidden());
 await p.click('.fog-options summary');
 assert.equal(plan.nodes.find(n=>n.id==='m1').confirmed,false);
 if(process.env.QUICK_PREVIEW) await p.screenshot({path:process.env.QUICK_PREVIEW});
 await sync('moved');
 assert.ok(plan.currentConfirmed && plan.current==='m200' && plan.ap===4);
 assert.match(await p.innerText('#fog-origin'),/m201/);
 await p.click('#mem-undo');
 await p.waitForTimeout(450);
 assert.equal(plan.current,'m201');
 for (const v of ['partial','legacy']) {
   variant=v;
   await p.click('#mem-read');
   await p.locator('#mem-result button').waitFor();
   assert.equal(plan.current,'m201');
   assert.ok(await p.locator('#mem-undo').isHidden());
 }
 await p.click('#layer-nodes [data-id=m0] .node-dot');
 await p.click('.fog-options summary');
 await p.selectOption('#fog-start','m101');
 await sync('moved');
 assert.equal(await p.inputValue('#fog-start'),'m101');
 await p.reload();await ready();
 assert.equal(await p.inputValue('#fog-start'),'m101');
 await sync('odd');
 assert.equal(await p.inputValue('#fog-start'),'');
 assert.equal(plan.edges.filter(e=>!e.observed).length,1);
 await p.click('#layer-nodes [data-id=m200] .node-dot');
 await p.check('#n-locked');
 await sync('odd');
 assert.ok(plan.nodes.find(n=>n.id==='m200').locked);
 variant='other';
 await p.click('#mem-read');
 await p.locator('#mem-result button').waitFor();
 assert.match(await p.innerText('#mem-note'),/手动修改/);
 assert.equal(await p.locator('#mem-result input[type=checkbox]').first().isChecked(),false);
 // Second-floor regression. The editor displays labels before existence review.
 const labels=[
   'safe_corner','feather_view','forest_empty','combat_elite','unknown_sly',
   'wish_granted','combat_normal','emergency_help','forest_empty','dangerous_end',
   'forest_empty','random_event','combat_normal','unknown_sly','forest_empty',
   'unknown_sly','unknown_sly','forest_empty',null,'forest_empty'
 ];
 const nodes=labels.map((type,i)=>{
   const x=i%5,y=3-Math.floor(i/5), fog=type==='unknown_sly';
   return type && {id:'m'+(100*x+y),type,x:.09+.205*x,y:.88-.25*y,source:'memory',
     gridXY:[x,y],revealed:!fog,confirmed:false,existsConfirmed:fog,inferred:true,
     knowledgeReason:fog?'game-fog':'recognition-uncertain',unlabeledDot:type==='forest_empty'};
 }).filter(Boolean);
 const edges=[];
 for(const n of nodes) {
   const [x,y]=n.gridXY;
   for(const [a,b] of [[x+1,y],[x,y-1]]) {
     const to='m'+(100*a+b);
     if(nodes.some(v=>v.id===to) && !(y===0 && b===0) &&
        !(x===2 && y===3 && a===2) && !(x===3 && y===3 && a===3) &&
        !(x===4 && y===2 && a===4) && !(x===0 && y===2 && a===1) &&
        !(x===2 && y===1 && a===3))
       edges.push({from:n.id,to,cells:1,observed:false,source:'memory',cellsKnown:false});
   }
 }
 await p.evaluate(map=>localStorage.setItem('blackflow.route.v3',JSON.stringify(map)),{
   layer:2,difficulty:16,ap:5,current:'m200',currentConfirmed:false,nodes,edges,memoryZoneId:'zone_2'
 });
 // Force a legacy API response so the browser must enforce the same filter.
 await p.route('**/api/fog',async route=>{
   const body=route.request().postDataJSON();
   const response=await route.fetch({postData:{...body,hideSeen:false}});
   await route.fulfill({response});
 });
 await p.reload();await ready();
 await p.click('#layer-nodes [data-id=m403] .node-dot');
 await p.locator('#fog-grid button').first().waitFor();
 const choices=p.locator('#fog-choices');
 const options=()=>choices.locator('[data-type]:not(.unlikely)').evaluateAll(bs=>bs.map(b=>b.dataset.type).sort());
 const selectClosed=async(id,type,count)=>{
   await p.click('#layer-nodes [data-id='+id+'] .node-dot');
   await p.click('#fog-choices [data-type='+type+']');
   await p.getByText('已假设 '+count+' 格',{exact:false}).waitFor();
 };
 await p.click('.fog-options summary');
 await p.uncheck('#fog-hide-seen');
 await selectClosed('m0','dangerous_end',1);
 await selectClosed('m100','shop_yellow',2);
 await selectClosed('m301','shop_green',3);
 await p.click('#layer-nodes [data-id=m403] .node-dot');
 assert.equal((await options()).length,9);
 await p.check('#fog-hide-seen');
 await p.getByText('已假设 2 格',{exact:false}).waitFor();
 assert.deepEqual(await options(),['dangerous_path','expedition','lose_and_gain']);
 assert.equal(await choices.locator('[data-type=safe_corner],[data-type=emergency_help],[data-type=dangerous_end]').count(),0);
 assert.match(await p.innerText('#fog-grid'),/m403 3 种/);
 assert.equal(await p.locator('#layer-nodes .node-name').getByText('安全的角落').count(),1);
 assert.ok(!plan.currentConfirmed && plan.nodes.every(n=>!n.confirmed));
 await p.click('.fog-options summary');
 if(process.env.FLOOR_PREVIEW) await p.screenshot({path:process.env.FLOOR_PREVIEW});
 console.log('PASS m403 9 -> 3 while location and labels remain unconfirmed');
 assert.deepEqual(errors,[]);
 console.log('PASS auto sync, origin, fog, manual override, undo, partial and legacy preview, one-way edge');
})().catch(e=>{console.error(e);process.exitCode=1}).finally(async()=>{await browser?.close();server.kill()});
