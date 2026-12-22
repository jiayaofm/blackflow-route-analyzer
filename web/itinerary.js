// Overlay and route card share step numbers. The map itself stays fully interactive.
(() => {
  'use strict';
  const tunnelInk = '#89d4ff';
  const tone = (step, alt) => alt ? 'trip-alt' : step.stage === 'after' ? 'trip-after' : 'trip-before';
  const rows = trip => (trip?.steps || []).map((step, i) => ({...step, order:i+1}));
  const different = (main, alt) => rows(alt).filter(s =>
    !main.some(t => t.from === s.from && t.nodeId === s.nodeId && t.teleportTo === s.teleportTo));
  // A tunnel is one action with two visual legs. Reentering while already on
  // its mouth only needs the transfer leg, with its number at the entrance.
  function legs(s) {
    if (!s.teleportTo) return [s];
    const via = {...s,from:s.nodeId,nodeId:s.teleportTo,item:null,transfer:true};
    return s.from === s.nodeId ? [via] : [s,{...via,skipNumber:true}];
  }
  const svg = (parent, tag, attrs, label) => {
    const el = document.createElementNS('http://www.w3.org/2000/svg', tag);
    for (const [k,v] of Object.entries(attrs)) el.setAttribute(k, v);
    if (label != null) el.textContent = label;
    parent.append(el);
    return el;
  };

  // The control point is twice the desired midpoint displacement. Test several
  // bends on the preferred side against node and title bounds before drawing.
  function curve(a, b, jump, blocked) {
    if (!jump) return `M${a.x},${a.y} L${b.x},${b.y}`;
    const dx = b.x-a.x, dy = b.y-a.y;
    const vertical = Math.abs(dx) < Math.abs(dy)*.6;
    const span = Math.hypot(dx,dy);
    const x = (a.x+b.x)/2, y = (a.y+b.y)/2;
    const sign = Math.sign(vertical ? -dy : dx) || 1;
    const margin = vertical ? (sign>0 ? 1000-x : x) : (sign>0 ? 640-y : y);
    const bend = Math.min(Math.max(20, span*(vertical ? .40 : .34)), 202, Math.max(8, margin-28));
    let best, score = Infinity;
    if (!vertical && span>200 && dx<0) {
      // Leave a dense island through the gap between its two upper cells.
      const h=Math.min(bend*1.45,Math.min(a.y,b.y)-16);
      return `M${a.x},${a.y} C${a.x-h*.32},${a.y-h} ${b.x-dx*.34},${b.y-h*.64} ${b.x},${b.y}`;
    }
    for (const scale of [1,1.26,.72,.46]) {
      const h = sign * Math.min(bend*scale, Math.max(8, margin-15));
      const cx = x + (vertical ? 2*h : 0), cy = y + (vertical ? 0 : 2*h);
      let hits = 0;
      for (let i=2;i<23;i++) {
        const t = i/24, u = 1-t;
        if (blocked(u*u*a.x+2*u*t*cx+t*t*b.x, u*u*a.y+2*u*t*cy+t*t*b.y, 3, 3)) hits++;
      }
      if (hits < score) { score = hits; best = `M${a.x},${a.y} Q${cx},${cy} ${b.x},${b.y}`; }
      if (!score) break;
    }
    return best;
  }

  let maskIndex = 0;
  function draw(layer, map, trip) {
    layer.querySelector('.trip-overlay')?.remove();
    const main = rows(trip);
    if (!main.length) return;
    const points = new Map(), boxes = [];
    const group = svg(layer,'g',{class:'trip-overlay','pointer-events':'none','aria-hidden':'true'});
    const maskId = 'trip-cut-'+(++maskIndex);
    const mask = svg(svg(group,'defs',{}),'mask',{id:maskId,maskUnits:'userSpaceOnUse',
      x:0,y:0,width:1000,height:640});
    svg(mask,'rect',{width:1000,height:640,fill:'white'});
    function protect(x,y,w,h) {
      boxes.push({x,y,w,h});
      svg(mask,'rect',{x:x-w,y:y-h,width:w*2,height:h*2,rx:4,fill:'black'});
    }
    for (const n of map.nodes) {
      const x = n.x*1000, y = n.y*640;
      if (!Number.isFinite(x+y)) continue;
      points.set(n.id,{x,y});
      const r = n.unlabeledDot ? 11 : 22;
      boxes.push({x,y,r});
      svg(mask,'circle',{cx:x,cy:y,r,fill:'black'});
      if (!n.unlabeledDot) protect(x,y+33,36,10);
      if (n.ending2Entry || n.ending4Prelude || n.ending2Clue || n.idealSource) {
        const compact = !n.idealSource && map.nodes.some(o => o.y<n.y &&
          (n.y-o.y)*640<110 && Math.abs(o.x-n.x)*1000<75);
        if (!compact) protect(x,Math.max(12,y-51),n.idealSource ? 30 : 47,12);
      }
      if (n.ending2Entry || n.ending2Clue || n.markerRead?.roamer) boxes.push({x:x+20,y:y-19,w:11,h:11});
      if (n.markerRead?.fruit) boxes.push({x:x-20,y:y-19,w:11,h:11});
    }
    const blocked = (x,y,w,h) => x<w+2 || y<h+2 || x>998-w || y>638-h ||
      boxes.some(b => b.r ? Math.hypot(x-b.x,y-b.y) < b.r + Math.max(w,h) :
        Math.abs(x-b.x)<w+b.w && Math.abs(y-b.y)<h+b.h);
    const lines = svg(group,'g',{mask:'url(#'+maskId+')'});
    const labels = svg(group,'g',{});
    const segments = [];
    for (const [steps,alt] of [[different(main,trip.alternative),true],[main,false]]) {
      for (const s of steps.flatMap(legs)) {
        const a = points.get(s.from), b = points.get(s.nodeId);
        if (!a || !b || (a.x===b.x && a.y===b.y)) continue;
        const d = curve(a,b,!!s.item || s.transfer,blocked);
        const part = svg(lines,'g',{class:tone(s,alt),'data-from':s.from,'data-to':s.nodeId});
        svg(part,'path',{class:'trip-under',d});
        const path = svg(part,'path',{class:'trip-line'+(s.item?' trip-jump':''),d});
        if (s.transfer) {
          part.classList.add('trip-transfer');
          part.style.setProperty('--trip-ink',tunnelInk);
          path.style.strokeDasharray='7 6';
        }
        const len = path.getTotalLength();
        // Move the arrow upstream if the name below its destination covers the tip.
        let tip = len*.55;
        for (let at=len-26;at>=22;at-=4) {
          const p = path.getPointAtLength(at);
          if (!blocked(p.x,p.y,3,3)) { tip=at; break; }
        }
        const p = path.getPointAtLength(tip), q = path.getPointAtLength(tip-6);
        const angle = Math.atan2(p.y-q.y,p.x-q.x)*180/Math.PI;
        svg(part,'path',{class:'trip-arrow',d:'M 2 0 L -11 -6 L -8 0 L -11 6 Z',
          transform:`translate(${p.x} ${p.y}) rotate(${angle})`});
        segments.push({s,alt,path,len,b:s.transfer?a:b});
      }
    }

    function badge(x,y,w,cls,text) {
      const g = svg(labels,'g',{class:cls,transform:`translate(${x} ${y})`});
      svg(g,'rect',{x:-w,y:-10,width:w*2,height:20,rx:10});
      svg(g,'text',{'text-anchor':'middle',y:4},text);
      boxes.push({x,y,w:w+2,h:12});
      return g;
    }
    // Give primary step numbers priority over optional long-jump captions.
    segments.reverse();
    for (const {s,alt,b,path,len} of segments) {
      if(s.skipNumber || (alt && main.some(t=>t.nodeId===s.nodeId)))continue;
      const w = s.order>9 ? 11 : 9, cls = tone(s,alt)+' trip-order';
      const text = String(s.order);
      const spots = [[-26,-24],[26,-24],[-32,0],[32,0],[0,-33],[-36,-15],[36,-15],
        [-31,8],[31,8],[-31,-8],[31,-8],[0,53],[-43,29],[43,29]];
      const candidates = spots.map(([dx,dy])=>({x:b.x+dx,y:b.y+dy}));
      for (const t of [.50,.35,.65]) candidates.push(path.getPointAtLength(len*t));
      const pos = candidates.find(p=>!blocked(p.x,p.y,w,10)) ||
        candidates.find(p=>!blocked(p.x,p.y,w-2,7)) || candidates[2];
      badge(pos.x,pos.y,w,cls,text);
    }
    for (const {s,alt,path,len} of segments) {
      if (!s.transfer && (!s.item || len<165 || alt)) continue;
      const caption = s.transfer ? '密道传送' : s.item;
      const width = 8+String(caption).length*6;
      for (const t of [.5,.4,.6,.3,.7]) {
        const p = path.getPointAtLength(len*t);
        if (blocked(p.x,p.y,width,11)) continue;
        const tag = badge(p.x,p.y,width,tone(s,alt)+' trip-caption',caption);
        if(s.transfer) tag.style.setProperty('--trip-ink',tunnelInk);
        break;
      }
    }
  }

  function add(parent, tag, cls, text) {
    const el = document.createElement(tag);
    el.className = cls;
    if (text != null) el.textContent = text;
    parent.append(el);
    return el;
  }
  const roles = {yellow:'黄店',fourth:'四结局前置',entry:'二结局真入口',ideal:'理想源'};
  function stepLine(parent,s,alt) {
    const row = add(parent,'div','trip-step '+tone(s,alt));
    add(row,'span','trip-num',(alt?'备':'')+s.order);
    const dest = add(row,'div','trip-dest');
    add(dest,'strong','',s.name || '未知节点');
    add(dest,'small','',(alt ? s.from+' → ' : '')+
      (s.teleportTo ? '入口 '+s.nodeId+' → 传送至 '+s.teleportTo : s.nodeId));
    const role = Object.hasOwn(roles,s.role) && roles[s.role];
    if (role && role!==s.name) add(dest,'small','trip-role',role);
    if (s.fog) add(dest,'small','trip-fog','迷雾');
    if (s.conceptBonus) add(dest,'small','trip-role','概念体 +'+s.conceptBonus);
    const mode = add(row,'span',s.item?'trip-item':'trip-walk',s.item || (s.teleportTo && s.from===s.nodeId ? '再访' : '步行'));
    if (s.item && Number.isFinite(s.movementWeight)) {
      const cost = add(mode,'small','trip-cost','代价 '+s.movementWeight.toFixed(2));
      if (s.keepReason) cost.title = s.keepReason;
    }
    const ap = add(row,'div','trip-ap');
    add(ap,'span','',s.apAfter+' AP');
    add(ap,'small','',`消耗 ${s.cost}`+(s.apRefund>0?' / 返 '+s.apRefund:''));
  }

  function render(box,trip,map) {
    const main = rows(trip), open = box.querySelector('.trip-main')?.open ?? true;
    box.replaceChildren();
    box.hidden = !main.length;
    if (box.hidden) return;
    const details = add(box,'details','trip-main');
    details.open = open;
    const head = add(details,'summary','trip-head');
    const before = main.some(s=>s.role==='fourth');
    add(head,'b','',before ? '二四连打 · 整段路线' : '二四连打 · 回程');
    add(head,'span','',main.length+' 步 · 余 '+trip.apLeft+' AP');
    if (Number.isFinite(trip.movementWeight)) {
      add(details,'div','trip-total','移动总代价 '+trip.movementWeight.toFixed(2));
    }
    const notes = (trip.notes || []).filter(Boolean);
    const eye = trip.steps.find(s=>s.role==='ideal');
    const branch = main.find(s=>s.role==='branch');
    const other = trip.alternative?.steps.find(s=>s.role==='branch');
    const label = s => {
      const a = map.nodes.find(n=>n.id===s.from), b = map.nodes.find(n=>n.id===s.nodeId);
      if (!a || !b) return s.nodeId;
      const dx=b.x-a.x, dy=b.y-a.y;
      return (Math.abs(dx)>Math.abs(dy) ? (dx<0?'左 ':'右 ') : (dy<0?'上 ':'下 '))+s.nodeId;
    };
    if (branch && other) {
      const next = main[branch.order];
      add(details,'div','trip-reminder',label(branch)+' 或 '+label(other)+'，只选一格。'+
        (next?.item===trip.alternative.steps[branch.order]?.item && next?.item ?
          '留一次'+next.item+'斜跳拿契。' : '按所选分支拿契。'));
    }
    if (eye) add(details,'div','trip-reminder',(eye.item ? '用'+eye.item : '步行')+'到 '+eye.nodeId+
      '，首次清除理想源返还 '+eye.apRefund+' AP。');
    let stage;
    for (const s of main) {
      if (s.stage!==stage) {
        stage = s.stage;
        add(details,'div','trip-phase '+tone(s,false),stage==='after'?'拿契后':'拿契前');
      }
      stepLine(details,s,false);
      if (s.role==='yellow' && !notes.some(n=>/黄店|秘境行商/.test(n) && /重读|重新读取/.test(n)))
        add(details,'div','trip-reminder','黄店买完后点「读取当前局」，按新库存重算。');
    }
    const alt = different(main,trip.alternative);
    if (alt.length) {
      const panel = add(details,'div','trip-option trip-alt');
      add(panel,'div','trip-phase','备选 · 仅列不同路段 · 余 '+trip.alternative.apLeft+' AP');
      if (Number.isFinite(trip.alternative.movementWeight)) {
        add(panel,'div','trip-total','备选全程代价 '+trip.alternative.movementWeight.toFixed(2));
      }
      for (const s of alt) stepLine(panel,s,true);
    }
    for (const note of notes) add(details,'div','trip-note',note);
  }
  window.Itinerary = {draw,render};
})();
