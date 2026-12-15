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
 const p=await browser.newPage({viewport:{width:1620,height:950}});
 p.setDefaultTimeout(8000);
 const errors=[];p.on('pageerror',e=>{console.log(e);errors.push(e)});
 let plan;
 p.on('request',r=>{if(r.url().endsWith('/api/plan'))plan=r.postDataJSON().state});


 await p.goto('http://127.0.0.1:'+port);
 await p.waitForFunction(()=>!!document.querySelector('#mem-read').onclick);
 await p.click('#mem-read');
 await p.locator('#walk-exit button').waitFor();
 const shot=async file=>{if(process.env.ATLAS_PREVIEW)await p.screenshot({path:'../'+file+'.png'})};
 const node=id=>p.locator('#layer-nodes [data-id='+id+'] .node-dot');
 const card=p.locator('#atlas-card');
 await shot('normal14');
 await node('m300').hover();
 await card.waitFor();
 assert.match(await card.innerText(),/438/);
 assert.equal(await card.locator('[data-type=random_event] b').innerText(),'39.0%');
 assert.equal(await card.locator('[data-type=wish_granted] b').innerText(),'35.6%');
 await shot('hover14');
 await p.keyboard.press('Escape');
 await card.waitFor({state:'hidden'});
 await node('m102').click();
 await card.waitFor();
 assert.match(await card.innerText(),/m102/);
 await p.click('#atlas-close');
 await p.click('#atlas-wide');
 await p.click('#atlas-hover');
 await node('m300').click();
 await card.waitFor();
 await shot('wide14');
 await card.locator('[data-type=random_event]').click();
 await p.locator('#atlas-body').getByText('撤销本格假设').waitFor();
 assert.equal(await card.locator('[data-type=random_event]').getAttribute('aria-pressed'),'true');
 assert.ok(!plan.nodes.find(n=>n.id==='m300').confirmed);
 await card.getByText('撤销本格假设').click();
 await card.locator('[data-type=wish_granted]').waitFor();
 await p.click('#atlas-close');
 await node('m0').click();
 await card.getByText('查看重复类型').waitFor();
 await p.click('#atlas-close');
 await p.click('#atlas-style');
 assert.equal(await p.locator('.atlas-point .atlas-symbol:visible').count(),0);
 await p.click('#atlas-style');
 await p.setViewportSize({width:780,height:660});
 await node('m102').click();
 await card.waitFor();
 const bounds=await card.boundingBox();
 assert.ok(bounds.x>=0 && bounds.x+bounds.width<=781 && bounds.y+bounds.height<=661);
 await p.click('#atlas-remove');
 assert.equal(await node('m102').count(),1);
 await p.click('#atlas-remove');
 assert.equal(await node('m102').count(),0);
 await p.keyboard.press('Escape');
 assert.equal(await p.getAttribute('#atlas-wide','aria-pressed'),'false');
 // In a fresh 1.3 replay the opposite merchant remains a hint, even when
 // normal de-duplication hides the revealed type.
 const branch=await browser.newPage({viewport:{width:1620,height:950}});
 branch.on('pageerror',e=>errors.push(e));
 branch.setDefaultTimeout(8000);
 await branch.route('**/api/memory/snapshot',async route=>{
   const response=await route.fetch(),json=await response.json();
   Object.assign(json.map.nodes.find(n=>n.id==='m102'),{type:'shop_green',
     typeVerified:true,revealed:true,unknownKind:null,knowledgeReason:'recognition-uncertain'});
   await route.fulfill({response,json});
 });
 await branch.goto('http://127.0.0.1:'+port);
 await branch.waitForFunction(()=>!!document.querySelector('#mem-read').onclick);
 await branch.click('#mem-read');
 await branch.locator('#layer-nodes [data-id=m401] .node-dot').click();
 const right=branch.locator('#atlas-card');
 await right.getByText(/右侧仍可能有一家/).waitFor();
 assert.equal(await right.locator('[data-type=shop_green]').count(),0);
 await right.getByText('查看重复类型').click();
 await right.locator('[data-type=shop_green]').waitFor();
 await right.locator('[data-type=shop_green]').click();
 await right.getByText('撤销本格假设').waitFor();
 assert.equal(await branch.evaluate(()=>JSON.parse(localStorage.getItem('blackflow.route.v3'))
   .nodes.find(n=>n.id==='m401').revealed),false);
 await branch.close();
 assert.deepEqual(errors,[]);
 console.log('ATLAS PASS');
})().catch(e=>{console.error(e);process.exitCode=1}).finally(async()=>{await browser?.close();server.kill()});
