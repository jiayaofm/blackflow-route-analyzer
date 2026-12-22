/* Only a temporary copy is writable. Set HISTORY_TEST_DB to replay a local sample. */
const {chromium}=require('playwright');
const {spawn}=require('node:child_process');
const assert=require('node:assert/strict');
const path=require('node:path');
const server=spawn(process.env.RUNTIME_PY||'python',['-B','-u','-c',String.raw`
from pathlib import Path
from contextlib import closing
import history_db as h, movement_history as mh, server, tempfile, sqlite3, os, shutil
tmp=tempfile.TemporaryDirectory()
h.DB=Path(tmp.name)/'isolated.sqlite3'
if os.environ.get('HISTORY_TEST_DB'):
    src=Path(os.environ['HISTORY_TEST_DB']).resolve()
    with closing(sqlite3.connect(src.as_uri()+'?mode=ro', uri=True)) as source, closing(sqlite3.connect(h.DB)) as dest:
        source.backup(dest)
    if src.with_name(mh.EXTRA).exists():
        shutil.copy2(src.with_name(mh.EXTRA),h.DB.with_name(mh.EXTRA))
else:
    with h.connect() as db:
        for i in range(5):
            run='test-'+str(i)
            db.execute("INSERT INTO run(id,source,origin) VALUES (?,?,?)",(run,run,'replay'))
            for j,target in enumerate(['combat_elite'] + (['lose_and_gain'] if i<2 else [])):
                db.execute("INSERT INTO movement(run_id,seq,item_id,target_type,area) VALUES(?,?,?,?,?)",
                           (run,j,'rogue_6_scrap_M_03',target,'第5层'))
s=server.build_server("127.0.0.1",0)
print(s.server_port)
s.serve_forever()
`],{cwd:path.resolve(__dirname,'..'),windowsHide:true,stdio:['ignore','pipe','inherit']});
let browser;
(async()=>{
 const port=await new Promise((resolve,reject)=>{
    server.once('error',reject);
    server.stdout.once('data',d=>resolve(Number(d.toString().trim())));
    server.once('exit',()=>reject(Error('server exited')));
 });
 browser=await chromium.launch({executablePath:process.env.CHROME_PATH||'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe', headless:true});
 const page=await browser.newPage({viewport:{width:1580,height:990}});
 const errors=[];
 page.on('pageerror',e=>errors.push(String(e)));
 page.setDefaultTimeout(7000);
 await page.addInitScript(()=>{
   const node=(id,x,y,type)=>({id,type,x:.25+.45*x,y:.25+.45*y,gridXY:[x,y],source:'memory',
     confirmed:true,existsConfirmed:true,revealed:true,typeStatus:'confirmed',knowledgeReason:'confirmed',completionStatus:'not-started'});
   localStorage.setItem('blackflow.route.v3',JSON.stringify({schemaVersion:2,layer:5,ap:2,current:'a',currentConfirmed:true,
     nodes:[node('a',0,0,'combat_normal'),node('b',1,0,'lose_and_gain'),node('c',1,1,'combat_elite')],
     edges:[],difficulty:16,squadId:'civilization',goal:{requireExit:false},comboReserve:false,
     memoryMoves:[{id:'rogue_6_scrap_M_03',name:'标准引擎',uses:2,charges:[2],source:'memory',autoRule:true}]}));
 });
 const planned=()=>page.waitForResponse(r=>r.url().endsWith('/api/plan') && r.status()===200).then(r=>r.json());
 async function after(action){const next=planned();await action();return next;}
 const a=await after(()=>page.goto('http://127.0.0.1:'+port));
 console.log('plan',a.primary?.nodes,a.primary?.score,a.movementAdvice?.changed,a.blocked);
 assert.ok(a.movementAdvice?.enabled);
 const primary=page.locator('#primary .hist-evidence');
 await primary.waitFor();
 await page.click('#history-open');
 await page.waitForFunction(()=>document.querySelector('#hist-stats').textContent.includes('局'));
 assert.match(await page.innerText('#hist-context-info'),/当前第 5 层 · 主图全层共/);
 const engine='rogue_6_scrap_M_03';
 await page.selectOption('#hist-item',engine);
 assert.match(await page.innerText('#hist-match'),/紧急作战/);
 if(process.env.HISTORY_PREVIEW){
   await page.selectOption('#hist-item','rogue_6_scrap_M_09');
   console.log('preview', await page.innerText('#hist-match'));
   await page.locator('#hist-rule > summary').click();
   assert.match(await page.innerText('#hist-rule-text'), /18\/103.*4\.9%.*41\.7%.*2\.38/);
   await page.locator('#hist-context').screenshot({path:process.env.HISTORY_PREVIEW});
   await page.selectOption('#hist-item',engine);
 }
 await page.fill('#hist-run','同分测试');
 await page.click('#hist-save');
 await page.waitForFunction(()=>document.querySelector('#hist-message').textContent.includes('已保存'));
 await page.selectOption('#hist-node','c');
 await page.selectOption('#hist-mode',engine);
 const updated=await after(()=>page.click('#hist-actual'));
 assert.equal(updated.movementAdvice.manual,a.movementAdvice.manual+1);
 await page.waitForFunction(()=>document.querySelector('#hist-context-info').textContent.includes('个人补录 1 次'));
 const repeat=await after(()=>page.click('#hist-actual'));
 assert.equal(updated.movementAdvice.total,repeat.movementAdvice.total);
 await page.click('#history-close');
 await page.locator('#advanced-settings > summary').click();
 const b=await after(()=>page.uncheck('#hist-use'));
 assert.equal(b.movementAdvice.enabled,false);
 assert.equal(a.primary.score,b.primary.score);
 if(process.env.HISTORY_PREVIEW){
   assert.deepEqual(a.primary.nodes,['a','c','b']);
   assert.deepEqual(b.primary.nodes,['a','b','c']);
 }
 await primary.waitFor({state:'hidden'});
 const side=await after(()=>page.check('#hist-side'));
 assert.ok(!side.movementAdvice||side.movementAdvice.side);
 assert.deepEqual(errors,[]);
 console.log('CONTEXT UI PASS');
})().catch(e=>{console.error(e);process.exitCode=1}).finally(async()=>{await browser?.close();server.kill()});
