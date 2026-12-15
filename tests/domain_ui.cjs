// Local replay of a civilization squad, its visible map and three movement items.
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const {spawn}=require('node:child_process');
const server=spawn(process.env.RUNTIME_PY||'python',['-B','-u','-c',[
  'import json,server,memory_sync',
  'raw=json.load(open("tests/memory_domain.json"))',
  'items=[dict(key=str(i),id="rogue_6_scrap_M_%02d"%i,useCnt=n,value=0,equipped=False) for i,n in [(11,3),(2,1),(1,1)]]',
  'ok=lambda v:dict(status="ok",value=v)',
  'band=dict(id="rogue_6_band_25",key="band",count=1,layer=0,used=False)',
  'memory_sync.read_run=lambda:dict(theme="rogue_6",grade=16,status="ok",session="overlay",map=ok(raw),relics=ok([band]),goods=ok(dict(walking=True,items=items,limit=10)))',
  's=server.build_server("127.0.0.1",0)',
  'print(s.server_port)',
  's.serve_forever()'
].join(';')],{cwd:require('node:path').resolve(__dirname,'..'),windowsHide:true,stdio:['ignore','pipe','inherit']});
let browser;
(async()=>{
  const port=await new Promise((ok,fail)=>{
    server.once('error',fail);server.once('exit',v=>fail(Error('server exit '+v)));
    server.stdout.once('data',buf=>ok(Number(String(buf).trim())));
  });
  browser=await chromium.launch({executablePath:process.env.CHROME_PATH||'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
  const page=await browser.newPage({viewport:{width:1880,height:1020}});
  page.setDefaultTimeout(11000);
  const errors=[]; page.on('pageerror',e=>{errors.push(e);console.error(e)});
  let gone=false;
  await page.route('**/api/memory/snapshot',async route=>{
    const response=await route.fetch(),json=await response.json();
    if(gone){
      json.map.idealDomain=null;
      for(const n of json.map.nodes) Object.assign(n,{idealSource:false,idealDomain:false,ending2Clue:false});
    }
    await route.fulfill({response,json});
  });
  const data=()=>page.evaluate(()=>JSON.parse(localStorage.getItem('blackflow.route.v3')));
  const tag=(id,cls)=>page.locator('#layer-nodes [data-id='+id+'] .'+cls);
  await page.goto('http://127.0.0.1:'+port);
  await page.waitForFunction(()=>!!document.querySelector('#mem-read').onclick);
  await page.locator('#plan-options > summary').click();
  await page.selectOption('#hunt-mode','prefer');
  await page.click('#mem-read');
  await tag('m301','eye').waitFor();
  await tag('m2','clue').waitFor();
  assert.equal(await tag('m2','atlas-badge[data-marker=roamer]').count(),1);
  assert.equal(await page.locator('.memory-domain rect').count(),13);
  assert.match(await page.innerText('#domain-advice'),/去温栏.*13 格/);
  await page.waitForFunction(()=>document.querySelector('#primary').innerText.includes('返还 +2 AP'));
  const primary=await page.innerText('#primary');
  console.log(primary.slice(0,420));
  assert.equal((primary.match(/使用结构性原理/g)||[]).length,1);
  assert.match(primary,/二结局前置/);
  if(process.env.DOMAIN_PREVIEW)await page.screenshot({path:process.env.DOMAIN_PREVIEW});
  await page.click('#atlas-wide');
  if(process.env.DOMAIN_WIDE)await page.screenshot({path:process.env.DOMAIN_WIDE});
  await tag('m2','node-dot').hover();
  await page.locator('#atlas-card').getByText(/线人与线索/).waitFor();
  await page.keyboard.press('Escape');
  await page.reload();
  await tag('m301','eye').waitFor();
  assert.equal((await data()).idealDomain.affected.length,13);
  await tag('m2','clue').waitFor();
  assert.equal(await page.locator('.memory-domain rect').count(),13);
  gone=true;
  await page.click('#mem-read');
  await tag('m301','eye').waitFor({state:'detached'});
  assert.equal((await data()).idealDomain,null);
  assert.equal(await tag('m2','clue').count(),0);
  assert.equal(await page.locator('.memory-domain rect').count(),0);
  await page.click('#mem-undo');
  await tag('m2','clue').waitFor();
  assert.equal(await page.locator('.memory-domain rect').count(),13);
  await page.locator('#flight-save').evaluate(n=>n.closest('details').open=true);
  const reserved=page.waitForRequest(req=>req.url().endsWith('/api/plan') &&
    req.postDataJSON().state.movementItems.some(r=>r.id==='rogue_6_scrap_M_11'&&r.hardReserve===3));
  await page.fill('#flight-reserve','3');
  await page.locator('#flight-reserve').blur();
  assert.equal((await reserved).postDataJSON().state.movementItems.length,3);
  await page.waitForFunction(()=>!document.querySelector('#primary').innerText.includes('使用结构性原理'));
  await page.uncheck('#flight-save');
  assert.equal((await data()).flight.saveFlight,false);
  assert.deepEqual(errors,[]);
  console.log('DOMAIN PASS');
})().catch(e=>{console.error(e);process.exitCode=1}).finally(async()=>{await browser?.close();server.kill()});
