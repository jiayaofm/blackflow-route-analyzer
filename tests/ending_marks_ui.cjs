// Same-session ending changes from generated maps. The browser never calls a live reader.
const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const {spawn} = require('node:child_process');
const {createInterface} = require('node:readline');
const {resolve} = require('node:path');
const server = spawn(process.env.RUNTIME_PY || 'python', ['-B','-u','-c',`
import json, sys, memory_sync, server
sys.path.insert(0, "tests")
from test_ending_marks import board, relics, row
memory_sync.sync = lambda *a, **kw: dict(status="unknown", reason="offline")
def ok(value):
    return dict(status="ok", value=value)
def sample(pact, puzzle):
    raw = board()
    if not puzzle:
        row(raw, 100)["attach"] = []
    flight = dict(key="11", id="rogue_6_scrap_M_11", useCnt=1, value=0, equipped=False)
    return memory_sync.format_snapshot(dict(theme="rogue_6", grade=16, status="ok",
        session="ending-test", map=ok(raw), relics=ok(relics(1, 2, 8 if pact else 7)),
        goods=ok(dict(walking=True, limit=10, items=[flight]))))
s = server.build_server("127.0.0.1", 0)
print(json.dumps([s.server_port, sample(False, True), sample(True, True), sample(True, False)]))
s.serve_forever()
`], {cwd:resolve(__dirname,'..'), windowsHide:true, stdio:['ignore','pipe','inherit']});
let browser;
(async()=>{
  const [port, prayer, pact, unmarked] = await new Promise((ok, fail)=>{
    server.once('error', fail);
    server.once('exit', code=>fail(Error('offline server stopped '+code)));
    createInterface({input:server.stdout}).once('line', line=>ok(JSON.parse(line)));
  });
  browser = await chromium.launch({executablePath:process.env.CHROME_PATH ||
    'C:/Program Files/Google/Chrome/Application/chrome.exe', headless:true});
  const p = await browser.newPage({viewport:{width:1800,height:1024}});
  p.setDefaultTimeout(11000);
  const errors = [];
  p.on('pageerror', e=>errors.push(e.message));
  let snapshot;
  await p.route('**/api/memory/snapshot', route=>route.fulfill({json:snapshot}));
  const read = async data=>{
    snapshot = {...data, sampledAt:new Date().toISOString()};
    const target = data.map.endingMarks.target;
    const planned = p.waitForResponse(r=>r.url().endsWith('/api/plan') &&
      r.request().postDataJSON().state.endingMarks?.target === target);
    await p.click('#mem-read');
    await p.waitForFunction(()=>!document.querySelector('#mem-read').disabled &&
      document.querySelector('#mem-note').textContent.includes('已同步'));
    const result = await (await planned).json();
    assert.equal(result.mobilityReserve.landing, target);
    if (target) {
      assert.equal(result.primary?.nodes.at(-1), target);
      await p.waitForFunction(id=>document.querySelector('#reserve-advice').textContent
        .includes('已规划至结局落点 '+id),target);
    }
  };
  const automatic = async id=>{
    await p.waitForFunction(id=>document.querySelector('#combo-hint').textContent.includes(id), id);
    assert.ok(await p.locator('#landing-row').isHidden());
  };
  const tag = text=>p.locator('.field-label-tag').filter({hasText:text});
  await p.goto('http://127.0.0.1:'+port);
  await p.waitForFunction(()=>!!document.querySelector('#mem-read').onclick);
  await read(prayer);
  await automatic('m701');
  assert.match(await p.textContent('#reserve-advice'), /大飞用尽.*m100/);
  await tag('四结局前置').waitFor();
  await tag('二结局真入口').waitFor();
  assert.equal(await p.locator('#layer-nodes .ending-star').count(), 1);
  assert.equal(await p.locator('#layer-nodes [data-id=m201] .field-label-tag').count(), 0);
  if(process.env.ENDING_SCREENSHOT){
    await p.locator('#combo-panel').scrollIntoViewIfNeeded();
    await p.screenshot({path:process.env.ENDING_SCREENSHOT});
  }
  await read(pact);
  await automatic('m100');
  assert.equal(await tag('四结局前置').count(), 0);
  await read(unmarked);
  await p.locator('#landing-row').waitFor();
  assert.equal(await tag('二结局真入口').count(), 0);
  const manual = p.waitForResponse(r=>r.url().endsWith('/api/plan') &&
    r.request().postDataJSON().state.endingLanding === 'm201');
  await p.selectOption('#ending-landing', 'm201');
  assert.equal(await p.inputValue('#ending-landing'), 'm201');
  const fallback = await (await manual).json();
  assert.equal(fallback.primary.nodes.at(-1), 'm201');
  assert.ok(!fallback.primary.nodes.some(id=>['m100','m102'].includes(id)));
  await read(pact);
  await automatic('m100');
  await p.reload();
  await automatic('m100');
  assert.equal(await p.inputValue('#ending-landing'), '');
  await tag('二结局真入口').waitFor();
  assert.deepEqual(errors, []);
  console.log('ENDING MARKS UI PASS');
})().catch(e=>{console.error(e);process.exitCode=1}).finally(async()=>{await browser?.close();server.kill()});
