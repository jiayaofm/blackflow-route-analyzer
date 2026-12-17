const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const {spawn}=require('node:child_process');
const fs=require('node:fs'),path=require('node:path');
const tmp=fs.mkdtempSync(path.join(require('node:os').tmpdir(),'blackflow-ledger-'));
const server=spawn(process.env.RUNTIME_PY||'python',['-B','-u','-c',
 'import history_db,server,sys,pathlib;history_db.DB=pathlib.Path(sys.argv[1])/"db";s=server.build_server("127.0.0.1",0);print(s.server_port);s.serve_forever()',tmp],
 {cwd:path.resolve(__dirname,'..'),windowsHide:true,stdio:['ignore','pipe','inherit']});
let browser;
(async()=>{
 const port=await new Promise((ok,bad)=>{server.once('error',bad);server.stdout.once('data',s=>ok(Number(s.toString().trim())))});
 browser=await chromium.launch({executablePath:process.env.CHROME_PATH||'C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe',headless:true});
 const p=await browser.newPage({viewport:{width:1520,height:960}});
 p.setDefaultTimeout(6500);
 const errors=[];p.on('pageerror',e=>errors.push(String(e)));
 await p.addInitScript(()=>{
   const node=(id,y,type)=>({id,x:.5,y,type,gridXY:[0,id==='a'?0:1],source:'memory',revealed:true,confirmed:true,
      existsConfirmed:true,knowledgeReason:'confirmed',typeStatus:'confirmed',completionStatus:'not-started'});
   localStorage.setItem('blackflow.route.v3',JSON.stringify({schemaVersion:2,layer:4,ap:1,difficulty:16,current:'a',
    squadId:'civilization',goal:{requireExit:false},currentConfirmed:true,edges:[],nodes:[node('a',.3,'combat_normal'),node('b',.6,'shop_green')],
    memoryGoods:[{id:'rogue_6_scrap_G_09',value:112,name:'板藤',kind:'goods'},{id:'rogue_6_scrap_G_18',value:4,name:'无缘果',kind:'goods'}],
    memoryMoves:[{id:'rogue_6_scrap_M_10',name:'坎诺特的触须',uses:2,charges:[2],source:'memory',autoRule:true}]}));
 });
 await p.goto('http://127.0.0.1:'+port);
 await p.locator('#primary .econ-line').waitFor();
 assert.match(await p.innerText('#primary'),/116 → 126.*触须 \+4/);
 await p.click('#economy summary');
 await p.fill('#econ-pick','3');await p.locator('#econ-pick').blur();
 await p.waitForFunction(()=>document.querySelector('#primary').textContent.includes('试算 +12'));
 await p.click('#primary .econ-line summary');
 assert.match(await p.innerText('#primary'),/板藤 ×1.*112.*12/);
 await p.click('#history-open');
 await p.waitForFunction(()=>document.querySelector('#hist-stats').textContent.includes('已建档 3 局'));
 assert.match(await p.innerText('#hist-source'),/移动样本 · 1 局 · 29 次加工品移动/);
 await p.fill('#hist-run','样本甲');
 await p.click('#hist-save');
 await p.waitForFunction(()=>document.querySelector('#hist-message').textContent.includes('已保存推荐'));
 await p.click('#hist-save');
 await p.waitForFunction(()=>document.querySelector('#hist-message').textContent.includes('未重复'));
 await p.reload();await p.locator('#primary .econ-line').waitFor();
 await p.click('#history-open');
 await p.selectOption('#hist-node','b'); await p.selectOption('#hist-mode','rogue_6_scrap_M_10');
 await p.fill('#hist-ap','0');await p.click('#hist-actual');
 await p.waitForFunction(()=>document.querySelector('#hist-message').textContent.includes('已记录'));
 assert.match(await p.innerText('#hist-stats'),/9 个决策点.*9 条实走首步/);
 assert.equal(await p.inputValue('#hist-ap'),'0');
 await p.selectOption('#hist-kind','manual');
 assert.match(await p.innerText('#hist-pairs'),/板藤.*诡意行商/);
 if(process.env.LEDGER_PREVIEW)await p.screenshot({path:process.env.LEDGER_PREVIEW});
 await p.click('#history-close');assert.deepEqual(errors,[]);
 console.log('HISTORY UI PASS');
})().catch(e=>{console.error(e);process.exitCode=1}).finally(async()=>{await browser?.close();server.kill()});
