// Exercise the actual UI against the offline map. No live client or local profile.
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const {spawn}=require('node:child_process');
const {resolve}=require('node:path');
const server=spawn(process.env.RUNTIME_PY||'python',['-B','-u','-c',[
  'import json,server,memory_sync',
  'raw=json.load(open("tests/memory_domain.json"))',
  'ok=lambda v:dict(status="ok",value=v)',
  'items=[dict(key=str(i),id="rogue_6_scrap_M_%02d"%i,useCnt=n,value=0,equipped=False) for i,n in [(11,1),(2,1),(6,2)]]',
  'memory_sync.read_run=lambda:dict(theme="rogue_6",grade=16,status="ok",session="reserve-test",map=ok(raw),relics=ok([]),goods=ok(dict(walking=True,items=items,limit=10)))',
  's=server.build_server("127.0.0.1",0)',
  'print(s.server_port)',
  's.serve_forever()'
].join(';')],{cwd:resolve(__dirname,'..'),windowsHide:true,stdio:['ignore','pipe','ignore']});
let browser;
(async()=>{
  const port=await new Promise((ok,fail)=>{
    server.once('error',fail);server.once('exit',v=>fail(Error('server exit '+v)));
    server.stdout.once('data',buf=>ok(Number(String(buf).trim())));
  });
  browser=await chromium.launch({executablePath:process.env.CHROME_PATH||'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
  const p=await browser.newPage({viewport:{width:1800,height:1024}});
  p.setDefaultTimeout(11000);
  const errors=[];p.on('pageerror',e=>errors.push(e.message));
  const saved=()=>p.evaluate(()=>JSON.parse(localStorage.getItem('blackflow.route.v3')));
  const run=async(button,check)=>{
    const reply=p.waitForResponse(r=>r.url().endsWith('/api/plan') && check(r.request().postDataJSON().state));
    await button();
    return (await reply).json();
  };
  const layer=async n=>{await p.fill('#layer',String(n));await p.locator('#layer').blur()};
  await p.goto('http://127.0.0.1:'+port);
  await p.waitForFunction(()=>!!document.querySelector('#mem-read').onclick);
  let result=await run(()=>p.click('#mem-read'),s=>s.current==='m101'&&s.comboReserve&&s.movementItems.length===3);
  assert.equal(result.mobilityReserve.initial.big,1);
  assert.ok(result.mobilityReserve.initial.ready);
  assert.equal(result.primary.carry.support,3);
  assert.ok(result.flight.items.every(i=>!i.currentTargets.length));
  await p.locator('#primary .carry-left').waitFor();
  assert.match(await p.innerText('#primary .carry-left'),/大飞 1.*远距 2.*八向 1/);
  result=await run(()=>layer(5),s=>s.layer===5);
  assert.equal(result.mobilityReserve.landing,null);
  assert.equal(await p.locator('#ending-landing option[value=m301]').count(),1);
  assert.equal(await p.locator('#ending-landing option[value=m101]').count(),0);
  result=await run(()=>p.selectOption('#ending-landing','m301'),s=>s.endingLanding==='m301');
  assert.deepEqual(result.flight.items.find(i=>i.name==='结构性原理').currentTargets,['m301']);
  assert.ok(result.primary.nodes.includes('m301'));
  assert.equal((await saved()).endingLanding,'m301');
  await p.reload();
  await p.waitForFunction(()=>document.querySelector('#ending-landing').value==='m301');
  await p.waitForFunction(()=>document.querySelector('#reserve-advice').innerText.includes('已规划至结局落点 m301'));
  if(process.env.COMBO_PREVIEW){
    await p.locator('#combo-panel').scrollIntoViewIfNeeded();
    await p.screenshot({path:process.env.COMBO_PREVIEW});
  }
  await p.locator('#layer-nodes [data-id=m2] .node-dot').click({force:true});
  await p.waitForFunction(()=>!document.querySelector('#pin-landing').disabled);
  result=await run(()=>p.click('#pin-landing'),s=>s.endingLanding==='m2');
  assert.equal(result.mobilityReserve.landing,'m2');
  await run(()=>layer(4),s=>s.layer===4&&!s.endingLanding);
  assert.equal((await saved()).endingLanding,null);
  result=await run(()=>p.uncheck('#combo-reserve'),s=>!s.comboReserve);
  assert.equal(result.mobilityReserve,null);
  assert.equal((await saved()).comboReserve,false);
  assert.deepEqual(errors,[]);
  console.log('COMBO UI PASS');
})().catch(e=>{console.error(e);process.exitCode=1}).finally(async()=>{await browser?.close();server.kill()});
