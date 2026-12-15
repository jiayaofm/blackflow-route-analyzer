/* What-if choices stay in this panel and never enter the route state. */
window.bindFogPanel = function (state, typeName, select, saveMap) {
  const $ = id=>document.getElementById(id);
  const panel=$('fog-panel'), start=$('fog-start'), complete=$('fog-complete');
  const hideSeen=$('fog-hide-seen');
  const choices=$('fog-choices'), feedback=$('fog-status'), grid=$('fog-grid');
  const el=(tag,text,cls)=>{
    const a=document.createElement(tag);
    if (text!=null) a.textContent=text;
    if (cls) a.className=cls;
    return a;
  };
  const isFog=n=>n.knowledgeReason==='game-fog' && !n.revealed && n.existsConfirmed===true;
  const pins=new Map(), excluded=new Set();
  let snapshot=null, stamp='', focused='', seq=0, timer;
  // A running older server can serve the new scripts but ignore markerRead.
  // Only correct its display for a complete floor with explicit negatives.
  function legacyNoRoamers(m,result){
    if(result.roamerStatus || !result.types?.resident || !result.rows || m.nodes.length<2)return false;
    const complete=m.memoryNodeCount==null ? result.template || result.complete :
      m.memoryNodeCount===m.nodes.length && m.nodes.every(n=>n.source==='memory');
    return complete && m.nodes.every(n=>(n.manualMarkers?.roamer ?? n.markerRead?.roamer)===false)
      && Object.values(result.rows).some(row=>row.pool.includes('resident'));
  }
  function paint(){
    grid.replaceChildren();
    choices.replaceChildren();
    window.MapAtlas.refresh(snapshot);
    if (!snapshot) return;
    const data=snapshot;
    if(data.unavailable){
      $('fog-origin').textContent='';
      feedback.classList.remove('conflict');
      feedback.textContent=data.unavailable;
      return;
    }
    const rows=data.rows, ids=Object.keys(rows);
    if (!rows[focused]) focused=ids[0] || '';
    $('fog-title').textContent='迷雾推算 · '+ids.length+' 格'+(hideSeen.checked?' · 已去重':' · 含重复类型');
    const match=data.template ? '模板 '+data.template+' · ' : '';
    const origin=!data.start?'起点待核':(start.value?'手选起点 ':'推定起点 ')+data.start;
    const byDistance=ids.some(id=>rows[id].distance!=null);
    $('fog-origin').textContent=match+origin+(byDistance?'':' · 暂不按距离筛选');
    $('fog-notice').textContent=data.notices.join('。');
    feedback.classList.toggle('conflict', !data.feasible);
    feedback.textContent=!data.feasible ? data.reason : data.quotaNote ?
      data.quotaNote+(pins.size?' 已假设 '+pins.size+' 格。':'') :
      pins.size ? '按表可同时成立 · 已假设 '+pins.size+' 格' : '仅供推算，不影响路线';
    $('fog-clear').hidden=!pins.size;
    for (const id of ids){
      const row=rows[id], btn=el('button',id+' '+(pins.has(id)?typeName(pins.get(id)):row.onlySeen?'仅重复':data.feasible?row.candidates.length+' 种':'待核'),'btn btn-small');
      btn.type='button';
      btn.setAttribute('aria-pressed',String(id===focused));
      btn.title='查看该格并定位';
      btn.onclick=()=>{focused=id;select({kind:'node',id});paint();};
      grid.append(btn);
    }
    if(!focused) return;
    const row=rows[focused];
    const n=state.map.nodes.find(n=>n.id===focused);
    choices.append(el('b',focused+' · '+typeName(n.type)+(row.distance!=null?' · 距起点 '+row.distance+' 步':'')));
    if(row.merchantHint)choices.append(el('div',row.merchantHint,'tiny muted'));
    if(row.residentNote)choices.append(el('div',row.residentNote,'tiny muted'));
    if(row.onlySeen || (data.quotaNote && row.hiddenRepeats) || (row.merchantHint && hideSeen.checked)) {
      if(row.onlySeen)choices.append(el('div','暂无新类型，符合条件的类型都已出现。','tiny muted'));
      else if(data.quotaNote && row.hiddenRepeats)choices.append(el('div','已隐藏本层出现过的候选。','tiny muted'));
      const all=el('button','查看重复类型','btn btn-small');
      all.type='button';
      all.onclick=()=>{hideSeen.checked=false;update();};
      choices.append(all);
      if(row.onlySeen)return;
    }
    if(data.feasible && row.candidates.length < row.base)
      choices.append(el('div','联合筛选 '+row.candidates.length+' 种','tiny muted'));
    const other=el('div',null,'fog-buttons');
    const options=el('div',null,'fog-buttons');
    for (const t of row.pool) {
      const valid=data.feasible && row.candidates.includes(t);
      const pinned=pins.get(focused)===t;
      const b=el('button',typeName(t),'btn btn-small');
      b.type='button';
      b.dataset.type=t;
      b.classList.toggle('unlikely',data.feasible && !valid);
      b.setAttribute('aria-pressed', String(pinned));
      const rule=data.types[t];
      const ds=[...new Set([...rule.steps,...(rule.online||[])])].sort((a,b)=>a-b);
      const label=[valid?'当前候选':'可点击试验此假设','距起点 '+ds.join('、')+' 步',
        rule.quantity?'整层样本数量 '+rule.quantity.join('–'):'整层数量未列',
        rule.layerPercent!=null?'整层出现率 '+rule.layerPercent+'%（非单格概率）':''].filter(Boolean).join(' / ');
      b.title=label;
      b.onclick=()=>{if(pinned)pins.delete(focused);else pins.set(focused,t);update();};
      (valid || !data.feasible || pinned ? options : other).append(b);
    }
    choices.append(options);
    if (other.childElementCount) {
      const more=el('details');
      more.append(el('summary','已排除 '+other.childElementCount+' 种'),other);
      choices.append(more);
    }
    choices.append(el('div','点击类型试选，再点取消','tiny muted'));
  }
  async function update(){
    const token=++seq;
    snapshot=null;
    paint();
    feedback.textContent='正在核对本层条件…';
    const m=state.map;
    // Match the names visible on the canvas, including points awaiting review.
    const seen=new Set(hideSeen.checked ? m.nodes.filter(n=>n.revealed).map(n=>n.type) : []);
    for(const [id,type] of pins) if(seen.has(type)) pins.delete(id);
    const body={hideSeen:hideSeen.checked,layer:m.layer,difficulty:m.difficulty,zoneId:m.memoryZoneId,
      start:start.value || (m.nodes.some(n=>n.id===m.memoryStart && !isFog(n)) ? m.memoryStart : ''),complete:complete.checked,excluded:[...excluded],pins:Object.fromEntries(pins),
      memoryNodeCount:m.memoryNodeCount,
      nodes:m.nodes.map(({id,type,gridXY,confirmed,source,revealed,existsConfirmed,unknownKind,knowledgeReason,markerRead,manualMarkers})=>
        ({id,type,gridXY,confirmed,source,revealed,existsConfirmed,unknownKind,knowledgeReason,markerRead,manualMarkers})),
      edges:m.edges.map(({from,to,cells,observed,structureStatus,cellsStatus,cellsKnown})=>
        ({from,to,cells,observed,structureStatus,cellsStatus,cellsKnown}))};
    try {
      const response=await fetch('/api/fog',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
      if(token!==seq) return;
      if(!response.ok) throw Error();
      const result=await response.json();
      if(token!==seq) return;
      if(legacyNoRoamers(m,result)){
        // A stale pin also constrained the other cells on the server. Re-solve
        // once without it before showing any candidates.
        const previous=pins.size;
        for(const [id,t] of pins)if(t==='resident')pins.delete(id);
        if(previous!==pins.size)return update();
        const warning='旧版服务未处理流窜标记，请重启规划器以更新整层推算。';
        result.notices.push(warning);
        for(const row of Object.values(result.rows)){
          if(row.candidates?.includes('resident') || row.byDistance?.includes('resident'))
            row.residentNote='本层没有流窜“居民”，已排除居民据点。'+warning;
          if(row.byDistance)row.byDistance=row.byDistance.filter(t=>t!=='resident');
        }
        seen.add('resident');
      }
      // Also handle a running service that still returns unfiltered pools.
      if(seen.size && result.rows) {
        for(const row of Object.values(result.rows)) {
          row.pool=row.pool.filter(t=>!seen.has(t));
          row.base=row.pool.length;
          row.candidates=(row.candidates || []).filter(t=>!seen.has(t));
          row.onlySeen=hideSeen.checked && result.feasible && !row.candidates.length;
        }
      }
      // Clearing the last roaming marker can invalidate a previously valid base.
      for(const [id,type] of pins) {
        if(type==='resident' && result.rows?.[id] && !result.rows[id].pool.includes(type))pins.delete(id);
      }
      snapshot=result;
      paint();
    } catch {
      if(token===seq) {
        feedback.textContent='无法计算，请检查地图数据或刷新服务。';
        window.MapAtlas.refresh({unavailable:feedback.textContent});
      }
    }
  }
  function invalidate(){
    window.MapAtlas.close();
    clearTimeout(timer);
    seq++;
    snapshot=null;
    pins.clear();
    excluded.clear();
    complete.checked=false;
    focused='';
    const m=state.map;
    const id=JSON.stringify([m.memorySession,m.memoryZone,m.layer,m.nodes.map(n=>[n.id,n.gridXY]),m.edges.map(e=>[e.from,e.to])]);
    if(stamp!==id) {
      panel.open=false;
      hideSeen.checked=true;
    }
    const previous=m.manualStart || '';
    stamp=id;
    start.replaceChildren(new Option(m.memoryStart?'自动 · '+m.memoryStart:'自动识别',''));
    const skip=$('fog-skip');
    skip.replaceChildren();
    for(const n of m.nodes){
      if(!isFog(n)) start.add(new Option(n.id+' · '+typeName(n.type),n.id));
      if(n.confirmed && n.revealed && n.type!=='forest_empty') {
        const label=el('label',null,'check');
        const box=el('input');box.type='checkbox';
        box.onchange=()=>{if(box.checked)excluded.add(n.id);else excluded.delete(n.id);update();};
        label.append(box,document.createTextNode(' '+n.id+' '+typeName(n.type)));
        skip.append(label);
      }
    }
    start.value=previous;
    if(start.selectedIndex<0) start.selectedIndex=0;
    $('fog-clear').hidden=true;
    $('fog-origin').textContent='';
    $('fog-notice').textContent='';
    const count=m.nodes.filter(isFog).length;
    panel.hidden=!count;
    $('fog-title').textContent='迷雾推算 · '+count+' 格';
    feedback.textContent='正在核对本层条件…';
    paint();
    if(count) timer=setTimeout(update,140);
  }
  start.onchange=()=>{
    state.map.manualStart=start.value||null;
    saveMap();
    pins.clear();complete.checked=false;update();
  };
  hideSeen.onchange=update;
  complete.onchange=update;
  $('fog-clear').onclick=()=>{pins.clear();update();};
  return {invalidate,
    refreshRoamers(){
      if(panel.hidden || (snapshot?.types && !snapshot.types.resident))return;
      clearTimeout(timer);
      update();
    },
    pinned:id=>pins.get(id),
    toggle(id,t){
      if (!snapshot?.rows?.[id]?.pool.includes(t)) return;
      focused=id;
      if(pins.get(id)===t) pins.delete(id);
      else pins.set(id,t);
      update();
    },
    focus(n){
    if (!n || !isFog(n)) return;
    focused=n.id;
    panel.open=true;
    paint();
  }};
};
