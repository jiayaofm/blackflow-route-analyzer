// Offline decision journal. Refreshing or recalculating never inserts a row.
window.bindHistory = function(getPayload,getPlan,getRelics,replan,esc) {
  const $=id=>document.getElementById(id);
  const dialog=$('history-dialog'),select=$('hist-choice'),msg=$('hist-message');
  let list=[],seq=0,openedPlan=null;
  const txt=(id,text)=>{$(id).textContent=text};
  const num=id=>Math.min(99,Math.max(0,Math.trunc($(id).valueAsNumber||0)));
  const useHistory=$('hist-use'), side=$('hist-side'), items=$('hist-item');
  const pref='blackflow.history.ranking';
  try { useHistory.checked=localStorage.getItem(pref)!=='off'; } catch {}
  useHistory.onchange=()=>{
    try { localStorage.setItem(pref,useHistory.checked?'on':'off'); } catch {}
    replan();
  };
  side.onchange=replan;
  function evidence(h) {
    if(!h?.matched || !h.target)return '';
    const t=h.target;
    return '<details class="econ-line hist-evidence"><summary>'+
      (h.changed?'历史同分排序':'历史参考')+' · '+esc(t.name)+' '+t.count+'/'+h.moves+' 次</summary>'+
      '<div>'+esc(h.criteria.join(' · '))+'，覆盖 '+h.runs+' 局，'+t.runs+' 局选过该落点。'+
      (h.changed?'仅在同分、同首步道具的路线间调整顺序。':'未改变此路线的排序。')+'</div></details>';
  }
  function drawContext(){
    const d=getPlan()?.movementAdvice;
    items.hidden=!d;
    if(!d){
      txt('hist-context-info','暂无对应样本。可载入地图并规划，或核对主图与附区设置。');
      txt('hist-match','');txt('hist-context-note','');$('hist-rule').hidden=true;return;
    }
    const prev=items.value, first=getPlan()?.primary?.steps?.[0]?.itemId;
    const held=new Set((getPayload().movementItems||[]).filter(x=>x.uses>0).map(x=>x.id));
    items.replaceChildren(...Object.entries(d.items).map(([id,x])=>new Option((held.has(id)?'持有 · ':'')+x.item,id)));
    items.value=[prev,first,...held,'rogue_6_scrap_M_09'].find(id=>d.items[id])||items.value;
    function show(){
      const x=d.items[items.value];
      if(!x)return;
      txt('hist-context-info','当前第 '+d.layer+' 层 · '+(d.side?'附区':'主图')+'全层共 '+d.runs+' 局 '+d.total+' 次（个人补录 '+d.manual+' 次） · '+
        (d.enabled?(x.reordered?'已用于同分排序':'同分时参考'):'仅展示'));
      const caption=x.matched?x.criteria.join(' / ')+'　'+x.runs+' 局 '+x.moves+' 次':
        '该加工品只有 '+x.itemRuns+' 局 '+x.itemMoves+' 次，以下为同区域全局频次';
      $('hist-match').innerHTML='<div class="hist-criteria">'+esc(caption)+'</div>'+x.top.map((t,i)=>
        '<div class="hist-rank"><span>'+(i+1)+'　'+esc(t.name)+'</span><meter min="0" max="'+x.moves+'" value="'+t.count+'"></meter>'+
        '<span>'+(t.count?t.count+'/'+x.moves+' 次 · '+t.runs+' 局':'上级补位 · 0 次')+'</span></div>').join('');
      const top=x.top[0];
      $('hist-rule').hidden=!(top?.count && x.matched && top.baseline && x.population);
      if(!$('hist-rule').hidden){
        const pct=n=>(100*n).toFixed(1)+'%';
        txt('hist-rule-text',x.item+' → '+top.name+'。同条件下，全部加工品有 '+top.baseline+'/'+x.population+
            ' 次前往这里。该组合支持度 '+pct(top.count/x.population)+'，置信度 '+pct(top.count/x.moves)+
            '，提升度 '+(top.count*x.population/(x.moves*top.baseline)).toFixed(2)+'。仅描述历史选择，未校正当时可达范围。');
      }
      txt('hist-context-note',x.matched?(x.top.some(t=>!t.count)?'补位来自更宽条件下的频次。':'')+
        '至少两局选过的落点才能参与同分比较。':'样本不足，显示全区域常见落点，仅供参考。');
    }
    items.onchange=show;show();
  }
  const settings=()=>({prefer:$('econ-prefer').checked,picked:num('econ-pick'),recruits:num('econ-recruit'),reveals:num('econ-reveal')});
  for(const el of $('economy').querySelectorAll('input')) el.onchange=()=>{
    if(el.type==='number')el.value=num(el.id);
    replan();
  };
  const signed=n=>n>0?'+'+n:String(n);
  function route(e) {
    if(!e)return '';
    const lines=e.lines.map(x=>esc(x.name)+' ×'+x.count+'　'+x.initial+' → '+x.estimate+(x.scenarioGain?'　试算 +'+x.scenarioGain:'')+(x.missing?'（缺价 '+x.missing+' 件）':''));
    const title=e.shop?'首店 '+esc(e.shop):'未到可核实的新店';
    const b=e.greenBudget;
    let budget='';
    if(b) {
      if(b.funds==null) {
        const missing=[b.cash==null?'源石锭':'',b.saleValue==null?'自然物总估价':''].filter(Boolean);
        budget='预算待核 · 诡意行商暂不降权';
        lines.unshift('请在左栏「资源与移动道具」补填'+(missing.join('和') || '余额和估价')+'。没有时填 0。');
      } else {
        budget='预计可用 '+esc(b.funds)+' 锭 · 诡意行商保留 '+esc(b.percent)+'%';
        lines.unshift('源石锭 '+esc(b.cash)+' ＋ '+(b.manual?'手填自然物总估价 ':'到店自然物估价 ')+esc(b.saleValue)+
          (b.bonus?' ＋ 触须 '+esc(b.bonus):'')+' ＝ '+esc(b.funds)+' 锭');
      }
    }
    const value=b&&b.saleValue==null?'估价待核':b?.manual?'手填总估价 '+esc(b.saleValue):'估价 '+e.initial+' → '+e.estimate;
    return '<details class="econ-line"><summary>'+title+' · '+value+
      (e.bonus?' · 触须 +'+e.bonus:'')+(e.scenarioGain?' · 另试算 +'+e.scenarioGain:'')+
      (budget?'<br>'+budget:'')+
      '</summary>'+[...lines,...e.notes.map(esc),e.shop?'同分比较增量 '+signed(e.comparison)+' 锭（估价变化及触须）':'沿途估价仅展示，未计入同分排序',
        '假设不卖出或丢弃，缺价不计，随机变化和试算不计入排序。'].map(v=>'<div>'+v+'</div>').join('')+'</details>';
  }
  async function api(path,body){
    const res=await fetch('/api/history/'+path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
    const data=await res.json();
    if(!res.ok)throw Error(data.error||'读取记录失败');
    return data;
  }
  function showActual(){
    const r=list.find(o=>o.id===select.value);
    $('hist-review').hidden=!r;
    if(!r)return;
    txt('hist-suggest','当时推荐 '+r.best_node+' · '+(r.item_name|| (r.best_mode==='reenter'?'原地再访':'步行')));
    const nodes=$('hist-node'),mode=$('hist-mode');
    nodes.replaceChildren(new Option('选择实际落点',''),...Object.entries(r.targets).map(([k,v])=>new Option(k+' · '+v,k)));
    mode.replaceChildren(new Option('选择方式',''),new Option('步行','move'),new Option('原地再访','reenter'),
      ...Object.entries(r.items).map(([k,v])=>new Option(v,k)));
    nodes.value=r.node||'';mode.value=r.item_id||r.mode||'';
    $('hist-ap').value=r.next_ap??'';
    txt('hist-actual',r.node?'更正实走记录':'保存实走记录');
  }
  select.onchange=showActual;
  async function load(id){
    const token=++seq;
    const d=await api('summary',{});
    if(token!==seq)return;
    const n=d.count;
    txt('hist-stats','已建档 '+n.run+' 局 · '+n.decision+' 个决策点 · '+n.prediction+' 份推荐 · '+n.actual+' 条实走首步');
    txt('hist-replay',n.fog+' 格揭示 · '+n.shop+' 段商店 · '+n.trade+' 笔交易 · 卖出 '+d.totals.sold+' 锭 / 买入 '+d.totals.bought+' 锭');
    const draw=()=>{
      const manual=$('hist-kind').value==='manual';
      const pairs=manual?d.held:d.patterns;
      const sample=Number.isInteger(d.movementRuns)?d.movementRuns+' 局 · ':'';
      txt('hist-source',manual?'实走首步 · 持有物品与落点':'移动样本 · '+sample+n.movement+' 次加工品移动');
      txt('hist-explain',manual?'仅统计补录且已确认落点类型的首步。每个决策、每类持有物品只计一次。按覆盖局数与次数显示前 100 对，不参与推荐。':'只统计有加工品移动记录的对局，同一局的多段录像合并计数。道具的落点限制会影响频次，统计结果不参与路线评分。');
      txt('hist-column',manual?'持有物品':'使用加工品');
      $('hist-pairs').innerHTML=pairs.map(r=>'<tr>'+[r.item,r.target,r.runs,r.n+' / '+r.a,(100*r.support).toFixed(1)+'%',(100*r.confidence).toFixed(1)+'%',r.lift.toFixed(2)].map(x=>'<td>'+esc(String(x))+'</td>').join('')+'</tr>').join('');
      if(!pairs.length)$('hist-pairs').innerHTML='<tr><td colspan="7">暂无可用搭配。请保存含库存的推荐，再补录实走首步。</td></tr>';
    };
    $('hist-kind').onchange=draw;draw();
    list=d.live;
    select.replaceChildren(...list.map(r=>new Option((r.node?'已录':'待补')+' · '+r.run_id.slice(6)+' · '+r.layer+' 层 · '+r.id.slice(0,6),r.id)));
    if(id&&list.some(r=>r.id===id))select.value=id;
    $('hist-list').hidden=!list.length;
    showActual();
  }
  function failure(e){msg.textContent=e.message||'操作失败'}
  $('history-open').onclick=()=>{
    dialog.showModal();drawContext();
    const plan=openedPlan=getPlan();
    const first=plan?.primary?.steps?.[0];
    $('hist-save').disabled=!first;
    txt('hist-current',first?'当前主推荐 '+first.nodeId+' · '+(first.item||first.name)+' · '+plan.primary.score+' 分':'生成可执行的主推荐后，可保存当前决策。');
    msg.textContent='';load(select.value).catch(failure);
  };
  $('history-close').onclick=()=>dialog.close();
  $('hist-save').onclick=async()=>{
    const run=$('hist-run').value.trim();
    if(!run||!$('hist-run').checkValidity()){msg.textContent='请填写本局代号，限汉字、字母、数字和下划线';return}
    if(!getPlan()?.primary||openedPlan!==getPlan()){msg.textContent='地图已变，请等待规划完成后重新打开';return}
    $('hist-save').disabled=true;
    try{
      const d=await api('record',{action:'save',run,state:getPayload(),relics:getRelics().filter(r=>r?.kind==='relic').map(({id,count,used,layer})=>({id,count,used,layer}))});
      await load(d.key);msg.textContent=d.added?'已保存推荐。走完后可在下方补录。':'相同局号和状态已保存，未重复计数。';
    }catch(e){failure(e)}finally{$('hist-save').disabled=false}
  };
  $('hist-actual').onclick=async()=>{
    const key=select.value,node=$('hist-node').value,value=$('hist-mode').value,ap=$('hist-ap');
    if(!node||!value||!ap.checkValidity()){msg.textContent='请核对落点、方式与行动力';return}
    const item=value.startsWith('rogue_');
    $('hist-actual').disabled=true;
    try{
      await api('record',{action:'actual',key,node,mode:item?'item':value,itemId:item?value:null,nextAp:ap.value===''?null:ap.valueAsNumber});
      await load(key);msg.textContent='已记录实走选择。确认类型的加工品首步将在下次规划时更新。';replan();
    }catch(e){failure(e)}finally{$('hist-actual').disabled=false}
  };
  return {settings,route,evidence,refresh:()=>{if(dialog.open)drawContext()}};
};
