// Replay maps on a local server. Only the inventory and user preferences vary.
const assert = require('node:assert/strict');
const {chromium} = require('playwright');
const {spawn} = require('node:child_process');
const {createInterface} = require('node:readline');
const {resolve} = require('node:path');
const server = spawn(process.env.RUNTIME_PY || 'python', ['-B','-u','-c',`
import json, memory_sync, server
memory_sync.sync = lambda *a, **kw: dict(status="unknown",reason="offline")
def ok(rows):
    return dict(status="ok",value=rows)
def snapshot(name, held):
    board = json.load(open("tests/memory_" + name + ".json"))
    relics = [dict(key="r_0", id="rogue_6_band_25", count=1, used=False, layer=0)]
    if held:
        relics.append(dict(key="r_1", id="rogue_6_relic_final_7", count=1, used=False, layer=1))
    return memory_sync.format_snapshot(dict(theme="rogue_6", status="ok",grade=16,
        session="offline",map=ok(board),relics=ok(relics),goods=ok(dict(walking=True,limit=10,items=[]))))
s=server.build_server("127.0.0.1",0)
print(json.dumps([s.server_port, [[snapshot(k,False),snapshot(k,True)] for k in ["visible","domain"]]]))
s.serve_forever()
`], {cwd:resolve(__dirname,'..'), windowsHide:true, stdio:['ignore','pipe','inherit']});
let browser;
(async()=>{
  const [port,pairs] = await new Promise((ok,fail)=>{
    server.once('error',fail);
    server.once('exit',code=>fail(Error('Server exited '+code)));
    createInterface({input:server.stdout}).once('line',line=>ok(JSON.parse(line)));
  });
  browser = await chromium.launch({executablePath:process.env.CHROME_PATH ||
    'C:/Program Files/Google/Chrome/Application/chrome.exe',headless:true});
  const p=await browser.newPage({viewport:{width:1760,height:960}});
  p.setDefaultTimeout(18000);
  const errors=[];
  p.on('pageerror',e=>errors.push(e.message));
  let snapshot;
  await p.route('**/api/memory/snapshot',route=>route.fulfill({json:snapshot}));
  await p.goto('http://127.0.0.1:'+port);
  await p.waitForFunction(()=>!!document.querySelector('#mem-read').onclick);
  await p.click('#plan-options > summary');
  await p.selectOption('#hunt-mode','prefer');
  await p.click('#plan-options > summary');
  async function read(data){
    snapshot={...data, sampledAt:new Date().toISOString()};
    const res=p.waitForResponse(r=>{
      if (!r.url().endsWith('/api/plan')) return false;
      const state=r.request().postDataJSON().state;
      return state.layer===data.map.layer && state.huntPolicy.mode==='prefer' &&
        state.endingMarks?.prayer===data.map.endingMarks.prayer;
    });
    await p.click('#mem-read');
    const result=await (await res).json();
    console.log('Layer', data.map.layer, result.prayerExit, result.primary?.nodes, result.primary?.endKind);
    return result;
  }
  for (const [missing, held] of pairs){
    const target=missing.map.nodes.find(n=>n.type==='dangerous_end').id;
    const first=await read(missing);
    assert.deepEqual(first.prayerExit,{status:'planned',target,...(missing.map.layer===2?{required:true}:{})});
    assert.equal(first.primary.nodes.at(-1),target);
    assert.equal(first.primary.exited,true);
    await p.waitForFunction(()=>document.querySelector('#reserve-advice').textContent.includes('10 源石锭'));
    assert.match(await p.innerText('#combo-hint'),missing.map.layer===2 ? /未持有谒日之祈，必走险路尽头/ : /未持有谒日之祈，优先险路尽头/);
    if (process.env.PRAYER_SCREENSHOT && missing.map.layer===2)
      await p.screenshot({path:process.env.PRAYER_SCREENSHOT});
    const second=await read(held);
    assert.deepEqual(second.prayerExit,{status:'held',target:null});
    assert.ok(second.primary.huntWillTrigger);
    await p.waitForFunction(()=>!document.querySelector('#reserve-advice').textContent.includes('10 源石锭'));
    assert.match(await p.innerText('#combo-hint'),/持有谒日之祈/);
    assert.doesNotMatch(await p.innerText('#combo-hint'),/(优先|必走)险路尽头/);
  }
  assert.deepEqual(errors,[]);
  console.log('PRAYER EXIT UI PASS');
})().catch(e=>{console.error(e);process.exitCode=1;}).finally(async()=>{
  await browser?.close();
  server.kill();
});
