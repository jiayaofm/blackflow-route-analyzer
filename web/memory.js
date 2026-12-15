/* Local-only current-run preview. Keep the last successful sample separate from edits. */
(function () {
  'use strict';
  const $ = (sel) => document.querySelector(sel);
  const errors = {
    'game-not-running': '未找到明日方舟 PC 客户端。',
    'access-denied': '游戏需要更高权限。可单次授权只读采集，网页服务不会提权。',
    'unsupported-build': '客户端已更新，请先核对读取版本。',
    'wrong-theme': '当前主题不是黑流树海。',
    'expected-CurrentData': '请进入黑流树海地图再试。',
    'cancelled': '已取消本次授权。', 'busy': '已有读取任务正在进行。',
    'changed-retry': '局面正在变化，请停在地图后再读一次。',
    'timeout': '本次读取超时。', 'helper-failed': '采集子进程没有返回结果。',
  };
  function element(tag, text, cls) {
    const el = document.createElement(tag);
    if (text != null) el.textContent = text;
    if (cls) el.className = cls;
    return el;
  }
  function balance(snap) {
    const value = snap.originium;
    return Number.isInteger(value) && value >= 0 && value <= 999 ? value : null;
  }
  function changes(old, snap) {
    if (!old || !snap.session || old.session !== snap.session) return '';
    const rows = [];
    const priorCash = balance(old), cash = balance(snap);
    if (priorCash !== null && priorCash !== cash) {
      rows.push('源石锭 ' + priorCash + ' → ' + (cash ?? '未读到'));
    }
    if (old.map && snap.map && old.map.zone === snap.map.zone) {
      const outline=m=>m.idealDomain?.fromMemory ?
        [m.idealDomain.sourceNode,...m.idealDomain.affected].join('/'):'';
      if(outline(old.map)!==outline(snap.map))rows.push(snap.map.idealDomain ?
        '实托邦范围已更新':'本次未读到活动实托邦');
      const clue=m=>m.nodes.filter(n=>n.ending2Clue).map(n=>n.id).sort().join('、');
      if(clue(old.map)!==clue(snap.map))rows.push('二结局前置 '+(clue(snap.map)||'本次未读到'));
      for (const [key, title] of [['fourth','四结局前置'], ['entry','二结局真入口']]) {
        if (old.map.endingMarks?.[key] !== snap.map.endingMarks?.[key])
          rows.push(title+' '+(snap.map.endingMarks?.[key] || '本次未定位'));
      }
      for(const [key,label] of Object.entries(window.NodeMarkers.names)) {
        const positions=m=>m.nodes.filter(n=>n.markerRead?.[key]===true).map(n=>n.id).sort().join('、');
        const from=positions(old.map), to=positions(snap.map);
        if(from!==to) {
          const describe=(m,ids)=>ids || (m.nodes.every(n=>typeof n.markerRead?.[key]==='boolean')?'无':'待核');
          rows.push(label+' '+describe(old.map,from)+' → '+describe(snap.map,to));
        }
      }
      if (old.map.current !== snap.map.current) rows.push('位置 ' + old.map.current + ' → ' + snap.map.current);
      if (old.map.ap !== snap.map.ap) rows.push('AP ' + old.map.ap + ' → ' + snap.map.ap);
    }
    for (const k of ['goods', 'relics']) {
      if (!old[k] || !snap[k]) continue;
      const before = new Map(old[k].map(r => [r.key + '/' + r.id, r]));
      for (const item of snap[k]) {
        const key = item.key + '/' + item.id;
        const prior = before.get(key);
        const name = item.name || item.id;
        if (!prior) rows.push('新增 ' + name);
        else for (const [field, label] of Object.entries({ layer: '层数', count: '数量', used: '使用', equipped: '装载', value: '数值', remainingUses: '剩余次数' })) {
          if (item[field] !== prior[field]) rows.push(name + ' ' + label + ' ' + prior[field] + ' → ' + item[field]);
        }
        before.delete(key);
      }
      for (const r of before.values()) rows.push('移除 ' + (r.name || r.id));
    }
    return rows.join('、');
  }
  function list(box, title, items, line) {
    if (!items) return;
    const view = element('details');
    view.append(element('summary', title + ' · ' + items.length));
    const body = element('div', null, 'mem-list');
    for (const r of items) {
      const row = window.ItemBook.detail(r, line(r));
      row.title = r.id + ' / ' + r.key;
      body.append(row);
    }
    view.append(body);
    box.append(view);
  }
  function moveForms(box, goods) {
    const groups = new Map();
    for (const g of goods || []) {
      if (g.kind !== 'move') continue;
      if (!groups.has(g.id)) groups.set(g.id, []);
      groups.get(g.id).push(g);
    }
    const forms = [];
    for (const [id, rows] of groups) {
      const {rule, name = id} = rows[0];
      const valid = rows.every(g => Number.isInteger(g.remainingUses) && g.remainingUses >= 0);
      const total = valid ? rows.reduce((sum, g) => sum + g.remainingUses, 0) : null;
      const card = element('details', null, 'mem-move');
      const summary = element('summary');
      const title = element('span', name || id);
      const badge = element('b', valid ? '剩 ' + total + ' 次' : '次数待核');
      const range = element('small', rule ? rule.label + ' · ' + rule.apCost + ' AP' : '待补充规则');
      summary.append(title, badge, range);
      card.append(summary);
      box.append(card);
      if (rows.length > 1) card.append(element('div', rows.length + ' 件合计，自动规划先用剩余次数少的 · ' +
        rows.map(g => g.remainingUses ?? '?').join(' + '), 'tiny'));
      if (rows[0].effect) card.append(element('div', rows[0].effect, 'tiny'));
      if (rule?.note) card.append(element('div', rule.note, 'tiny muted'));
      if (rule && !rule.enabled) continue;
      const fields = element('div', null, 'grid-2');
      fields.innerHTML = '<label class="field">剩余次数<input type="number" min="0" max="999" placeholder="待核对"></label>' +
        '<label class="field">每次 AP<input type="number" min="0" max="30" placeholder="待核对"></label>' +
        '<label class="field">可达范围<select><option value="">暂不规划</option><option value="any">全图</option><option value="list">指定节点</option></select></label>' +
        '<label class="field" hidden>节点 ID<input type="text" placeholder="m1,m101"></label>';
      const [uses, cost, ids] = fields.querySelectorAll('input');
      const reach = fields.querySelector('select');
      uses.value = valid ? String(total) : '';
      if (rule) {
        reach.prepend(new Option('自动 · ' + rule.label, 'auto'));
        reach.value = 'auto';
        cost.value = String(rule.apCost);
      }
      function toggle() {
        ids.parentElement.hidden = reach.value !== 'list';
        cost.readOnly = reach.value === 'auto';
        if (cost.readOnly) cost.value = String(rule.apCost);
        range.textContent = reach.value === 'auto' ? rule.label + ' · ' + rule.apCost + ' AP'
          : reach.value ? '手动 · ' + reach.selectedOptions[0].textContent : '暂不规划';
      }
      uses.oninput = () => { badge.textContent = uses.value === '' ? '次数待核' : '剩 ' + uses.value + ' 次'; };
      reach.onchange = toggle;
      toggle();
      card.append(fields);
      forms.push(nodes => {
        const auto = reach.value === 'auto';
        if (!reach.value || uses.value === '' || uses.valueAsNumber === 0) return null;
        const targets = ids.value.trim().split(/[,，\s]+/).filter(Boolean);
        if (!Number.isInteger(uses.valueAsNumber) || !uses.validity.valid ||
            !Number.isInteger(cost.valueAsNumber) || !cost.validity.valid ||
            (reach.value === 'list' && (!targets.length || targets.some(i => !nodes.some(n => n.id === i))))) {
          card.open = true;
          throw Error('请检查「' + name + '」的次数、AP 和可达范围，或选择暂不规划。');
        }
        return { id, name: name || id, uses: uses.valueAsNumber, apCost: cost.valueAsNumber,
          charges: auto && uses.valueAsNumber === total ? rows.map(g => g.remainingUses) : null,
          source: auto && uses.valueAsNumber === total ? 'memory' : 'manual', autoRule: auto,
          reach: auto ? null : reach.value === 'any' ? {kind:'any'} : {kind:'list', ids:targets} };
      });
    }
    return forms;
  }
  window.bindRunPreview = function (state, apply, confirmGrid, typeName, isDemo) {
    const read = $('#mem-read'), auth = $('#mem-auth'), note = $('#mem-note'), box = $('#mem-result');
    if (!read) return;
    const preview = $('#mem-preview');
    let previous = null, retryQuick = false, legacyWarned = false;
    // Only the validated snapshot endpoint can supply these flags. The ordinary
    // import/restore paths deliberately do not upgrade nodes or edges.
    function approve(next, map) {
      const source = new Map(map.nodes.map(n=>[n.id,n]));
      next.currentConfirmed = map.currentVerified === true && next.current === map.current;
      for (const n of next.nodes) {
        const row = source.get(n.id);
        if (n.locked || n.manualType || n.source !== 'memory' || !row?.typeVerified ||
            row.type !== n.type || !n.revealed || !n.existsConfirmed || n.type.startsWith('unknown') ||
            n.knowledgeReason === 'game-fog') continue;
        Object.assign(n,{confirmed:true,memoryReviewed:true,inferred:false,
          typeStatus:'confirmed',knowledgeReason:'confirmed'});
      }
      for (const e of next.edges) {
        if (e.source !== 'memory' || !e.unitCandidate || e.observed || e.confirmationSource === 'user' ||
            (e.cells != null && e.cells !== 1)) continue;
        const edge=map.edges.find(r=>r.from===e.from && r.to===e.to);
        if (!edge?.twoWay || !edge.unitCandidate) continue;
        Object.assign(e,{cells:1,cellsKnown:true,observed:true,cellsStatus:'confirmed',
          structureStatus:'confirmed',cellsSource:'memory',confirmationSource:'memory'});
      }
    }
    async function refresh(consent,quick) {
      retryQuick = quick;
      const version = state.revision;
      read.disabled = preview.disabled = auth.disabled = true;
      auth.hidden = true;
      box.replaceChildren();
      note.textContent = consent ? '等待 Windows 授权…' : '正在读取当前局…';
      try {
        const resp = await fetch('/api/memory/snapshot', {method:'POST', cache:'no-store',
          headers:{'Content-Type':'application/json', 'X-Blackflow-Read':'once'}, body: JSON.stringify({consent})});
        const snap = await resp.json();
        if (!resp.ok || !['ok', 'partial'].includes(snap.status)) {
          auth.hidden = snap.reason !== 'access-denied';
          note.textContent = errors[snap.reason] || ('读取失败 · ' + (snap.reason || snap.error || '未取得快照'));
          return;
        }
        note.textContent = (snap.status === 'ok' ? '读取完成' : '部分读取') + ' · ' +
          new Date(snap.sampledAt).toLocaleTimeString() + ' · 尚未应用';
        // A reload loses the last preview. Only compare persisted observations,
        // never the manual marker choices, with the next reading.
        const saved=state.map;
        const baseline=previous || {
          session:saved.memorySession,
          originium:saved.resource.originiumSource==='memory' ? saved.resource.originium : null,
          map:snap.map && saved.memoryZoneId===snap.map.zoneId && saved.nodes.some(n=>n.markerRead)
            ? {zone:saved.memoryZone,nodes:saved.nodes,idealDomain:saved.idealDomain,endingMarks:saved.endingMarks,
               current:snap.map.current,ap:snap.map.ap} : null,
        };
        const diff = changes(baseline, snap);
        previous = snap;
        if (diff) {
          const log = element('details');
          log.append(element('summary', '查看本次变化'), element('p', diff, 'tiny'));
          box.append(log);
        }
        const map = snap.map;
        const cash = balance(snap);
        const missing = Object.keys(snap.errors || {}).map(k => ({map:'地图', goods:'加工品', relics:'藏品'})[k]).filter(Boolean);
        if (missing.length) box.append(element('p', missing.join('、') + '读取失败，无法导入。', 'tiny'));
        let cashNotice;
        if (cash === null) {
          const legacy = !('originium' in snap) && !legacyWarned;
          cashNotice = element('div', legacy ? '当前服务未提供源石锭，请重启规划器。' : '源石锭未读到。', 'tiny');
          if (legacy) legacyWarned = true;
          box.append(cashNotice);
        }
        if (map) {
          box.append(element('b', (map.layer ? '第 ' + map.layer + ' 层' : map.zoneId) + ' · 难度 ' + snap.grade + ' · ' + map.ap + ' AP' +
            (cash !== null ? ' · 源石锭 ' + cash : '')));
          if (map.zoneName) box.append(element('div', map.zoneName, 'mem-zone'));
          box.append(element('div', map.nodes.length + ' 个节点 · ' + map.edges.length + ' 条通路 · 当前 ' + map.current));
          const marked=window.NodeMarkers.summary(map.nodes);
          box.append(element('div',marked,'tiny muted'));
          const d=map.idealDomain;
          if(d)box.append(element('div',d.name+' · 理想源 '+d.sourceNode+
            (d.areaKnown?' · 影响 '+d.affected.length+' 格':' · 范围待核'),'tiny'));
          for(const n of map.nodes)if(n.ending2Clue)box.append(element('div',n.id+' · 不期而遇 · 二结局前置','tiny'));
          const marks = map.endingMarks;
          if (marks?.fourth) box.append(element('div',marks.fourth+' · 熄日余径 · 四结局前置','tiny'));
          if (marks?.entry) box.append(element('div',marks.entry+' · 谜题与谜底 · 二结局真入口','tiny'));
          const exits = map.nodes.filter(n => n.revealed && ['dangerous_end','dangerous_path','boss_exit'].includes(n.type));
          const fog = kind => map.nodes.filter(n => !n.revealed && n.unknownKind === kind).length;
          const dots = map.nodes.filter(n => n.unlabeledDot).length;
          const names = exits.map(n => typeName(n.type) + ' ' + n.id);
          box.append(element('div', names.length ? names.join('、') : '未观测到出口', 'mem-exits'));
          box.append(element('div', '凶戾 ' + fog('combat') + ' · 诡秘 ' + fog('event') + ' · 空地 ' + dots, 'tiny muted'));
        }
        if (snap.goods) {
          box.append(element('div', snap.walking === true ? '当前步行' : snap.walking === false ? '使用载具' : '装载状态未知'));
          if (Number.isInteger(snap.limit)) box.append(element('div','零件箱 ' + snap.goods.length + ' / ' + snap.limit, 'tiny muted'));
          for (const [kind,label] of Object.entries({move:'加工品',goods:'自然物',passive:'概念体',unknown:'未分类零件'})) {
            const rows = snap.goods.filter(r=>r.kind===kind);
            if (rows.length) list(box,label,rows,r=>[r.name || r.id, window.ItemBook.inventoryText(r)].filter(Boolean).join(' · '));
          }
        }
        const relics = snap.relics?.filter(r => r.kind === 'relic');
        const mapped = relics?.filter(r => r.plannerId && !r.used && r.count > 0) || [];
        if (relics) {
          const band = window.RunState.read(snap.relics);
          box.append(element('div', band ? band.squad.name +
            (band.squad.bandLevels.length > 1 ? ' · ' + window.RunState.tierName(band.level) : '') : '分队待核对'));
          list(box, '藏品', relics, r => (r.name || r.id) + ' ×' + r.count + (r.layer ? ' · ' + r.layer + ' 层' : '') + (r.used ? ' · 已使用' : ''));
          const triggers = snap.relics.filter(r=>r.kind==='trigger');
          if (triggers.length) list(box, '结局效果', triggers, r=>r.name || r.id);
          const other = snap.relics.filter(r => r.kind === 'unknown');
          if (other.length) list(box, '未分类', other, r => r.id);
        }
        function option(label, enabled, checked) {
          const row = element('label', null, 'check');
          const input = element('input'); input.type = 'checkbox'; input.checked = enabled && checked;
          input.disabled = !enabled; row.append(input, document.createTextNode(' ' + label)); box.append(row);
          return input;
        }
        const okMap = !!(map && map.layer && map.ap <= 30 && window.RunState.validGrade(map.difficulty));
        if (map && !okMap) box.append(element('p', '层数、难度或 AP 超出编辑器支持范围，仅预览。', 'tiny'));
        const firstControl = box.childElementCount;
        const useMap = option('作为新地图导入（替换当前图）', okMap, okMap);
        // A changed session, zone, coordinate system or topology must not inherit confirmations.
        const sameGrid = okMap && snap.session && snap.session === state.map.memorySession &&
          map.zone === state.map.memoryZone && map.zoneId === state.map.memoryZoneId &&
          map.layer === state.map.layer && (state.map.profile?.grade ?? state.map.difficulty) === map.difficulty &&
          map.nodes.length === state.map.nodes.length &&
          map.nodes.every(n => state.map.nodes.some(o => o.id === n.id && o.source === 'memory' &&
            n.gridXY?.length === 2 && o.gridXY?.[0] === n.gridXY[0] && o.gridXY?.[1] === n.gridXY[1])) &&
          map.edges.length === state.map.edges.length &&
          map.edges.every(e => state.map.edges.some(o => o.from === e.from && o.to === e.to &&
            o.unitCandidate === e.unitCandidate));
        const refreshGrid = sameGrid && option('更新位置、AP 与节点，保留通路校正和手改项', true, true);
        if (sameGrid) useMap.parentElement.lastChild.textContent = ' 同步本层地图';
        if (okMap && !sameGrid && state.map.memorySession) {
          box.append(element('p', '局次或地图结构有变化，将作为新地图导入。可撤销。', 'tiny muted'));
          if (state.map.nodes.some(n => n.locked || n.manualType || n.manualCompletion ||
              window.NodeMarkers.hasManual(n))) useMap.checked = false;
        }
        const customMap = (state.map.nodes.some(n=>n.source!=='memory') ||
          state.map.edges.some(e=>e.source!=='memory')) && !isDemo();
        const protectedEdits = !sameGrid && (customMap || state.map.idealDomain?.manual ||
          state.map.nodes.some(n=>n.locked||n.manualType||n.manualCompletion||n.manualIdeal||window.NodeMarkers.hasManual(n)) ||
          state.map.edges.some(e=>e.source==='memory' && e.confirmationSource==='user') ||
          state.map.constraints?.length || state.map.flight?.uses>0);
        const auto = quick && okMap && map.currentVerified === true && snap.status === 'ok' &&
          Array.isArray(snap.goods) && Array.isArray(snap.relics) &&
          !!snap.session && !missing.length && !protectedEdits && version===state.revision;
        const flip = option('上下翻转地图', okMap, false);
        const useRelics = option('同步藏品（' + mapped.length + ' 条效果匹配）', !!relics, !!relics);
        const useGoods = option('同步零件箱和移动规则', !!snap.goods, !!snap.goods);
        const useCash = cash === null ? null : option(map ? '同步源石锭' : '同步源石锭（' + cash + ' 锭）', true, true);
        const panel = element('div', null, 'mem-moves');
        const forms = moveForms(panel, snap.goods);
        if (panel.childElementCount) box.append(panel);
        if (forms.length) box.append(element('p', '剩余次数取自本局，范围和基础 AP 由规则表提供。展开可改，刷新后重新取值。', 'tiny muted'));
        box.append(element('p', '预览模式保留手动核对。新图会重置本层约束和移动配置，跨局清除上局库存、余额和手填估价。', 'tiny muted'));
        const commit = element('button', '应用所选项', 'btn btn-primary');
        commit.onclick = () => {
          if (version !== state.revision) { note.textContent = '地图已编辑，请重新读取。'; return; }
          if (!(useMap.checked || useRelics.checked || useGoods.checked || useCash?.checked)) return;
          const next = JSON.parse(JSON.stringify(state.map));
          if (!useMap.checked && next.memorySession && (snap.session !== next.memorySession ||
              (map && next.memoryZone !== map.zone))) {
            note.textContent = '无法核对为同一局，请连同新地图一起应用。'; return;
          }
          if (useMap.checked && refreshGrid?.checked) {
            next.memoryStart = map.memoryStart || next.memoryStart || null;
            next.ap = map.ap;
            next.currentConfirmed = next.current === map.current && next.currentConfirmed;
            next.current = map.current;
            const manualDomain=next.idealDomain?.manual===true;
            if(!manualDomain)next.idealDomain=map.idealDomain || null;
            for (const n of next.nodes) {
              const fresh = map.nodes.find(r => r.id === n.id);
              n.gridXY = fresh.gridXY;
              window.NodeMarkers.sync(n,fresh);
              if(!manualDomain){
                n.idealDomain=!!fresh.idealDomain;
                if(!n.manualIdeal && n.type!=='ideal_source')n.idealSource=!!fresh.idealSource;
              }
              if (!n.locked) {
                // A confirmation is valid only while the same visible type remains.
                if (!n.manualType && (!n.confirmed || n.memoryReviewed)) {
                  const keep = n.memoryReviewed && fresh.revealed && fresh.type === n.type && (!auto || fresh.typeVerified);
                  if (!keep) {
                    Object.assign(n, {type:fresh.type, revealed:fresh.revealed, label:fresh.label,
                      unlabeledDot:fresh.unlabeledDot, unknownKind:fresh.unknownKind ?? null,
                      inferred:true, confirmed:false, typeStatus:'unknown', memoryReviewed:false,
                      knowledgeReason:fresh.knowledgeReason, repeatable:false});
                  }
                }
                if (!n.manualCompletion) {
                  n.completionStatus = fresh.completionStatus;
                  n.completed = fresh.completed;
                }
              }
              n.ending2Clue=!!fresh.ending2Clue && n.revealed && n.type==='random_event';
              n.ending2Entry=!!fresh.ending2Entry;
              n.ending4Prelude=!!fresh.ending4Prelude;
              if (flip.checked) n.y = 1 - n.y;
            }
          } else if (useMap.checked) {
            next.manualStart = null;
            next.memoryZone = map.zone;
            next.memoryZoneId = map.zoneId;
            if (!snap.session || snap.session !== next.memorySession) {
              next.memoryGoods = next.memoryRelics = next.memoryLimit = null;
              next.memoryRelicIds = [];
              next.resource.collectibles = 0;
              next.resource.originiumKnown = false;
              next.resource.originium = 0;
              next.resource.originiumSource = null;
              next.resource.saleValue = null;
            }
            next.memorySession = snap.session || null;
            Object.assign(next, map, {constraints:[], pendingNodes:[], pendingEdges:[], candidateEdges:[],
              endingLanding:null,
              idealDomain:map.idealDomain || null, exited:false, nextLayerApDelta:0, observation:{},
              flight:{saveFlight:next.flight?.saveFlight!==false,
                hardReserve:snap.session && snap.session === state.map.memorySession ? next.flight?.hardReserve : 0}, memoryMoves:[]});
            next.nodes = map.nodes.map(n => ({...n, y:flip.checked ? 1-n.y : n.y}));
          }
          if (useMap.checked) {
            next.memoryNodeCount = map.nodes.length;
            const prior = next.endingMarks;
            next.endingMarks = map.endingMarks || null;
            if (next.endingMarks?.target || prior?.pact !== next.endingMarks?.pact ||
                prior?.prayer !== next.endingMarks?.prayer) next.endingLanding = null;
          } else if (useRelics.checked) {
            // A relic-only refresh can update the early goal, never a map landing.
            const marks = map?.endingMarks;
            next.endingMarks = snap.session && snap.session === next.memorySession &&
              marks?.layer === next.layer && next.layer <= 3 && map.zoneId === next.memoryZoneId
              ? {...marks, target:null, entry:null, fourth:null} : null;
          }
          if(useMap.checked && next.idealDomain?.fromMemory){
            const eye=next.nodes.find(n=>n.id===next.idealDomain.sourceNode);
            if(eye)next.idealDomain.source={x:eye.x,y:eye.y};
          }
          if (useGoods.checked) {
            try { next.memoryMoves = forms.map(fn => fn(next.nodes)).filter(Boolean); }
            catch (err) { note.textContent = err.message; return; }
            next.memoryGoods = snap.goods;
            next.memoryLimit = snap.limit ?? null;
          }
          if (useRelics.checked) {
            next.memoryRelics = snap.relics;
            next.memoryRelicIds = Array.from(new Set(mapped.map(r => r.plannerId)));
            next.resource.collectibles = relics.reduce((n, r) => n + r.count, 0);
          }
          if (useCash?.checked) {
            Object.assign(next.resource,{originium:cash,originiumKnown:true,originiumSource:'memory'});
          } else if (cash === null) {
            // Never re-use an automatic balance after a failed read. A manual
            // correction may be retained only for the same run.
            if (next.resource.originiumSource === 'memory') {
              Object.assign(next.resource,{originium:0,originiumKnown:false,originiumSource:null});
            }
            if (next.resource.originiumKnown) cashNotice.append('已保留手填余额，请核对。');
          }
          window.RunState.sync(next,state.map,snap,useMap.checked,useRelics.checked);
          if (auto) approve(next,map);
          apply(next);
          if (auto) {
            const types = next.nodes.filter(n=>n.confirmed).length;
            const fog = next.nodes.filter(n=>n.knowledgeReason==='game-fog'&&!n.revealed).length;
            const paths = next.edges.filter(e=>e.observed).length;
            const rest = next.nodes.length-types-fog, special = next.edges.length-paths;
            note.textContent = '已同步 · ' + new Date().toLocaleTimeString('zh-CN', {hour12:false});
            const summary=element('details');
            summary.append(element('summary','已核 '+types+' 个点 · '+paths+' 条路 · 迷雾 '+fog+' 格'));
            for (const child of Array.from(box.children).slice(0,firstControl)) summary.append(child);
            box.replaceChildren(summary);
            if (cashNotice) box.append(cashNotice);
            if(rest>0 || special>0) box.append(element('div',
              [rest>0?rest+' 个点':null,special>0?special+' 条特殊通路':null].filter(Boolean).join('、')+'待核对','tiny muted'));
            return;
          }
          commit.disabled = true;
          Array.from(box.children).slice(firstControl).forEach(child => child.classList.add('mem-hidden'));
          box.querySelectorAll('input,select').forEach(el => { el.disabled = true; });
          if (useMap.checked) {
            const rev = state.revision;
            const count = state.map.edges.filter(e => e.unitCandidate && !e.observed && e.cells === 1).length;
            const reviewable = state.map.nodes.filter(n => n.source === 'memory' && !n.locked &&
              !n.manualType && !n.confirmed && n.revealed && !n.type.startsWith('unknown') &&
              n.knowledgeReason !== 'game-fog');
            const review = reviewable.length ? option('同时确认 ' + reviewable.length + ' 个已揭示点的类型（含空地）', true, true) : null;
            if (review) {
              const details = element('details');
              details.append(element('summary', '逐项核对可见类型'));
              for (const n of reviewable) details.append(element('div', n.id + ' · ' + typeName(n.type)));
              box.append(details);
            }
            const btn = element('button', '确认当前位置' + (count ? '及 ' + count + ' 条相邻双向边各 1 格' : ''), 'btn btn-small');
            btn.onclick = () => {
              if (rev !== state.revision) { note.textContent = '地图已编辑，请逐条核对或重新读取。'; return; }
              confirmGrid(!!review?.checked);
              if (review) review.disabled = true;
              btn.disabled = true;
              note.textContent = review?.checked ? '已确认位置和可见类型 · 迷雾仍未揭示' : '已确认当前位置 · 迷雾仍未揭示';
            };
            box.append(btn);
          }
          note.textContent = '已应用 · 可撤销本次导入';
        };
        box.append(commit);
        if (auto) commit.onclick();
        else if (quick) {
          if (protectedEdits) useMap.checked = false;
          note.textContent = version !== state.revision ? '地图已编辑，请重新读取。'
            : (protectedEdits ? '有手动修改，请确认后再替换。'
            : !okMap ? '地图暂不可用，请核对预览。'
            : !map.currentVerified ? '当前位置待核对，请先预览。' : '读取不完整，请确认导入项。');
        }
      } catch (e) { note.textContent = '读取失败 · ' + e.message; }
      finally { read.disabled = preview.disabled = auth.disabled = false; }
    }
    read.onclick = () => refresh(false,true);
    preview.onclick = () => refresh(false,false);
    auth.onclick = () => refresh(true,retryQuick);
  };
})();
