// The map is a saved second-floor fixture. Inventory and AP are simulated.
const assert=require('node:assert/strict');
const {chromium}=require('playwright');
const {spawn}=require('node:child_process');
const {createInterface}=require('node:readline');
const server=spawn(process.env.RUNTIME_PY||'python',['-B','-u','-c',`
import json,sys,memory_sync,server
sys.path.insert(0,'tests')
from test_ending_marks import relics
memory_sync.sync=lambda *a,**kw:dict(status='unknown',reason='offline')
def ok(value):return dict(status='ok',value=value)
def sample(owned,stock,ap=3):
    board=json.load(open('tests/memory_domain.json'))
    board['ap']=ap
    inv=[dict(key='band',id='rogue_6_band_25',layer=0,used=False,count=1)]+relics(*owned)
    gear=[dict(key=str(i),id='rogue_6_scrap_M_%02d'%i,useCnt=n,value=0,equipped=False) for i,n in stock]
    return memory_sync.format_snapshot(dict(theme='rogue_6',grade=16,status='ok',
        session='prayer-and-alpha',map=ok(board),relics=ok(inv),
        goods=ok(dict(walking=True,limit=10,items=gear))))
s=server.build_server('127.0.0.1',0)
print(json.dumps([s.server_port,sample([],[(11,3),(2,1),(1,1)]),sample([],[]),
    sample([],[],1),sample([7],[]),sample([7,1],[]),sample([7,1,2],[])]))
s.serve_forever()
`],{cwd:require('node:path').resolve(__dirname,'..'),windowsHide:true,stdio:['ignore','pipe','inherit']});
let browser;
(async()=>{
  const [port,full,short,blocked,needAlpha,needBeta,both]=await new Promise((ok,fail)=>{
    server.once('error',fail);
    server.once('exit',code=>fail(Error('Server stopped '+code)));
    createInterface({input:server.stdout}).once('line',line=>ok(JSON.parse(line)));
  });
  browser=await chromium.launch({executablePath:process.env.CHROME_PATH||
    'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
  const p=await browser.newPage({viewport:{width:1900,height:1030}});
  const errors=[];
  p.on('pageerror',e=>errors.push(e.message));
  p.setDefaultTimeout(18000);
  let snapshot;
  await p.route('**/api/memory/snapshot',r=>r.fulfill({json:snapshot}));
  await p.goto('http://127.0.0.1:'+port);
  await p.waitForFunction(()=>!!document.querySelector('#mem-read').onclick);
  await p.click('#plan-options > summary');
  await p.selectOption('#hunt-mode','prefer');
  await p.click('#plan-options > summary');
  async function read(data){
    snapshot={...data,sampledAt:new Date().toISOString()};
    const pending=p.waitForResponse(r=>{
      if(!r.url().endsWith('/api/plan'))return false;
      const s=r.request().postDataJSON().state;
      return s.current==='m101' && s.ap===data.map.ap && s.ownedParts.length===data.goods.length &&
        ['prayer','alpha','beta'].every(k=>s.endingMarks?.[k]===data.map.endingMarks[k]);
    });
    await p.click('#mem-read');
    const result=await (await pending).json();
    console.log('Route',result.sandRoute,result.prayerExit,result.primary?.nodes);
    return result;
  }
  const first=await read(full);
  assert.deepEqual(first.sandRoute,{status:'planned',target:'m2'});
  assert.equal(first.prayerExit.required,true);
  assert.ok(first.primary.nodes.includes('m2'));
  for(const r of [first.primary,first.alternative,...first.routes,...first.exploration].filter(Boolean))
    assert.equal(r.nodes.at(-1),'m401');
  await p.waitForFunction(()=>document.querySelector('#reserve-advice').innerText.includes('我受雇于梅兰德'));
  await p.waitForFunction(()=>document.querySelector('#primary').innerText.includes('m401'));
  assert.equal(await p.locator('.trip-overlay .trip-line').count(),first.primary.steps.length);
  await p.locator('.trip-overlay [data-from="m2"][data-to="m301"] .trip-jump').waitFor();
  assert.ok(await p.getByText('查看最短通路',{exact:true}).isHidden());
  assert.match(await p.innerText('#combo-hint'),/必走险路尽头/);
  if(process.env.SAND_SCREENSHOT)await p.screenshot({path:process.env.SAND_SCREENSHOT});
  const fallback=await read(short);
  assert.equal(fallback.sandRoute.status,'conflict');
  assert.equal(fallback.primary.nodes.at(-1),'m401');
  await p.waitForFunction(()=>document.querySelector('#reserve-advice').innerText.includes('三层再找'));
  const unavailable=await read(blocked);
  assert.equal(unavailable.primary,null);
  assert.deepEqual(unavailable.next,[]);
  assert.equal(unavailable.alternative,null);
  await p.waitForFunction(()=>document.querySelector('#blocked').innerText.includes('必须经过险路尽头'));
  assert.equal(await p.innerText('#primary'),'');
  assert.equal(await p.locator('.trip-overlay').count(),0);
  const clue=await read(needAlpha);
  assert.equal(clue.sandRoute.status,'planned');
  assert.ok(clue.primary.nodes.includes('m2'));
  const beta=await read(needBeta);
  assert.equal(beta.sandRoute,null);
  const done=await read(both);
  assert.equal(done.sandRoute,null);
  assert.deepEqual(beta.primary.nodes,done.primary.nodes);
  await p.waitForFunction(()=>!document.querySelector('#reserve-advice').innerText.includes('我受雇于梅兰德'));
  await read(full);
  await p.click('.map-tools summary');
  const pending=p.waitForEvent('download');
  await p.click('#btn-export');
  const path=await (await pending).path();
  const saved=JSON.parse(require('node:fs').readFileSync(path,'utf8'));
  assert.equal(saved.memoryZoneId,'zone_2');
  assert.equal(saved.endingMarks.alpha,false);
  await p.setInputFiles('#file-input',path);
  await p.waitForFunction(()=>{
    const m=JSON.parse(localStorage.getItem('blackflow.route.v3'));
    return !m.memorySession && m.endingMarks?.prayer===false && m.endingMarks?.alpha===false;
  });
  assert.deepEqual(errors,[]);
  console.log('SAND ROUTE UI PASS');
})().catch(e=>{console.error(e);process.exitCode=1;}).finally(async()=>{
  await browser?.close();
  server.kill();
});
