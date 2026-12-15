// Offline only. All snapshots and maps are synthetic.
const assert = require('node:assert/strict');
const {spawn} = require('node:child_process');
const {resolve} = require('node:path');
const {chromium} = require('playwright');
const server = spawn(process.env.RUNTIME_PY || 'python', ['-B','-u','-c',
  'import server; s=server.build_server("127.0.0.1",0); print(s.server_port); s.serve_forever()'],
  {cwd:resolve(__dirname,'..'),windowsHide:true,stdio:['ignore','pipe','inherit']});
let browser;
function example(shop='shop_green') {
  function node(id,x,type) {
    return {id,type,x,y:.5,source:'memory',gridXY:[id==='a'?0:1,0],typeVerified:true,confirmed:true,
      existsConfirmed:true,revealed:true,knowledgeReason:'confirmed',completionStatus:'not-started'};
  }
  return {schemaVersion:2,layer:4,ap:1,difficulty:16,goal:{requireExit:false},
    current:'a',currentVerified:true,currentConfirmed:true,squadId:'civilization',
    memorySession:'first',memoryZone:1004,memoryZoneId:'zone_4',
    nodes:[node('a',.3,'forest_empty'),node('b',.7,shop)],
    edges:[{from:'a',to:'b',source:'memory',unitCandidate:true,twoWay:true,cells:1,
      observed:true,confirmationSource:'memory',cellsStatus:'confirmed',structureStatus:'confirmed'}]};
}
(async()=>{
  const port=await new Promise((ok,fail)=>{
    server.once('error',fail);
    server.once('exit',code=>fail(Error('Server stopped: '+code)));
    server.stdout.once('data',buf=>ok(Number(buf.toString().trim())));
  });
  browser=await chromium.launch({headless:true,
    executablePath:process.env.CHROME_PATH || 'C:/Program Files/Google/Chrome/Application/chrome.exe'});
  const page=await browser.newPage({viewport:{width:1570,height:940}});
  const errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  page.setDefaultTimeout(7500);
  const url='http://127.0.0.1:'+port;
  const input=page.locator('#r-originium'), price=page.locator('#r-sale-value');
  const card=page.locator('#primary .econ-line');
  const natural={id:'rogue_6_scrap_G_09',kind:'goods',name:'板藤',value:10};
  let session='first';
  await page.route('**/api/memory/snapshot',async route=>{
    const {nodes,edges,layer,ap,difficulty,current,currentVerified}=example();
    await route.fulfill({json:{status:'ok',session,grade:16,goods:[],relics:[],sampledAt:new Date().toISOString(),
      map:{nodes,edges,layer,ap,difficulty,current,currentVerified,zoneId:'zone_4',zone:1004}}});
  });
  const read=async action=>{
    const [response]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('/api/plan')),action()]);
    const plan=await response.json();
    assert.equal(response.status(),200);
    assert.equal(plan.primary?.steps?.[0]?.nodeId,'b');
    await card.waitFor();
    return {resource:response.request().postDataJSON().state.resource,budget:plan.primary.economy.greenBudget};
  };
  const openResources=()=>page.getByText('资源与移动道具',{exact:true}).click();
  const edit=(field,v)=>read(async()=>{await field.fill(v);await field.blur()});
  const load=async map=>{
    const data=await read(()=>page.locator('#file-input').setInputFiles({
      name:'board.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(map))}));
    return data;
  };
  await page.goto(url,{waitUntil:'networkidle'});
  await openResources();
  const base={...example(),memoryGoods:[natural],resource:{originium:0,saleValue:88}};
  let result=await load(base);
  assert.equal(result.resource.originiumKnown,false); // legacy zero
  assert.equal(result.resource.inventoryKnown,true);
  assert.equal(result.resource.saleValue,null);
  assert.equal(await input.inputValue(),'');
  assert.equal(await price.inputValue(),'10');
  assert.equal(await price.isEditable(),false);
  assert.match(await card.innerText(),/预算待核.*暂不降权/);
  for (const [balance,percent] of [[0,20],[5,50],[20,80],[35,100]]) {
    result=await edit(input,String(balance));
    assert.equal(result.resource.originiumKnown,true);
    assert.equal(result.budget.funds,balance+10);
    assert.equal(result.budget.percent,percent);
    await card.getByText(new RegExp('预计可用 '+(balance+10)+' 锭.*保留 '+percent+'%')).waitFor();
  }
  await edit(input,'0');
  result=await read(()=>page.reload());
  assert.equal(result.resource.originiumKnown,true);
  assert.equal(await input.inputValue(),'0');
  await openResources();
  result=await edit(input,'');
  assert.equal(result.resource.originiumKnown,false);
  assert.equal(result.budget.funds,null);
  result=await load({...example(),resource:{originium:5}});
  assert.equal(result.resource.originiumKnown,true);
  assert.equal(result.resource.inventoryKnown,false);
  assert.equal(await price.isEditable(),true);
  result=await edit(price,'10');
  assert.equal(result.budget.funds,15);
  assert.equal(result.budget.manual,true);
  result=await load({...example(),resource:{originium:5},memoryGoods:[natural,{...natural,value:null}]});
  assert.equal(result.budget.funds,null);
  result=await edit(price,'25');
  assert.equal(result.budget.funds,30);
  assert.equal(result.budget.manual,true);
  assert.equal((await edit(price,'')).resource.saleValue,null);
  result=await read(()=>page.click('#mem-read'));
  assert.equal(result.resource.originium,5); // same session
  assert.equal(await price.inputValue(),'0');
  session='second';
  result=await read(()=>page.click('#mem-read'));
  assert.equal(result.resource.originiumKnown,false);
  assert.equal(await input.inputValue(),'');
  result=await load({...example('shop_yellow'),resource:{originium:3},memoryGoods:[natural]});
  assert.ok(!result.budget);
  assert.doesNotMatch(await card.innerText(),/诡意行商|预计可用|预算待核/);
  assert.deepEqual(errors,[]);
  console.log('SHOP BUDGET UI PASS');
})().catch(error=>{console.error(error);process.exitCode=1}).finally(async()=>{
  await browser?.close();
  server.kill();
});
