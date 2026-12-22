/* One-step display only. No second search, inventory edits or automatic game reads. */
'use strict';
window.bindNextStep = function ({state, renderMap, setRoutePreview, nodeById, typeName, toast}) {
  const pref = 'blackflow.showNextStep';
  const toggle = document.getElementById('next-step-toggle');
  const panel = document.getElementById('next-step-panel');
  const read = document.getElementById('mem-read');
  let enabled = false, alternate = false, pending = '', failure = '';
  let floating = null, readRevision = null;
  try { enabled = localStorage.getItem(pref) === '1'; } catch { /* private browsing */ }
  toggle.setAttribute('aria-pressed', String(enabled));

  function direction(a, b) {
    const dx = (b.x - a.x) * 1000, dy = (b.y - a.y) * 640;
    if (!Number.isFinite(dx + dy) || (!dx && !dy)) return '';
    const octant = (Math.round(Math.atan2(dy, dx) * 4 / Math.PI) + 8) % 8;
    return ['向右','向右下','向下','向左下','向左','向左上','向上','向右上'][octant];
  }

  // The action target is the tunnel entrance. route.nodes[1] may be its far end.
  function describe(step, from, dest) {
    const fog = step.exploration || step.fog || dest.knowledgeReason === 'game-fog';
    const name = fog ? (dest.unknownKind === 'combat' ? '未知·凶戾' :
      dest.unknownKind === 'event' ? '未知·诡秘' : '未知节点') : step.name || typeName(dest.type);
    const marker = dest.idealSource ? '理想源' : dest.ending4Prelude ? '四结局前置' :
      dest.ending2Entry ? '二结局真入口' : dest.ending2Clue ? '线人与线索' : '';
    const item = step.item || (step.mode === 'item' ? '加工品' : '');
    const revisit = step.kind === 'reenter' || step.mode === 'reenter';
    const toward = direction(from, dest);
    const verb = item ? '用' + item + toward + '跳到' : revisit ? '原地再访' : toward + '步行到';
    const target = verb + (marker || name);
    const facts = [];
    if (step.teleportTo) facts.push('经 ' + dest.id + ' 传送至 ' + step.teleportTo);
    if (Number.isFinite(step.apBefore) && Number.isFinite(step.apAfter)) {
      facts.push('行动力 ' + step.apBefore + ' → ' + step.apAfter);
    }
    if (step.apRefund) facts.push('消耗 ' + step.cost + '，返还 ' + step.apRefund);
    else if (step.cost === 0) facts.push('不耗行动力');
    if (item && step.usesBefore != null && step.usesAfter != null) facts.push(item + ' ' + step.usesBefore + ' → ' + step.usesAfter + ' 次');
    if (step.kind === 'exit') facts.push('从此处离层');
    else if (step.apAfter === 0) facts.push('将触发追猎');
    if (window.NodeMarkers.active(dest, 'roamer')) facts.push('有流窜居民，请核对');
    let note = marker && name !== marker ? name : '';
    if (fog) note = marker ? name + '，具体节点尚未揭开' : '具体节点尚未揭开';
    else if (dest.type === 'combat_elite' && !dest.completed && !revisit) {
      note = '战后留意零件掉落，拿到加工品后重读库存。';
    } else if (dest.type === 'feather_view' && !dest.completed) {
      note = '视野扩大后，重新读取地图。';
    }
    return {target, detail:facts.join('　'), note, icon:fog ? (dest.unknownKind === 'combat' ?
      'unknown_fierce' : 'unknown_sly') : dest.type};
  }

  function paint(root, view) {
    const el = cls => root.querySelector('.step-' + cls);
    el('context').textContent = view.context;
    el('target').textContent = view.target;
    el('detail').textContent = view.detail || '';
    el('note').textContent = view.note || '';
    const icon = el('icon');
    icon.replaceChildren();
    if (view.icon) icon.append(window.MapAtlas.icon(view.icon));
    el('other').hidden = !view.canCompare;
    el('other').textContent = alternate ? '回主推荐' : '看备选';
    el('read').disabled = read.disabled;
    el('read').textContent = read.disabled ? '读取中…' : view.icon ? '走完后重读' : '读取当前局';
  }

  function present(view) {
    if (!panel.hidden) paint(panel, view);
    if (floating && !floating.win.closed) paint(floating.panel, view);
  }

  // Return null for the normal renderer. An empty trip intentionally suppresses
  // stale route overlays while fresh data is being read or the planner is busy.
  function render(route) {
    panel.hidden = !enabled || !!state.exitOverlay;
    if (!enabled) return null;
    if (state.exitOverlay) {
      present({context:'步行最短通路', target:'正在查看完整通路', detail:'返回推荐路线后继续显示下一步。'});
      return null;
    }
    const {map, result, exploreIndex} = state;
    const preview = exploreIndex !== null;
    const source = preview ? '探索方案 ' + (exploreIndex + 1) : alternate ? '不同首步备选' : '主推荐';
    const context = '第 ' + map.layer + ' 层';
    const from = nodeById(map.current);
    const chosen = alternate ? result?.alternative : route;
    const step = chosen?.steps?.[0];
    const dest = step && nodeById(step.nodeId);
    const awaiting = readRevision === state.revision;
    let message = pending || failure;
    if (awaiting) message = read.disabled ? '正在读取当前局…' : '还没有更新位置';
    else if (!message && (!from || !map.currentConfirmed)) message = '请先确认当前位置';
    else if (!message && map.exited) message = '本层已结束，请读取下一层';
    else if (!message && (!dest || result?.blocked || chosen.nodes?.[0] !== map.current)) {
      message = !result ? '等待规划' : '暂无可执行的下一步';
    }
    if (message) {
      const detail = awaiting && !read.disabled ? document.getElementById('mem-note').textContent :
        result?.blocked && !pending ? document.getElementById('blocked').textContent : '';
      present({context:context + ' · 下一步', target:message, detail,
        note:awaiting && !read.disabled ? '请在主窗口核对本次读取。' : ''});
      return {nodes:[], steps:[]};
    }

    const summary = describe(step, from, dest);
    present({...summary, context:[source, context, from.id + ' → ' + dest.id].join('　'),
      canCompare:!preview && !!result.alternative?.steps?.length});
    const leg = !preview && !alternate && result.itinerary?.steps?.[0];
    const stage = leg && leg.nodeId === dest.id ? leg.stage : 'before';
    return {nodes:[from.id, dest.id, step.teleportTo].filter(Boolean),
      steps:[{...step, from:from.id, stage}]};
  }

  function bindActions(root) {
    root.querySelector('.step-other').onclick = () => {
      alternate = !alternate;
      renderMap();
    };
    // Reuse the protected import flow. Partial reads still need manual review.
    root.querySelector('.step-read').onclick = () => read.click();
  }
  bindActions(panel);
  for (const button of [read, document.getElementById('mem-auth')]) {
    button.addEventListener('click', () => {
      if (enabled) readRevision = state.revision;
    }, true);
  }
  new MutationObserver(() => {
    if (enabled) renderMap();
  }).observe(read, {attributes:true, attributeFilter:['disabled']});

  function closeWindow() {
    if (floating && !floating.win.closed) floating.win.close();
    floating = null;
  }
  window.addEventListener('pagehide', closeWindow);
  panel.querySelector('.step-pop').onclick = async () => {
    if (floating && !floating.win.closed) { floating.win.focus(); return; }
    let win;
    try {
      win = await window.documentPictureInPicture?.requestWindow({width:425, height:205});
    } catch { /* Unsupported browsers can use a regular popup. */ }
    win ||= window.open('', '_blank', 'popup,width=425,height=205,resizable=yes');
    if (!win) { toast('浏览器拦截了小窗，可继续在地图下方查看下一步。'); return; }
    if (!enabled) { win.close(); return; }
    const doc = win.document;
    doc.title = '黑流树海 · 下一步';
    doc.documentElement.lang = 'zh-CN';
    doc.body.className = 'step-window';
    // A picture-in-picture document initially has no app styles. Copy this
    // same-origin sheet synchronously so the SVG never fills the whole window.
    const sheet = document.getElementById('next-step-style');
    if (sheet.sheet) {
      const style = doc.createElement('style');
      style.textContent = Array.from(sheet.sheet.cssRules, rule => rule.cssText).join('\n');
      doc.head.append(style);
    } else {
      const link = sheet.cloneNode();
      link.href = sheet.href;
      doc.head.append(link);
    }
    const copy = panel.cloneNode(true);
    copy.hidden = false;
    copy.removeAttribute('id');
    copy.querySelector('.step-pop').remove();
    bindActions(copy);
    doc.body.replaceChildren(copy);
    floating = {win, panel:copy};
    win.addEventListener('pagehide', () => { if (floating?.win === win) floating = null; }, {once:true});
    renderMap();
  };
  toggle.onclick = () => {
    enabled = !enabled;
    alternate = false;
    if (!enabled) closeWindow();
    try { localStorage.setItem(pref, enabled ? '1' : '0'); } catch { /* session only */ }
    toggle.setAttribute('aria-pressed', String(enabled));
    if (enabled && state.exitOverlay) setRoutePreview();
    else renderMap();
  };

  return {render, resetAlternative() { alternate = false; },
    get pending() { return !!pending; },
    setStatus(text, error = '') {
      const changed = pending !== text;
      pending = text;
      failure = error;
      if (enabled && changed && text) renderMap();
    }};
};
