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
  let session='first', originium, goods=[];
  await page.route('**/api/memory/snapshot',async route=>{
    const {nodes,edges,layer,ap,difficulty,current,currentVerified}=example();
    await route.fulfill({json:{status:'ok',session,grade:16,originium,goods,relics:[],sampledAt:new Date().toISOString(),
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
  assert.equal(result.resource.originiumSource,'manual');
  assert.match(await page.innerText('#mem-result'),/重启规划器.*保留手填/);
  assert.equal(await price.inputValue(),'0');
  session='second';
  result=await read(()=>page.click('#mem-read'));
  assert.equal(result.resource.originiumKnown,false);
  assert.equal(await input.inputValue(),'');
  assert.doesNotMatch(await page.innerText('#mem-result'),/重启规划器/);

  const quick=()=>read(()=>page.click('#mem-read'));
  const preview=async()=>{
    await page.click('#mem-preview');
    await page.getByRole('button',{name:'应用所选项'}).waitFor();
  };
  const apply=()=>read(()=>page.getByRole('button',{name:'应用所选项'}).click());
  const cashLabel=page.locator('#originium-label');
  goods=[natural];
  originium=7;
  result=await quick();
  assert.equal(result.resource.originiumSource,'memory');
  assert.equal(result.budget.funds,17);
  assert.equal(result.budget.percent,50);
  assert.match(await cashLabel.innerText(),/自动/);
  assert.equal(await input.isEditable(),true);
  assert.match(await page.innerText('#mem-saved'),/源石锭 7/);
  result=await read(()=>page.reload());
  await openResources();
  assert.equal(result.resource.originiumSource,'memory');
  originium=0;
  result=await quick();
  assert.match(await page.locator('#mem-result').textContent(),/源石锭 7 → 0/);
  assert.equal(result.resource.originiumKnown,true);
  assert.equal(result.budget.funds,10);
  assert.equal(await input.inputValue(),'0');
  originium=null;
  result=await quick();
  assert.equal(result.resource.originiumKnown,false);
  assert.equal(result.resource.originiumSource,null);
  assert.equal(result.budget.funds,null);
  assert.equal(await input.inputValue(),'');
  assert.match(await page.innerText('#mem-result'),/源石锭未读到/);
  result=await read(()=>page.click('#mem-undo'));
  assert.equal(result.resource.originiumSource,'memory');
  assert.equal(await input.inputValue(),'0');
  result=await edit(input,'21');
  assert.equal(result.resource.originiumSource,'manual');
  assert.match(await cashLabel.innerText(),/手填/);
  assert.match(await page.innerText('#mem-saved'),/源石锭 21/);
  result=await quick();
  assert.equal(result.budget.funds,31);
  assert.match(await page.innerText('#mem-result'),/保留手填/);

  originium=6;
  await preview();
  assert.equal(await input.inputValue(),'21');
  assert.match(await page.innerText('#mem-result'),/源石锭 6/);
  await page.getByLabel('同步源石锭').uncheck();
  result=await apply();
  assert.equal(result.resource.originiumSource,'manual');
  assert.equal(result.resource.originium,21);
  // Synchronize only the balance. The network snapshot has no goods now.
  goods=[];
  await preview();
  const controls=page.locator('#mem-result input[type=checkbox]');
  for (const el of await controls.all()) if (await el.isEnabled()) await el.uncheck();
  await page.getByLabel('同步源石锭').check();
  result=await apply();
  assert.equal(result.resource.originium,6);
  assert.equal(result.resource.originiumSource,'memory');
  assert.equal(result.budget.funds,16);
  originium=1000;
  result=await quick();
  assert.equal(result.resource.originiumKnown,false);
  assert.equal(result.budget.funds,null);
  session='third'; originium=0;
  result=await quick();
  assert.equal(result.resource.originiumKnown,true);
  assert.equal(result.resource.originiumSource,'memory');
  assert.equal(result.budget.funds,0);
  assert.equal(result.budget.percent,20);
  // The parts panel also counts the movement item. Only natural goods are sellable.
  const seed={kind:'goods',name:'种子',id:'rogue_6_scrap_G_01',value:2};
  goods=[{...seed,key:'a1'},{...seed,key:'a2'},
    {key:'m',kind:'move',name:'结构性原理',id:'rogue_6_scrap_M_11',value:1,remainingUses:3}];
  result=await quick();
  assert.match(await page.innerText('#sale-label'),/可售自然物/);
  assert.match(await page.locator('#mem-saved .inv-benefits').textContent(),/总估价 5 .*可售自然物 4 锭/);
  assert.equal(await price.inputValue(),'4');
  assert.equal(result.budget.saleValue,4);
  assert.equal(result.budget.funds,4);
  originium=10;
  result=await quick();
  assert.equal(result.budget.funds,14);
  assert.equal(result.budget.percent,20);
  result=await load({...example('shop_yellow'),resource:{originium:3},memoryGoods:[natural]});
  assert.ok(!result.budget);
  assert.doesNotMatch(await card.innerText(),/诡意行商|预计可用|预算待核/);
  assert.deepEqual(errors,[]);
  console.log('SHOP BUDGET UI PASS');
})().catch(error=>{console.error(error);process.exitCode=1}).finally(async()=>{
  await browser?.close();
  server.kill();
});
