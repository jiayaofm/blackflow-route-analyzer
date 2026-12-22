/* Map and inspector use the same symbols. Unknown points never get a hidden type. */
window.MapAtlas=(()=>{
  const $=id=>document.getElementById(id), ns='http://www.w3.org/2000/svg';
  const markers=window.NodeMarkers;
  const paths={
    roamer:'M4 7l8 4 4-5 4 5 8-4-2 11-10 10L6 18zM9 15l4 2m10-2-4 2M14 22h4',
    fruit:'M6 14h20q-1-7-10-7T6 14ZM9 15q0 9 7 13 7-4 7-13M16 7Q16 2 23 2',
    unknown_sly:'M13 24c-7-2-9-10-4-16 5-6 16-4 16 4 0 7-9 5-8 10 M8 18c-1-6 3-11 8-9 5 2 2 6 0 6-5 1-5 4-3 9 M18 26h.1 M23 23l4-4 M5 7l-2-2',
    unknown_fierce:'M16 5v10M13 11C9 5 3 15 5 24c1 5 8-1 8-4zM19 11c4-6 10 4 8 13-1 5-8-1-8-4zM9 19l7-5 7 5',
    combat_normal:'M10 26L26 5l-7 3L7 22M4 19l9 9M5 27l4-4M24 23l-4-4M27 17l-9 11M11 14L5 5l7 3 3 4M23 23l4 4',
    combat_elite:'M15 4l-5 10 4 2-2 11L24 12l-6-1 2-7zM6 9L3 17l5 7M26 6l3 8-3 7',
    random_event:'M3 23h8l7-14h10m-4-4 4 4-4 4M3 9h7l3 5 M17 19l2 4h9m-4-4 4 4-4 4',
    wish_granted:'M16 3l2 8 9 3-9 3-2 9-3-9-8-3 8-3zM25 21v7m-3-3h6M5 4v5M3 6h5',
    shop_green:'M16 16C6 18 7 3 16 4c8 1 4 10 0 12C19 6 33 14 26 21c-5 5-9 0-10-5 9 6-2 17-7 9-5-7 3-9 7-9Z',
    shop_yellow:'M4 12l4-7h16l4 7q-2 7-8 2-4 5-8 0-6 5-8-2zM7 17v10h18V17M13 26v-6h6v6',
    dangerous_path:'M4 25l9-17v10l13-11-9 18v-9z',
    dangerous_end:'M6 27V14a10 10 0 0 1 20 0v13M11 27V15a5 5 0 0 1 10 0v12M3 27h8m10 0h8M16 21l-2 7',
    safe_corner:'M4 16L16 5l12 11M8 15v11h16V15M14 25v-7h4v7',
    emergency_help:'M12 4h8v8h8v8h-8v8h-8v-8H4v-8h8z',
    feather_view:'M5 27L22 10M8 24Q6 6 27 4l-1 10-7 2 4 2-6 5z',
    expedition:'M4 26L16 16 4 6m12 20 12-10L16 6',
    winding_path:'M10 4a6 12 0 1 0 0 24M22 4a6 12 0 1 1 0 24M8 16h16m-5-5 5 5-5 5',
    lose_and_gain:'M16 4v22M6 10h20M7 10L2 21h10L7 10m18 0-5 11h10l-5-11M10 27h12',
    resident:'M5 25V12l5 5 6-12 6 12 5-5v13zM14 25v-4h4v4',
    boss_exit:'M5 6l7 5h8l7-5-3 12-8 10-8-10zM11 16l3 2m7-2-3 2',
    ideal_source:'M16 3L29 16 16 29 3 16zM16 10l6 6-6 6-6-6z',
    destiny_point:'M16 3v5M16 24v5M3 16h5M24 16h5M10 6a12 12 0 1 0 12 0M9 23l4-10 10-4-4 10zM13 13l6 6',
    forest_empty:'M11 16a5 5 0 1 0 10 0 5 5 0 1 0-10 0'
  };
  const tone=t=>({roamer:'#ffac83',fruit:'#b7ed76',winding_path:'#89d4ff',combat_normal:'#dcb4ff',combat_elite:'#ff878f',unknown_fierce:'#ed9ace',unknown_sly:'#69f1eb',shop_yellow:'#ffcf67',dangerous_end:'#a4e283',dangerous_path:'#c4e693',wish_granted:'#97dcff',boss_exit:'#ff899d',resident:'#ffab81'}[t]||'#5fe8cf');
  function icon(t){
    const svg=document.createElementNS(ns,'svg'), p=document.createElementNS(ns,'path');
    svg.setAttribute('viewBox','0 0 32 32');svg.setAttribute('class','atlas-symbol');
    svg.setAttribute('aria-hidden','true');svg.style.color=tone(t);
    p.setAttribute('d', paths[t]||paths.ideal_source);
    svg.append(p);return svg;
  }
  function decorate(g,n,cx,cy){
    const t=n.revealed?n.type:n.unknownKind==='combat'?'unknown_fierce':'unknown_sly';
    if(!paths[t] && n.revealed)return;
    const svg=icon(t);
    for(const [attr,v] of Object.entries({x:cx-16,y:cy-16,width:32,height:32}))svg.setAttribute(attr,v);
    g.style.setProperty('--aura',tone(t));
    g.classList.add('atlas-point');g.append(svg);
  }
  // Seeded, low-resolution cloud field, drawn once and scaled by CSS.
  function sky(){
    const canvas=$('atlas-sky'),w=720,h=480;
    canvas.width=w;canvas.height=h;
    const c=canvas.getContext('2d');if(!c)return;
    let seed=30853;
    const rand=()=>((seed=Math.imul(seed,1664525)+1013904223>>>0)/4294967296);
    const noise=Float32Array.from({length:65536},rand);
    const sample=(x,y)=>noise[((y&255)<<8)+(x&255)];
    function field(x,y){
      const a=Math.floor(x),b=Math.floor(y);
      let u=x-a,v=y-b;u=u*u*(3-2*u);v=v*v*(3-2*v);
      return (sample(a,b)*(1-u)+sample(a+1,b)*u)*(1-v)+(sample(a,b+1)*(1-u)+sample(a+1,b+1)*u)*v;
    }
    const im=c.createImageData(w,h);
    for(let y=0,i=0;y<h;y++)for(let x=0;x<w;x++,i+=4){
      const u=x/w,v=y/h;
      let a=0;
      for(let j=1;j<128;j*=2)a+=field(u*j*4,v*j*3)/Math.pow(j,.72);
      const veil=Math.exp(-7*Math.pow(v-.51+.21*Math.sin(5*u+.5),2)-2*(u-.55)**2);
      const mist=Math.max(0,a-.65)*veil*49, p=field(u*4+38,v*3);
      im.data[i]=4+mist*(.15+p*.58);im.data[i+1]=12+mist*(1.5-p);im.data[i+2]=15+mist*(.74+.32*p);im.data[i+3]=255;
    }
    c.putImageData(im,0,0);
    for(let i=0;i<1250;i++){
      c.fillStyle='rgba(192,236,220,'+(rand()**3*.55)+')';
      const r=rand()**5*.95+.23;
      c.beginPath();c.arc(rand()*w,rand()*h,r,0,Math.PI*2);c.fill();
    }
  }
  const el=(tag,cls,text)=>{
    const e=document.createElement(tag);if(cls)e.className=cls;
    if(text!=null)e.textContent=text;return e;
  };
  // Small, original landscape vignettes for the event index.
  const scenes={
    '沉寂之屋':'M24 45V25L44 9l21 16v20H49V31H38v14z M54 15V9h5v10',
    '思乡心切':'M35 46l3-15 6-5q-7-6-2-14l4-4 8 5q5 9-2 13l8 6 6 14zM23 17l4-2 4 2 5-3',
    '桑尼的邀请':'M37 42V12h4v16h16v-3h4v17h-4v-9H41v9z M40 15h18v4H40z M44 19h2v10h-2z M51 19h2v10h-2z',
    '敲动杠杆':'M30 41l6-11h22l6 11zM44 31l12-20 3 2-12 20zM54 11a5 5 0 1 0 10 0 5 5 0 1 0-10 0',
    '色味不同源':'M44 42Q24 40 20 19q19 1 24 18Q35 18 46 6q10 17 3 29Q59 14 76 19 68 44 44 42'
  };
  function art(name,index){
    const c=el('canvas','atlas-art');c.width=240;c.height=122;c.setAttribute('aria-hidden','true');
    const ctx=c.getContext('2d');if(!ctx)return c;
    let seed=0;for(const ch of name)seed=(seed*19+ch.charCodeAt(0))>>>0;
    const rand=()=>((seed=Math.imul(1664525,seed)+1013904223>>>0)/4294967296);
    const hue=[188,28,267,91,335,210,159][index%7];
    const col=(l,s=36)=>'hsl('+hue+' '+s+'% '+l+'%)';
    ctx.scale(2.4,2.4);
    let grad=ctx.createLinearGradient(0,0,0,48);
    grad.addColorStop(0,col(10));grad.addColorStop(.65,col(70));grad.addColorStop(1,col(22));
    ctx.fillStyle=grad;ctx.fillRect(0,0,100,52);
    ctx.fillStyle='#ffefc694';ctx.beginPath();ctx.arc(25+rand()*50,18,10,0,Math.PI*2);ctx.fill();
    for(let l=0;l<3;l++){
      ctx.beginPath();ctx.moveTo(0,52);
      for(let x=0;x<=100;x+=2)ctx.lineTo(x,18+l*9+Math.sin(x/13+l)*4+rand()*5);
      ctx.lineTo(100,52);ctx.fillStyle=col(34-l*12);ctx.fill();
    }
    ctx.fillStyle=col(7);ctx.strokeStyle=col(83);ctx.lineWidth=.32;
    const shape=new Path2D(scenes[name]||['M37 43l10-32 5 24 15-14-7 22z','M31 41l12-18v-9l9-8 9 8v9l11 18z','M24 29l24-16 28 16H55v12H44V29z'][seed%3]);
    ctx.fill(shape);ctx.stroke(shape);
    for(let i=0;i<36;i++){
      const x=i%2?rand()*25:100-rand()*25,y=rand()*28+5;
      ctx.beginPath();ctx.moveTo(x,y);ctx.lineTo(x-5,47);ctx.lineTo(x+4,47);ctx.fill();
    }
    for(let i=0;i<1100;i++){ctx.fillStyle=rand()<.55?'#ffffff1a':'#00000020';ctx.fillRect(rand()*100,rand()*51,.6,.6)}
    return c;
  }

  let state,fog,typeName,entry,remove,saveMarkers,stats,info,card,active=null,timer,leave,failed=false,sticky=false;
  const point=id=>state.map.nodes.find(n=>n.id===id);
  const target=id=>[...$('layer-nodes').children].find(g=>g.dataset.id===id);
  const enabled=id=>$(id).getAttribute('aria-pressed')==='true';
  function close(){
    clearTimeout(timer);clearTimeout(leave);active=null;sticky=false;
    if(card)card.hidden=true;
  }
  function place(){
    const g=target(active);if(!g||card.hidden)return;
    const dot=g.querySelector('.node-dot').getBoundingClientRect();
    const marks=Array.from(g.querySelectorAll('.atlas-badge'),b=>b.getBoundingClientRect());
    const rect={top:dot.top,left:Math.min(dot.left,...marks.map(b=>b.left)),
      right:Math.max(dot.right,...marks.map(b=>b.right))};
    const w=innerWidth,h=innerHeight,leftRoom=rect.left-36,rightRoom=w-rect.right-36;
    const left=leftRoom>=Math.min(510,rightRoom);
    const width=Math.min(715,Math.max(360,left?leftRoom:rightRoom),w-24);
    card.style.width=width+'px';
    card.style.left=Math.max(12,Math.min(w-width-12,left?rect.left-width-21:rect.right+21))+'px';
    card.style.top=Math.max(12,Math.min(h-card.offsetHeight-12,rect.top-card.offsetHeight*.41))+'px';
  }
  function markerControls(box,n){
    box.replaceChildren();
    for(const key of markers.keys){
      const on=markers.active(n,key), manual=typeof n.manualMarkers?.[key]==='boolean';
      const read=n.markerRead?.[key];
      const source=manual?(on?'手动添加':'手动取消'):read===true?'读取到标记':read===false?'读取无标记':'未读取';
      const action=manual?'撤销':on?'取消':'添加';
      const b=el('button','marker-choice');
      b.type='button';b.dataset.marker=key;b.setAttribute('aria-pressed',String(on));
      b.title=markers.names[key]+' · '+source+' · 点击'+action;
      b.append(icon(key),el('b','',markers.names[key]),el('span','',source+' · '+action),
        el('i','',on?'✓':manual?'↶':'+'));
      b.onclick=()=>{
        if(point(n.id)!==n)return;
        const fromCard=card.contains(b);
        if(fromCard)sticky=true;
        markers.toggle(n,key);
        saveMarkers();
        if(key==='roamer')fog.refreshRoamers();
        if(active===n.id)render();
        const parent=fromCard?card:$('node-markers');
        parent.querySelector('[data-marker='+key+']')?.focus({preventScroll:true});
      };
      box.append(b);
    }
  }
  function svgPart(tag,attrs){
    const part=document.createElementNS(ns,tag);
    for(const [attr,value] of Object.entries(attrs))part.setAttribute(attr,value);
    return part;
  }
  function drawDomain(layer,m,affected){
    const d=m.idealDomain, panel=$('domain-advice');
    panel.replaceChildren();
    if(d?.fromMemory){
      const source=m.nodes.find(n=>n.id===d.sourceNode && n.idealSource);
      panel.append(el('strong','','实托邦 '+d.name+' · '+(source?'理想源 '+source.id:'源待核')+
        (d.areaKnown?' · 影响 '+affected.size+' 格':' · 范围待核')));
      if(d.policy)panel.append(el('div','',d.policy+' · '+(window.RunState.immune(m) ?
        '文明开化强化已免疫此方针' : d.policyEffect+
        (m.layer>=4?'。四层起不额外扣风险分。':'。方针效果未计入评分。'))));
    }
    for(const n of m.nodes)if(n.ending2Clue && !n.completed){
      panel.append(el('div','clue-line',n.id+' · 不期而遇有二结局前置「线人与线索」'));
    }
    panel.hidden=!panel.childElementCount;
    if(!d?.fromMemory || !affected.size)return;
    // Fill actual grid cells and outline their union, including gaps and islands.
    // Position by the displayed centres so a flipped map keeps the same members.
    const grid=m.nodes.filter(n=>n.gridXY?.length===2);
    if(!grid.length)return;
    const span=i=>Math.max(...grid.map(n=>n.gridXY[i]))-Math.min(...grid.map(n=>n.gridXY[i]));
    const step=Math.min(820/Math.max(1,span(0)),480/Math.max(1,span(1)));
    const cells=grid.filter(n=>affected.has(n.id)).map(n=>({id:n.id,x:n.x*1000,y:n.y*640}));
    const group=svgPart('g',{class:'memory-domain','pointer-events':'none'});
    let border='';
    for(const {x,y,id} of cells){
      group.append(svgPart('rect',{x:x-step/2,y:y-step/2,width:step,height:step,'data-cell':id}));
      for(const [dx,dy] of [[-1,0],[1,0],[0,1],[0,-1]]){
        if(cells.some(c=>Math.abs(c.x-x-dx*step)<1 && Math.abs(c.y-y-dy*step)<1))continue;
        border+='M'+(x+(dx-dy)*step/2)+' '+(y+(dy+dx)*step/2)+'l'+(dy*step)+' '+(-dx*step);
      }
    }
    group.append(svgPart('path',{d:border}));
    layer.append(group);
  }
  function fieldLabel(g,n,x,y,nodes){
    const text=n.ending2Entry?'二结局真入口':n.ending4Prelude?'四结局前置':
      n.ending2Clue?'二结局前置':n.idealSource?'理想源':'';
    if(!text)return;
    const compact=(n.ending2Entry || n.ending4Prelude || n.ending2Clue) &&
      nodes?.some(other=>other!==n && Math.abs(other.x-n.x)*1000<75 &&
        other.y<n.y && (n.y-other.y)*640<110);
    if(compact)g.querySelector('.node-name')?.setAttribute('display','none');
    const w=compact?68:n.ending2Entry?94:n.ending4Prelude || n.ending2Clue?84:58;
    const tag=svgPart('g',{class:'field-label-tag '+(n.ending2Entry?'entry':n.ending4Prelude?'fourth':n.ending2Clue?'clue':'eye'),
      transform:'translate('+x+' '+(compact?y+35:Math.max(12,y-51))+')','pointer-events':'none'});
    const label=svgPart('text',{'text-anchor':'middle',y:4});
    if(compact)label.style.fontSize='10px';
    label.textContent=text;
    tag.append(svgPart('rect',{x:-w/2,y:-11,width:w,height:22,rx:6}),label);
    g.append(tag);
    if (n.ending2Entry || n.ending2Clue) {
      const dx=markers.active(n,'roamer')?36:20;
      const star=svgPart('g',{class:'ending-star',transform:'translate('+(x+dx)+' '+(y-19)+')','pointer-events':'none'});
      star.append(svgPart('circle',{r:9}),svgPart('path',{d:'M0 -7 L1.8 -2 6.5 0 1.8 2 0 7 -1.8 2 -6.5 0 -1.8 -2Z'}));
      g.append(star);
    }
    g.setAttribute('aria-label',g.getAttribute('aria-label')+' · '+text);
  }
  function badges(group,n,x,y){
    for(const key of markers.keys){
      if(!markers.active(n,key))continue;
      const badge=document.createElementNS(ns,'g');
      badge.classList.add('atlas-badge');
      badge.dataset.marker=key;
      badge.style.color=tone(key);
      const dx=key==='roamer'?19:-19;
      badge.setAttribute('transform','translate('+(x+dx)+' '+(y-19)+')');
      const dot=document.createElementNS(ns,'circle');
      dot.setAttribute('r','11.5');
      if(typeof n.manualMarkers?.[key]==='boolean')dot.setAttribute('stroke-dasharray','3 2');
      const symbol=icon(key);
      for(const [attr,v] of Object.entries({x:-9,y:-9,width:18,height:18}))symbol.setAttribute(attr,v);
      badge.append(dot,symbol);group.append(badge);
      group.setAttribute('aria-label',group.getAttribute('aria-label')+' · '+markers.names[key]);
      const title=group.querySelector('title');
      if(title)title.textContent+=' · '+markers.names[key];
    }
  }
  function render(){
    if(!active)return;
    const n=point(active);if(!n){close();return;}
    const m=state.map,row=info?.rows?.[active],hidden=!n.revealed;
    const layer=m.memoryZoneId==='zone_4_1'?'4R':String(m.layer);
    const table=(!m.memoryZoneId || ['zone_'+m.layer,'zone_4_1'].includes(m.memoryZoneId)) && stats?.layers[layer];
    const dist=row?.distance;
    $('atlas-meta').textContent='第 '+m.layer+' 层  /  '+n.id+(dist!=null?'  /  '+dist+' 步':'');
    $('atlas-name').textContent=hidden?(n.unknownKind==='event'?'未知的诡秘':n.unknownKind==='combat'?'未知的凶戾':'未知节点'):typeName(n.type);
    $('atlas-remove').textContent='删除节点';
    const body=$('atlas-body');body.replaceChildren();
    const note=t=>body.append(el('p','atlas-note',t));
    const section=t=>body.append(el('h3','',t));
    const options=hidden?[...(row?.candidates||[])]:[n.type];
    if(dist!=null&&table){
      const rate=t=>table.steps[t]?.[1]?.[dist]/table.steps[t]?.[0] || 0;
      options.sort((a,b)=>rate(b)-rate(a));
    }
    const marks=el('div','atlas-marks');
    markerControls(marks,n);
    body.append(marks);
    if(n.ending2Clue)note('二结局前置 · 线人与线索。进入后仍需完成事件选择。');
    if(n.ending2Entry)note('二结局真入口 · 已读到「谜题与谜底」角标。');
    if(n.ending4Prelude)note('四结局前置 · 持有谒日之祈，熄日余径上唯一已显示的命运所指。拿到祭日之契后请重新读取。');
    const d=m.idealDomain;
    if(n.idealSource)note('理想源 · 清除后实托邦消散。'+window.RunState.benefit(m));
    if(d?.fromMemory && n.idealDomain){
      note('实托邦内 · '+d.name+' · '+d.effect);
      if(d.policy)note(d.policy+' · '+(window.RunState.immune(m) ? '文明开化强化已免疫此方针' : d.policyEffect));
    }
    if(markers.active(n,'roamer'))note('流窜“居民”在此，可能拦路。移动后请重新读取位置。');
    if(!hidden && n.type==='winding_path'){
      const hint=target(active)?.dataset.tunnelHint;
      note(hint || '密道配对待核，暂不按传送规划。');
    } else if(!hidden&&!n.ending4Prelude&&!n.ending2Entry&&entry(n.type)?.desc)note(entry(n.type).desc);
    if(hidden&&!row)note(info?.unavailable || (info?'此格尚未确认是迷雾节点。':'正在计算候选…'));
    if(hidden&&row&&!info.feasible)note(info.reason);
    if(hidden&&row&&info.quotaNote)note(info.quotaNote);
    if(hidden&&row?.merchantHint)note(row.merchantHint);
    if(hidden&&row?.residentNote)note(row.residentNote);
    if(hidden&&(row?.onlySeen || (info?.quotaNote && row?.hiddenRepeats) || (row?.merchantHint&&!options.includes('shop_green')))){
      if(row.onlySeen)note('符合条件的类型均已在本层出现。');
      else if(info.quotaNote && row.hiddenRepeats)note('已隐藏本层出现过的候选。');
      const btn=el('button','','查看重复类型');btn.onclick=()=>{sticky=true;$('fog-hide-seen').click()};body.append(btn);
    }
    if(options.includes('random_event')&&table){
      section(hidden?'若为不期而遇，可能的事件':'本层不期而遇');
      const reel=el('div','atlas-reel');
      table.events.forEach(([name,rate,repeat],i)=>{
        const tile=el('div','atlas-event');
        tile.append(art(name,i),el('span','',name),el('b','',rate==null?'样本不足':rate.toFixed(1)+'%'));
        tile.title=name+(repeat?' · 可重复':'');reel.append(tile);
      });
      reel.tabIndex=0;reel.setAttribute('aria-label','本层事件占比，左右滚动查看更多');
      body.append(reel);
      const tools=el('div','atlas-tools');
      tools.append(el('span','','事件样本 '+table.n+' 次 · 更新时间未记录'));
      for(const [dir,label] of [[-1,'‹'],[1,'›']]){
        const b=el('button','',label);b.setAttribute('aria-label',dir<0?'上一组事件':'下一组事件');
        b.onclick=()=>reel.scrollBy({left:dir*reel.clientWidth,behavior:'smooth'});tools.append(b);
      }
      body.append(tools);
    }
    if(options.length && hidden){
      section('可能的节点 · '+options.length+' 种');
      const list=el('div','atlas-types');
      for(const t of options){
        const item=el('button','atlas-type'), stat=table?.steps[t];
        item.setAttribute('aria-pressed',String(fog.pinned(active)===t));item.dataset.type=t;
        item.append(icon(t),el('span','',typeName(t)));
        const count=stat?.[1]?.[dist];
        if(dist!=null&&stat&&count!=null){
          item.append(el('b','',(100*count/stat[0]).toFixed(1)+'%'));
          item.title=dist+' 步出现 '+count+' 次 / 本层该类型 '+stat[0]+' 次';
        }else item.title=entry(t)?.desc||typeName(t);
        item.onclick=()=>{sticky=true;fog.toggle(active,t)};list.append(item);
      }
      body.append(list);
      note(dist==null?'步数待核，暂不显示频率。点击候选试选，再点撤销。':'百分比为本层该类型出现在此步数的频率，不能当作单格概率。点击试选，再点撤销。');
    }
    if(fog.pinned(active)){
      const btn=el('button','','撤销本格假设');btn.onclick=()=>{sticky=true;fog.toggle(active,fog.pinned(active))};body.append(btn);
    }
    if(failed)note('统计资料未加载，候选推算仍可使用。');
    if(table&&(dist!=null||options.includes('random_event'))){
      const foot=el('footer'),link=el('a','','路标档案馆 ↗');
      link.href=stats.source;link.target='_blank';link.rel='noopener noreferrer';
      foot.append(link,el('span','',dist!=null?'步数统计更新于 '+stats.distanceUpdated.slice(0,10):'按本层事件样本统计'));body.append(foot);
    }
    card.hidden=false;place();
  }
  function show(id,pin){
    const n=point(id);if(!n||state.mode!=='select'||state.dragging)return;
    clearTimeout(leave);clearTimeout(timer);sticky=pin;active=id;render();
  }
  function bind(s,f,tn,te,del,onMarkers){
    saveMarkers=onMarkers;
    state=s;fog=f;typeName=tn;entry=te;remove=del;card=$('atlas-card');
    const map=$('map');
    document.body.classList.add('atlas-mode');
    sky();
    fetch('/atlas-stats.json?v=20261214a').then(r=>r.json()).then(d=>{stats=d;render()}).catch(()=>{failed=true;render()});
    for(const [id,cls] of [['atlas-style','atlas-mode'],['atlas-wide','atlas-wide'],['atlas-hover',null]]){
      $(id).onclick=()=>{
        close();const on=!enabled(id);
        $(id).setAttribute('aria-pressed',String(on));
        if(cls)document.body.classList.toggle(cls,on);
        if(id==='atlas-wide')$(id).textContent=on?'退出专注':'专注地图';
      };
    }
    $('atlas-close').onclick=close;
    card.addEventListener('keydown',e=>{
      if(e.key==='Backspace'||e.key==='Delete')e.stopPropagation();
    });
    $('atlas-remove').onclick=()=>{
      if(!active)return;
      if($('atlas-remove').textContent!=='确认删除'){sticky=true;$('atlas-remove').textContent='确认删除';return;}
      const id=active;close();remove(id);
    };
    const nodeAt=e=>e.target.closest('[data-kind=node]')?.dataset.id;
    map.addEventListener('pointerover',e=>{
      if(e.pointerType!=='mouse'||!enabled('atlas-hover')||e.buttons||sticky)return;
      const id=nodeAt(e);if(!id)return;
      clearTimeout(timer);clearTimeout(leave);
      timer=setTimeout(()=>show(id,false),300);
    });
    const deferClose=()=>{clearTimeout(timer);clearTimeout(leave);if(!sticky)leave=setTimeout(close,330)};
    map.addEventListener('pointerout',e=>{if(nodeAt(e))deferClose()});
    card.addEventListener('pointerenter',()=>clearTimeout(leave));
    card.addEventListener('pointerleave',deferClose);
    document.addEventListener('pointerdown',e=>{if(!card.contains(e.target))close()},true);
    map.addEventListener('pointerup',e=>{
      const d=state.dragging;
      if(!d||d.moved||e.button!==0||d.pointer!==e.pointerId)return;
      const id=d.id;
      if(e.pointerType!=='mouse'||!enabled('atlas-hover'))requestAnimationFrame(()=>show(id,true));
      else {
        clearTimeout(timer);
        timer=setTimeout(()=>{if(target(id)?.matches(':hover'))show(id,false)},200);
      }
    },true);
    map.addEventListener('keydown',e=>{
      const id=nodeAt(e);
      if(id&&(e.key==='Enter'||e.key===' ')){e.preventDefault();show(id,true);$('atlas-close').focus()}
    });
    document.addEventListener('keydown',e=>{
      if(e.key!=='Escape')return;
      if(active){e.stopImmediatePropagation();const g=target(active);close();g?.focus()}
      else if(enabled('atlas-wide')&&!document.querySelector('dialog[open]')){e.stopImmediatePropagation();$('atlas-wide').click()}
    },true);
    window.addEventListener('resize',place);
    window.addEventListener('scroll',place,{passive:true});
  }
  return {icon,decorate,badges,drawDomain,fieldLabel,markerControls,bind,close,refresh(value){info=value;render()}};
})();
