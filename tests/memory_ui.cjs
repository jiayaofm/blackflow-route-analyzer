const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const {spawn}=require('node:child_process');
const server=spawn((process.env.RUNTIME_PY || 'python'),['-B','-u','-c',[
  'import json,memory_sync as m,server',
  'j=json.load(open("tests/memory_sample.json"))',
  'j["session"]="test"',
  'screen=dict(j,map=dict(status="ok",value=json.load(open("tests/memory_visible.json"))),session="screen",goods=dict(status="ok",value=dict(items=[],walking=True)))',
  'm.read_run=lambda:screen if getattr(m,"use_screen",False) else j',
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
 p.setDefaultTimeout(5500);
 const errors=[];p.on('pageerror',e=>{console.log(e);errors.push(e)});
 let plan;
 p.on('request',r=>{if(r.url().endsWith('/api/plan'))plan=r.postDataJSON().state});
 // Online recognition is opt-in. Mock all requests and use only a synthetic 1px PNG.
 let checks=0, uploads=0, config='missing';
 await p.route('**/api/vision/status',route=>{
   checks++;
   if(config==='error') return route.fulfill({status:503,json:{}});
   return route.fulfill({json:{providers:{deepseek:{configured:config==='ready',model:'test'}}}});
 });
 await p.route('**/api/qwen/analyze',route=>{
   uploads++;
   return route.fulfill({status:422,json:{error:'mock response'}});
 });
 const drop=sel=>p.locator(sel).evaluate(el=>{
   const dt=new DataTransfer();
   dt.items.add(new File([Uint8Array.from(atob('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII='),c=>c.charCodeAt(0))],'test.png',{type:'image/png'}));
   el.dispatchEvent(new DragEvent('drop',{bubbles:true,cancelable:true,dataTransfer:dt}));
 });
 const advanced=p.locator('#advanced-settings > summary');
 const checkSettings=async()=>{
   await p.waitForFunction(()=>document.querySelector('#mem-read').onclick);
   assert.ok(await p.locator('#mem-read').isVisible());
   assert.ok(await p.locator('#btn-shot').isHidden() && await p.locator('#capture-panel').isHidden());
   assert.equal(checks,0);
   await drop('#map');
   await advanced.click();
   await p.waitForFunction(()=>document.querySelector('#vision-status').textContent.includes('未配置'));
   assert.equal(checks,1);
   assert.ok(await p.locator('#btn-shot').isDisabled());
   assert.ok(await p.locator('#capture-panel').isVisible());
   await drop('#btn-shot');
   assert.equal(uploads,0);
   assert.equal(await p.locator('#toast.show').count(),0);
   if(process.env.ADV_PREVIEW) await p.locator('#advanced-settings').screenshot({path:process.env.ADV_PREVIEW});
   await advanced.click();
   config='error';
   await advanced.click();
   await p.waitForFunction(()=>document.querySelector('#vision-status').textContent.includes('无法检查'));
   assert.ok(await p.locator('#btn-shot').isDisabled());
   await advanced.click();
   config='ready';
   await advanced.click();
   await p.locator('#vision-status.ready').waitFor();
   assert.ok(await p.locator('#btn-shot').isEnabled());
   await drop('#map');
   assert.equal(uploads,0);
   await drop('#btn-shot');
   await p.waitForFunction(()=>document.querySelector('#qwen-status').textContent.includes('mock response'));
   assert.equal(uploads,1);
   await p.click('#qwen-cancel');
   const [chooser]=await Promise.all([p.waitForEvent('filechooser'),p.click('#btn-shot')]);
   await chooser.setFiles([]);
   await advanced.click();
   await drop('#map');
   assert.ok(await p.locator('#btn-shot').isHidden());
   console.log('ADVANCED UI PASS');
 };

 await p.goto('http://127.0.0.1:'+port);
 await checkSettings();
 await p.waitForFunction(()=>document.querySelector('#mem-read').onclick);
 await p.click('#mem-preview');
 await p.waitForTimeout(350);
 console.log(await p.locator('#mem-panel').innerText());
 await p.locator('#mem-result summary').first().click();
 await p.click('#mem-result button');
 await p.waitForTimeout(550);
 if(process.env.MEMORY_PREVIEW) await p.screenshot({path:process.env.MEMORY_PREVIEW});
 console.log(plan.current,plan.ap,plan.nodes.length,plan.edges.length);
 assert.equal(plan.current,'m1');assert.equal(plan.ap,6);assert.equal(plan.nodes.length,12);assert.equal(plan.edges.length,13);
 assert.equal(plan.currentConfirmed,false);assert.deepEqual(plan.movementItems,[]);
 await p.click('#item-open');
 await p.locator('#item-book[open]').waitFor();
 assert.equal(await p.locator('.item-card').count(),322);
 for(const [kind,n] of Object.entries({relic:278,goods:19,passive:9,move:16})){
   await p.click('#item-tabs [data-kind='+kind+']');
   assert.equal(await p.locator('.item-card').count(),n);
 }
 await p.waitForFunction(()=>{
   const badges=[...document.querySelectorAll('.item-card .item-initial')].slice(0,6);
   return badges.length>0 && badges.every(i=>i.textContent.trim() && i.getAttribute('aria-hidden')==='true');
 });
 if(process.env.BOOK_PREVIEW) await p.locator('#item-book').screenshot({path:process.env.BOOK_PREVIEW});
 await p.click('#item-tabs [data-kind=all]');
 await p.fill('#item-search','果腹');
 assert.equal(await p.locator('.item-card').count(),1);
 assert.match(await p.innerText('.item-card'),/最后一次移动/);
 await p.fill('#item-search','rogue_6_scrap_G_09');
 assert.match(await p.innerText('.item-card'),/板藤/);
 await p.fill('#item-search','');
 await p.click('#item-tabs [data-kind=owned]');
 assert.equal(await p.locator('.item-card').count(),1);
 assert.match(await p.innerText('.item-card'),/种子/);
 assert.match(await p.innerText('.item-card'),/估价 2 \/ 估价 2/);
 await p.click('#item-close');
 assert.match(await p.innerText('#mem-saved'), /零件箱 2 \/ 10/);
 console.log('ITEM BOOK PASS');

 await p.locator('#mem-result .btn-small').click();
 await p.waitForTimeout(450);
 assert.ok(plan.currentConfirmed); assert.ok(plan.edges.every(e=>e.observed));
 await p.click('#mem-undo');
 await p.waitForTimeout(420);
 assert.notEqual(plan.current,'m1');
 await p.click('#mem-preview');
 await p.locator('#mem-result button').waitFor();
 await p.fill('#ap','9');await p.locator('#ap').blur();
 await p.click('#mem-result button');
 assert.match(await p.innerText('#mem-note'),/重新读取/);
 await p.click('#mem-preview');
 await p.locator('#mem-result button').waitFor();
 await p.click('#mem-result button'); await p.waitForTimeout(400);
 await p.locator('#mem-result .btn-small').click(); await p.waitForTimeout(400);
 await p.click('#mem-preview');
 await p.locator('#mem-result button').waitFor();
 assert.match(await p.innerText('#mem-result'), /保留通路校正/);
 await p.click('#mem-result button');
 await p.waitForTimeout(450);
 assert.ok(plan.currentConfirmed && plan.edges.every(e=>e.observed));
 await p.route('**/api/memory/snapshot', async route=>{
   const resp=await route.fetch();
   const j=await resp.json();
   j.goods=[{kind:'move',name:'M1',id:'x',key:'1'},{kind:'move',name:'M2',id:'y',key:'2'}];
   j.relics=[{kind:'relic',name:'悲伤的红',plannerId:'sad_red',key:'r1',id:'z',count:1,layer:2}];
   j.map.current='m101'; j.map.ap=5;
   await route.fulfill({response:resp,json:j});
 });
 await p.click('#mem-preview');
 await p.getByText('M1',{exact:true}).waitFor();
 for(const name of ['M1','M2']){
   const c=p.locator('#mem-result .mem-move').filter({hasText:name});
   await c.locator('summary').click();
   await c.locator('input').nth(0).fill('2');
   await c.locator('input').nth(1).fill('0');
   await c.locator('select').selectOption('any');
 }
 await p.click('#mem-result button'); await p.waitForTimeout(450);
 assert.equal(plan.movementItems.length,2);
 assert.equal(plan.movementItems[0].apCost,0);assert.deepEqual(plan.relicIds,['sad_red']);
 assert.ok(!plan.currentConfirmed && plan.current==='m101' && plan.ap===5);
 await p.unroute('**/api/memory/snapshot');
 await p.click('#mem-undo'); await p.waitForTimeout(450);
 assert.equal(plan.current,'m1');
 // Replay the three confirmed counts, then a second copy and a zero balance.
 let second = false;
 await p.route('**/api/memory/snapshot',async route=>{
   const resp=await route.fetch();
   const j=await resp.json();
   j.goods = [
     {id:'rogue_6_scrap_M_10',kind:'move',name:'坎诺特的触须',key:'s_4',remainingUses:2,rule:{label:'已确认的行商',apCost:1,enabled:true}},
     {id:'rogue_6_scrap_M_06',kind:'move',name:'试作外骨骼',key:'s_6',remainingUses:1,rule:{label:'同行或同列 3 格内',apCost:1,enabled:true}},
     {id:'rogue_6_scrap_M_02',kind:'move',name:'报废假肢',key:'s_8',remainingUses:1,rule:{label:'相邻 8 格',apCost:1,enabled:true}}
   ];
   if(second){ j.goods.push({...j.goods[1], key:'s_9', remainingUses:2});j.goods[0].remainingUses=0; }
   await route.fulfill({response:resp,json:j});
 });
 await p.click('#mem-preview');
 await p.locator('.mem-move').first().waitFor();
 assert.deepEqual(await p.locator('.mem-move summary b').allTextContents(), ['剩 2 次','剩 1 次','剩 1 次']);
 await p.locator('.mem-move summary').nth(1).click();
 assert.equal(await p.locator('.mem-move').nth(1).locator('input').first().inputValue(),'1');
 assert.equal(await p.locator('.mem-move input[type=text]:visible').count(),0);
 if(process.env.MOVES_PREVIEW) await p.locator('.mem-moves').screenshot({path:process.env.MOVES_PREVIEW});
 await p.click('#mem-result button'); await p.waitForTimeout(450);
 assert.deepEqual(plan.movementItems.map(m=>m.uses),[2,1,1]);
 assert.ok(plan.movementItems.every(m=>m.autoRule && m.source==='memory'));
 assert.ok(plan.nodes.every(n=>n.gridXY));
 await p.locator('.mem-compare').nth(2).waitFor({state:'attached'});
 assert.equal(await p.locator('.mem-compare').count(),3);
 const target=p.locator('.mem-target').first();
 const nid=await target.innerText();
 await target.click();
 assert.equal(await p.innerText('#sel-node-id'),nid);
 const completedPlan=()=>p.waitForResponse(r=>r.url().endsWith('/api/plan') && r.ok()).then(r=>r.finished());
 second=true;
 await p.click('#mem-preview');
 await p.locator('.mem-move').first().waitFor();
 await Promise.all([completedPlan(),p.click('#mem-result button')]);
 assert.deepEqual(plan.movementItems.map(m=>m.uses),[3,1]);
 assert.deepEqual(plan.movementItems[0].charges,[1,2]);
 await Promise.all([completedPlan(),p.reload()]);
 assert.deepEqual(plan.movementItems.map(m=>m.uses),[3,1]);
 assert.deepEqual(errors,[]);
 console.log('UI PASS');
 // Replay the 13-node first floor checked against the player's screenshot.
 await p.unroute('**/api/memory/snapshot');
 await p.route('**/api/memory/snapshot', async route=>{
   const resp=await route.fetch({headers:{...route.request().headers(),'X-Screen':'yes'}});
   const j=await resp.json();
   await route.fulfill({response:resp,json:j});
 });
 await p.reload();
 await p.waitForFunction(()=>document.querySelector('#mem-read').onclick);
 await p.click('#mem-preview');
 await p.locator('#mem-result button').waitFor();
 assert.match(await p.innerText('#mem-result'), /险路尽头 m402/);
 assert.match(await p.innerText('#mem-result'), /凶戾 1 · 诡秘 5 · 空地 4/);
 await p.click('#mem-result button');
 await p.waitForTimeout(450);
 assert.equal(plan.current,'m201');
 assert.equal(await p.locator('#mem-result .mem-hidden:visible').count(),0);
 assert.equal(plan.edges.length,12);
 assert.ok(!plan.currentConfirmed && plan.nodes.every(n=>!n.confirmed));
 const at=id=>plan.nodes.find(n=>n.id===id);
 assert.ok(at('m402').y < at('m201').y);
 await p.locator('#mem-result .btn-small').click();
 await p.waitForTimeout(550);
 assert.equal(plan.nodes.filter(n=>n.confirmed).length,7);
 assert.equal(plan.nodes.filter(n=>!n.revealed && n.knowledgeReason==='game-fog').length,6);
 await p.locator('#walk-exit button').waitFor();
 assert.match(await p.innerText('#walk-exit'), /最短 5 格/);
 await p.click('#layer-nodes [data-id=m0] .node-dot');
 await p.locator('#fog-grid button').first().waitFor();
 assert.match(await p.innerText('#fog-origin'),/模板 1.3.*m201/);
 assert.match(await p.innerText('#fog-choices'),/距起点 5 步/);
 assert.match(await p.innerText('#fog-choices'),/暂无新类型/);
 assert.equal(await p.locator('#fog-choices [data-type=dangerous_end]').count(),0);
 await p.getByRole('button',{name:'查看重复类型'}).click();
 await p.locator('#fog-choices [data-type=dangerous_end]').waitFor();
 assert.match(await p.innerText('#fog-choices'),/联合筛选 1 种/);
 assert.equal(await p.locator('#fog-choices button:not(.unlikely)').innerText(),'险路尽头');
 await p.click('#layer-nodes [data-id=m302] .node-dot');
 await p.locator('#fog-choices [data-type=shop_yellow]').waitFor({state:'attached'});
 if(await p.locator('#fog-choices [data-type=shop_yellow]').isHidden())
   await p.click('#fog-choices details summary');
 await p.click('#fog-choices [data-type=shop_yellow]');
 await p.getByText(/已假设 1 格/).waitFor();
 await p.click('#layer-nodes [data-id=m401] .node-dot');
 await p.locator('#fog-choices [data-type=shop_yellow]').waitFor({state:'attached'});
 if(await p.locator('#fog-choices [data-type=shop_yellow]').isHidden())
   await p.click('#fog-choices details summary');
 await p.click('#fog-choices [data-type=shop_yellow]');
 await p.locator('#fog-status.conflict').waitFor();
 assert.match(await p.innerText('#fog-status'),/冲突/);
 await p.click('#fog-clear');
 await p.locator('#fog-status:not(.conflict)').waitFor();
 assert.equal(at('m401').type,'unknown_sly');
 assert.ok(!at('m0').confirmed);
 await p.click('#layer-nodes [data-id=m0] .node-dot');
 if(process.env.FOG_PREVIEW){
   await p.locator('#toast.show').waitFor({state:'hidden'});
   const chart=await p.locator('#map').boundingBox();
   await p.screenshot({path:process.env.FOG_PREVIEW,clip:{...chart,width:1440-chart.x}});
 }
 console.log('FOG UI PASS');
 await p.click('#fog-title');
 await p.click('#walk-exit button');
 assert.equal(await p.locator('.edge-exit-preview').count(),5);
 if(process.env.MAP_PREVIEW) {
   await p.locator('#toast.show').waitFor({state:'hidden'});
   const chart=await p.locator('#map').boundingBox();
   await p.screenshot({path:process.env.MAP_PREVIEW,clip:{...chart,width:1440-chart.x}});
 }
 await p.click('#walk-exit button');
 assert.equal(await p.locator('.edge-exit-preview').count(),0);
 await p.locator('#layer-nodes [data-id=m202] .node-dot').click();
 await p.selectOption('#sel-node-type','combat_elite');
 await p.selectOption('#n-completion','completed');
 await p.unroute('**/api/memory/snapshot');
 await p.route('**/api/memory/snapshot', async route=>{
   const resp=await route.fetch({headers:{...route.request().headers(),'X-Screen':'yes'}});
   const j=await resp.json();
   const n=id=>j.map.nodes.find(r=>r.id===id);
   Object.assign(n('m300'),{type:'shop_green',revealed:true,unknownKind:null,knowledgeReason:'recognition-uncertain'});
   Object.assign(n('m200'),{type:'unknown_fierce',revealed:false,unknownKind:'combat',knowledgeReason:'game-fog'});
   j.map.ap=5;
   await route.fulfill({response:resp,json:j});
 });
 await p.click('#mem-preview');await p.locator('#mem-result button').waitFor();
 await p.click('#mem-result button');await p.waitForTimeout(450);
 assert.equal(at('m202').type,'combat_elite');assert.ok(at('m202').completed);
 assert.equal(at('m300').type,'shop_green');assert.ok(!at('m300').confirmed);
 assert.equal(at('m200').type,'unknown_fierce');assert.ok(!at('m200').confirmed);
 assert.ok(plan.edges.every(e=>e.observed) && at('m402').confirmed);
 await p.click('#mem-undo');await p.waitForTimeout(450);
 assert.equal(at('m300').type,'unknown_sly');assert.equal(plan.ap,6);
 assert.deepEqual(errors,[]);
 assert.equal(uploads,1);assert.equal(checks,3);
 console.log('MAP UI PASS');
 // Confirming existence must not reveal a fog cell. Simulate a corrected label,
 // an explicit downgrade to unknown, a blank dot and an unreadable label.
 await p.unroute('**/api/qwen/analyze');
 await p.route('**/api/qwen/analyze',route=>route.fulfill({json:{
   isMap:true,provider:'deepseek',nodes:[
     {type:'unknown_fierce',label:'未知的凶戾'},
     {type:'unknown_sly',label:'未知的诡秘'},
     {type:'unknown',label:'',unlabeledDot:true},
     {type:'unknown',label:'看不清'},
     {type:'unknown_sly',label:'未知的诡秘',unknownKind:'event'},
     {type:'unknown_fierce',label:'未知的凶戾',unknownKind:'combat'}
   ].map((o,i)=>({...o,id:'mock'+i,x:.08+i*.15,y:.14,confidence:.96}))
 }}));
 await advanced.click();
 await p.locator('#vision-status.ready').waitFor();
 await drop('#btn-shot');
 await p.locator('.qwen-type').first().waitFor();
 await p.locator('#qwen-use-template').uncheck();
 await p.locator('.qwen-type').nth(4).selectOption('unknown_fierce');
 await p.locator('.qwen-type').nth(5).selectOption('unknown');
 await p.locator('#qwen-confirm-exists').check();
 const next=p.waitForRequest(r=>r.url().endsWith('/api/fog') && r.postDataJSON().nodes.length===6,{timeout:6000});
 await p.click('#qwen-apply');
 await p.click('#qwen-new-map',{timeout:3500});
 const req=(await next).postDataJSON();
 assert.equal(req.zoneId,null);
 assert.ok(req.nodes.every(n=>n.existsConfirmed && !n.revealed && !n.confirmed));
 assert.deepEqual(req.nodes.map(n=>n.unknownKind),['combat','event',null,null,'combat',null]);
 assert.deepEqual(req.nodes.filter(n=>n.knowledgeReason==='game-fog').map(n=>n.id),['q1','q2','q5']);
 await p.waitForFunction(()=>document.querySelectorAll('#fog-grid button').length===3);
 assert.deepEqual(errors,[]);
 console.log('REVIEWED FOG UI PASS');

})().catch(e=>{console.error(e);process.exitCode=1}).finally(async()=>{await browser?.close();server.kill()});
