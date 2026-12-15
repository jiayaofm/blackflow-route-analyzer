// A floor with no physical connection from the start to the boss.
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const {spawn}=require('node:child_process');
const {resolve}=require('node:path');
const {createInterface}=require('node:readline');

function floor(mode) {
  const current=mode==='reenter'?'m100':'m0';
  const node=(id,type,x,y)=>({id,type,x,y,confirmed:true,existsConfirmed:true,revealed:true,
    completionStatus:current===id?'current':'not-started'});
  const edge=(from,to)=>({from,to,cells:1,observed:true,cellsKnown:true,
    structureStatus:'confirmed',cellsStatus:'confirmed'});
  return {schemaVersion:2,layer:3,difficulty:16,current,currentConfirmed:true,ap:2,
    riskMode:'conservative',huntPolicy:{mode:'avoid'},comboReserve:false,goal:{requireExit:true},
    nodes:[node('m0','forest_empty',.12,.64),node('m100','winding_path',.30,.64),
      node('m501',mode==='single'?'forest_empty':'winding_path',.70,.36),node('m601','boss_exit',.88,.36)],
    edges:mode==='item'?[edge('m501','m601')]:[edge('m0','m100'),edge('m501','m601')],
    flight:mode==='item'?{name:'测试移动',uses:1,apCost:1,reachKind:'list',targets:['m100']}:undefined};
}

const server=spawn(process.env.RUNTIME_PY||'python',['-B','-u','-c',
  'import server;s=server.build_server("127.0.0.1",0);print(s.server_port);s.serve_forever()'],
  {cwd:resolve(__dirname,'..'),windowsHide:true,stdio:['ignore','pipe','inherit']});
let browser;
(async()=>{
  const port=await new Promise((ok,fail)=>{
    server.once('error',fail);
    server.once('exit',code=>fail(Error('Server stopped '+code)));
    createInterface({input:server.stdout}).once('line',line=>ok(Number(line)));
  });
  browser=await chromium.launch({headless:true,executablePath:process.env.CHROME_PATH||
    'C:/Program Files/Google/Chrome/Application/chrome.exe'});
  const page=await browser.newPage({viewport:{width:1660,height:950}});
  page.setDefaultTimeout(8000);
  const errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  const load=async mode=>{
    const planned=page.waitForResponse(r=>r.url().endsWith('/api/plan'));
    await page.goto('http://127.0.0.1:'+port+'/?case='+mode);
    const result=await (await planned).json();
    await page.locator('#walk-exit button, #primary .steps, #warnings li').first().waitFor({state:'attached'});
    return result;
  };
  await page.addInitScript(maps=>localStorage.setItem('blackflow.route.v3',
    JSON.stringify(maps[new URL(location.href).searchParams.get('case')])),
    Object.fromEntries(['walk','reenter','item','single'].map(mode=>[mode,floor(mode)])));
  const checkOverlay=async (reenter=false)=>{
    const transfer=page.locator('.trip-transfer[data-from=m100][data-to=m501] .trip-line');
    await transfer.waitFor();
    assert.notEqual(await transfer.evaluate(n=>getComputedStyle(n).strokeDasharray),'none');
    assert.equal(await page.locator('.trip-order').count(),2);
    assert.equal(await page.locator('.trip-overlay [data-from=m0][data-to=m100]').count(),reenter?0:1);
    assert.equal(await page.locator('.trip-overlay [data-from=m501][data-to=m601]').count(),1);
    assert.equal(await page.locator('.trip-overlay [data-from=m0][data-to=m501]').count(),0);
    for(const id of ['m100','m501']){
      const el=page.locator('#layer-nodes .node-on-route[data-id='+id+']');
      assert.match(await el.getAttribute('aria-label'),/传送/);
      assert.match(await el.locator('title').textContent(),/传送/);
    }
  };
  const plan=await load('walk');
  assert.deepEqual(plan.primary.nodes,['m0','m501','m601']);
  await checkOverlay();
  assert.match(await page.innerText('#primary .steps'),/入口\s*m100\s*→ 传送至\s*m501/);
  assert.match(await page.innerText('#routes'),/m100.*传送至 m501/);
  assert.match(await page.innerText('#walk-exit'),/最短 2 AP[\s\S]*m100 → 传送至 m501/);
  if(process.env.TUNNEL_PREVIEW)await page.screenshot({path:process.env.TUNNEL_PREVIEW});
  for(const id of ['m100','m501']){
    await page.click('#primary [data-target='+id+']');
    assert.equal(await page.locator('#layer-nodes .node-selected').getAttribute('data-id'),id);
  }
  await page.locator('#layer-nodes [data-id=m100] .node-dot').hover();
  await page.locator('#atlas-card').getByText(/传送至 m501/).waitFor();
  await page.keyboard.press('Escape');
  await page.click('#walk-exit button');
  await checkOverlay();
  await page.click('#walk-exit button');
  await checkOverlay();
  await load('reenter');
  await checkOverlay(true);
  assert.match(await page.innerText('#primary .steps'),/原地再访/);
  await page.click('#walk-exit button');
  await checkOverlay(true);
  await load('item');
  await checkOverlay();
  assert.equal(await page.locator('.trip-overlay .trip-jump').count(),1);
  assert.match(await page.innerText('#flight-body'),/m100.*传送至 m501/);
  const single=await load('single');
  assert.equal(single.meta.exit.distance,null);
  assert.equal(await page.locator('.trip-transfer').count(),0);
  assert.equal(await page.locator('#walk-exit').isVisible(),false);
  assert.deepEqual(errors,[]);
  console.log('TUNNEL UI PASS');
})().catch(error=>{console.error(error);process.exitCode=1}).finally(async()=>{
  await browser?.close();
  server.kill();
});
