/* 黑流树海路线分析器 · 前端（原生 JS，无框架）
 * v0.4：state v2（资源/难度/风险偏好/节点完成态）+ 截图候选确认 + 撤销 + revision 防过期
 */
(function () {
  'use strict';

  const STORAGE_KEY = 'blackflow.route.v3';
  const $ = (sel) => document.querySelector(sel);

  const els = {
    nodeType: $('#node-type'),
    selEmpty: $('#sel-empty'),
    selNode: $('#sel-node'),
    selNodeName: $('#sel-node-name'),
    selNodeId: $('#sel-node-id'),
    selNodeType: $('#sel-node-type'),
    selNodeMeta: $('#sel-node-meta'),
    nRevealed: $('#n-revealed'),
    nExists: $('#n-exists'),
    nCompletion: $('#n-completion'),
    nCompleted: $('#n-completed'),
    nRepeatable: $('#n-repeatable'),
    nIdeal: $('#n-ideal'),
    nLocked: $('#n-locked'),
    btnSetCurrent: $('#btn-set-current'),
    btnMarkDomain: $('#btn-mark-domain'),
    btnDelNode: $('#btn-del-node'),
    selEdge: $('#sel-edge'),
    selEdgePair: $('#sel-edge-pair'),
    edgeCells: $('#edge-cells'),
    edgeObserved: $('#edge-observed'),
    edgeStatus: $('#edge-status'),
    btnConfirmEdge: $('#btn-confirm-edge'),
    btnDelEdge: $('#btn-del-edge'),
    btnAutoEdges: $('#btn-auto-edges'),
    ap: $('#ap'),
    layer: $('#layer'),
    difficulty: $('#difficulty'),
    riskMode: $('#risk-mode'),
    huntMode: $('#hunt-mode'),
    civTier: $('#civ-tier'),
    squad: $('#squad'),
    ending: $('#ending'),
    rOriginium: $('#r-originium'),
    rSaleValue: $('#r-sale-value'),
    rHope: $('#r-hope'),
    rLife: $('#r-life'),
    rHunt: $('#r-hunt'),
    rGoods: $('#r-goods'),
    flightName: $('#flight-name'),
    flightUses: $('#flight-uses'),
    flightAp: $('#flight-ap'),
    flightReserve: $('#flight-reserve'),
    flightKeep: $('#flight-keep'),
    flightCross: $('#flight-cross'),
    flightBlock: $('#flight-block'),
    flightBody: $('#flight-body'),
    relicList: $('#relic-list'),
    current: $('#current'),
    currentState: $('#current-state'),
    btnConfirmCurrent: $('#btn-confirm-current'),
    prereq: $('#prereq'),
    btnPlan: $('#btn-plan'),
    advanced: $('#advanced-settings'),
    visionStatus: $('#vision-status'),
    btnShot: $('#btn-shot'),
    btnQwen: $('#btn-qwen'),
    btnQwenUpload: $('#btn-qwen-upload'),
    candQwen: $('#cand-qwen'),
    candQwenHint: $('#cand-qwen-hint'),
    qwenConfirmExists: $('#qwen-confirm-exists'),
    qwenRecogMeta: $('#qwen-recog-meta'),
    qwenRecogAp: $('#qwen-recog-ap'),
    qwenRecogLayer: $('#qwen-recog-layer'),
    qwenRecogCurrent: $('#qwen-recog-current'),
    qwenRecogUse: $('#qwen-recog-use'),
    qwenRecogKeep: $('#qwen-recog-keep'),
    qwenSourceTitle: $('#qwen-source-title'),
    qwenUseTemplate: $('#qwen-use-template'),
    qwenTemplateMatch: $('#qwen-template-match'),
    qwenTemplateLayer: $('#qwen-template-layer'),
    qwenTemplateSelect: $('#qwen-template-select'),
    qwenTemplateClear: $('#qwen-template-clear'),
    qwenTemplateNode: $('#qwen-template-node'),
    qwenTemplateCalibrate: $('#qwen-template-calibrate'),
    qwenTemplateConfirm: $('#qwen-template-confirm'),
    qwenZoomIn: $('#qwen-zoom-in'),
    qwenZoomOut: $('#qwen-zoom-out'),
    qwenZoomReset: $('#qwen-zoom-reset'),
    qwenZoomLabel: $('#qwen-zoom-label'),
    qwenCurrentNode: $('#qwen-current-node'),
    qwenTemplateCalibrateStatus: $('#qwen-template-calibrate-status'),
    qwenTemplateParams: $('#qwen-template-params'),
    qwenAnchorList: $('#qwen-anchor-list'),
    qwenTemplateHint: $('#qwen-template-hint'),
    qwenTemplateOverlay: $('#qwen-template-overlay'),
    qwenTemplateStatus: $('#qwen-template-status'),
    qwenAutoEdges: $('#qwen-auto-edges'),
    qwenInput: $('#qwen-input'),
    qwenModal: $('#qwen-modal'),
    qwenPreview: $('#qwen-preview'),
    qwenList: $('#qwen-list'),
    qwenStatus: $('#qwen-status'),
    qwenMeta: $('#qwen-meta'),
    visionProviderRow: $('#vision-provider-row'),
    visionUseDeepseek: $('#vision-use-deepseek'),
    visionProviderNote: $('#vision-provider-note'),
    qwenImportWarning: $('#qwen-import-warning'),
    qwenApply: $('#qwen-apply'),
    qwenMerge: $('#qwen-merge'),
    qwenNewMap: $('#qwen-new-map'),
    qwenClose: $('#qwen-close'),
    qwenCancel: $('#qwen-cancel'),
    shotInput: $('#shot-input'),
    btnCapture: $('#btn-capture'),
    captureStatus: $('#capture-status'),
    btnCaptureBind: $('#btn-capture-bind'),
    captureModal: $('#capture-modal'),
    captureWindowList: $('#capture-window-list'),
    captureModalMsg: $('#capture-modal-msg'),
    captureBindCancel: $('#capture-bind-cancel'),
    captureBindConfirm: $('#capture-bind-confirm'),
    hotkeyInput: $('#hotkey-input'),
    btnHotkeySave: $('#btn-hotkey-save'),
    btnSample: $('#btn-sample'),
    btnClear: $('#btn-clear'),
    btnExport: $('#btn-export'),
    btnImport: $('#btn-import'),
    fileInput: $('#file-input'),
    btnUndoImport: $('#btn-undo-import'),
    map: $('#map'),
    layerEdges: $('#layer-edges'),
    layerNodes: $('#layer-nodes'),
    mapSummary: $('#map-summary'),
    timing: $('#timing'),
    status: $('#status'),
    hint: $('#hint'),
    resultMeta: $('#result-meta'),
    blocked: $('#blocked'),
    primary: $('#primary'),
    alternative: $('#alternative'),
    routes: $('#routes'),
    explorationBlock: $('#exploration-block'),
    explorationList: $('#exploration-list'),
    conditionalBlock: $('#conditional-block'),
    conditionalList: $('#conditional-list'),
    warnings: $('#warnings'),
    shotModal: $('#shot-modal'),
    shotPreview: $('#shot-preview'),
    shotClose: $('#shot-close'),
    candList: $('#cand-list'),
    candPreserve: $('#cand-preserve'),
    candWarn: $('#cand-warn'),
    candMeta: $('#cand-meta'),
    candApply: $('#cand-apply'),
    candCancel: $('#cand-cancel'),
    btnTemplate: $('#btn-template'),
    templateHint: $('#template-hint'),
    templateModal: $('#template-modal'),
    templateImage: $('#template-image'),
    templateSvg: $('#template-svg'),
    templateMeta: $('#template-meta'),
    templateList: $('#template-list'),
    templateConfirm: $('#template-confirm'),
    templateNext: $('#template-next'),
    templateCancel: $('#template-cancel'),
    templateClose: $('#template-close'),
    templateConflicts: $('#template-conflicts'),
    templatePending: $('#template-pending'),
    templateMore: $('#template-more'),
    templateLayer: $('#template-layer'),
    templateSection: $('#template-section'),
    toast: $('#toast'),
  };

  const state = {
    mode: 'select',
    selected: null, // {kind:'node'|'edge', id|pair}
    linkFrom: null,
    dragging: null,
    map: null,
    result: null,
    exploreIndex: null,
    exitOverlay: null,
    revision: 0,
    planSeq: 0,
    analyzeSeq: 0,
    candidateSeq: 0,
    templateRequestSeq: 0,
    planTimer: null,
    importCandidates: null,
    qwen: null,
    qwenSeq: 0,
    qwenPending: null,
    qwenImportAction: null,
    qwenTemplateManual: null,
    qwenTemplateManualSeq: 0,
    templateState: null,
    undoSnapshot: null,
    timing: {},
    dataReady: false,
  };

  const TYPES = new Map();
  let DATA = null;

  // ------------------------------------------------------------------
  // 工具
  // ------------------------------------------------------------------
  function clamp(v, lo, hi) { return Math.min(hi, Math.max(lo, v)); }
  function num(v, fallback) { const n = Number(v); return Number.isFinite(n) ? n : fallback; }
  function int(v, fallback) { const n = parseInt(v, 10); return Number.isFinite(n) ? n : fallback; }
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  }
  function toast(msg, isError) {
    els.toast.textContent = msg;
    els.toast.classList.toggle('error', !!isError);
    els.toast.classList.add('show');
    clearTimeout(toast._t);
    toast._t = setTimeout(() => els.toast.classList.remove('show'), 3200);
  }
  function setStatus(text) { els.status.textContent = text; }
  function typeEntry(id) { return TYPES.get(id) || null; }
  function typeName(id) { const e = typeEntry(id); return e ? e.name : (id === 'unknown' ? '未知' : id); }
  function typeColor(id) { const e = typeEntry(id); return (e && e.color) || '#4a5162'; }
  function shortName(id) {
    if (id === 'unknown_fierce') return '凶戾';
    if (id === 'unknown_sly') return '诡秘';
    const n = typeName(id);
    return n.length > 3 ? n.slice(0, 3) : n;
  }
  function nodeById(id) { return state.map.nodes.find((n) => n.id === id) || null; }
  let fogPanel, nextStep;
  function touch() {
    fogPanel?.invalidate();
    state.revision += 1;
    state.map.revision = state.revision;
    state.planSeq += 1; // 立即作废在途规划（不等 220ms 防抖）
    state.analyzeSeq += 1; // 地图已变，迟到的识别结果不再适用
    if (state.result || nextStep?.pending) renderResults(null);
  }
  function uid() {
    let i = 1;
    const used = new Set(state.map ? state.map.nodes.map((n) => n.id) : []);
    while (used.has('n' + i)) i += 1;
    return 'n' + i;
  }

  // ------------------------------------------------------------------
  // 地图模型
  // ------------------------------------------------------------------
  function emptyMap() {
    return {
      schemaVersion: 2,
      layer: int(els.layer && els.layer.value, 2),
      ap: int(els.ap && els.ap.value, 5),
      difficulty: int(els.difficulty && els.difficulty.value, 16),
      profile: {grade:null, band:null, manualGrade:false, manualSquad:false},
      riskMode: (els.riskMode && els.riskMode.value) || 'aggressive',
      huntPolicy: { mode: 'auto' },
      comboReserve: true, endingLanding: null,
      squadId: DATA && DATA.defaults ? DATA.defaults.squadId : 'civilization',
      endingId: DATA && DATA.defaults ? DATA.defaults.endingId : 'ending_1',
      relicIds: [],
      goal: { requireExit: true, exitKind: 'any' },
      current: null,
      currentConfirmed: false,
      resource: { originium: 0, originiumKnown: false, originiumSource: null, saleValue: null, hope: 0, life: 0, huntCount: 0, collectibles: 0, goods: [] },
      nextLayerApDelta: 0,
      civilization: { tier: 'unknown', unlocked: true },
      observation: {},
      constraints: [],
      endingProgress: {},
      exited: false,
      revision: 0,
      nodes: [],
      edges: [],
      idealDomain: null,
      pendingNodes: [],
      pendingEdges: [],
    };
  }

  function normalizeNode(raw) {
    const n = raw || {};
    const type = String(n.type || 'unknown');
    const UNKNOWN_TYPES = ['unknown', 'unknown_fierce', 'unknown_sly'];
    const isUnknownType = UNKNOWN_TYPES.includes(type);
    const source = n.source || 'manual';
    const inferred = !!n.inferred;
    const confirmed = n.confirmed == null
      ? source === 'manual' : (!!n.confirmed || !!n.locked);
    let knowledge = n.knowledgeReason;
    if (!['game-fog', 'recognition-uncertain', 'template-inferred', 'confirmed'].includes(knowledge)) {
      knowledge = source === 'template' ? 'template-inferred'
        : (inferred || isUnknownType || !confirmed) ? 'recognition-uncertain' : 'confirmed';
    }
    const exists = n.existsConfirmed == null
      ? !(source === 'template' || inferred) : !!n.existsConfirmed;
    const reviewed = !!n.reviewed || n.typeStatus === 'reviewed';
    const typeStatus = n.typeStatus || (isUnknownType ? 'unknown'
      : (confirmed ? 'confirmed' : (reviewed ? 'reviewed' : 'unknown')));
    let completion = n.completionStatus;
    if (!['completed', 'not-started', 'current', 'unknown'].includes(completion)) {
      completion = n.completed ? 'completed'
        : (source === 'manual' && !!n.confirmed ? 'not-started' : 'unknown');
    }
    return {
      id: String(n.id || uid()),
      ...window.NodeMarkers.normalize(n),
      memoryReviewed: !!n.memoryReviewed,
      manualType: !!n.manualType,
      manualCompletion: !!n.manualCompletion,
      manualIdeal: !!n.manualIdeal,
      ending2Clue: n.ending2Clue===true && type==='random_event' && n.revealed===true,
      ending2Entry: source==='memory' && n.ending2Entry===true && type==='destiny_point' && n.revealed===true,
      ending4Prelude: source==='memory' && n.ending4Prelude===true && type==='destiny_point' && n.revealed===true,
      gridXY: source === 'memory' && Array.isArray(n.gridXY) ? n.gridXY.slice(0, 2) : null,
      x: clamp(num(n.x, 0.5), 0, 1),
      y: clamp(num(n.y, 0.5), 0, 1),
      type,
      revealed: n.revealed == null ? !isUnknownType : !!n.revealed,
      unknownKind: (n.unknownKind === 'combat' || n.unknownKind === 'event')
        ? n.unknownKind
        : (type === 'unknown_fierce' ? 'combat' : type === 'unknown_sly' ? 'event' : null),
      completed: !!n.completed,
      repeatable: !!n.repeatable || !!(typeEntry(type) && typeEntry(type).repeatable),
      idealSource: !!n.idealSource || type === 'ideal_source',
      confirmed,
      locked: !!n.locked,
      reviewed,
      source,
      similarity: clamp(num(n.similarity, 1), 0, 1),
      inferred,
      smallCircleGrid: !!n.smallCircleGrid,
      status: n.status || 'auto',
      knowledgeReason: knowledge,
      existsConfirmed: exists,
      typeStatus,
      completionStatus: completion,
      observedId: n.observedId || null,
      templateId: n.templateId || null,
      pendingResolution: !!n.pendingResolution,
      qwenLabel: n.qwenLabel || null,
      qwenModelType: n.qwenModelType || null,
      qwenCanonicalType: n.qwenCanonicalType || null,
      qwenFrameId: n.qwenFrameId || null,
      // 无文字点位：保留显示标签与标记，便于复核（不参与类型/完成态确认）
      label: n.label == null ? null : String(n.label),
      unlabeledDot: !!n.unlabeledDot,
      idealDomain: !!n.idealDomain,
      // 距离显式带单位：normalized（匹配器空间）/ 按当前帧 W、H 换算的像素
      qwenDistNormalized: Number.isFinite(n.qwenDistNormalized) ? n.qwenDistNormalized : null,
      qwenAnchorDistPx: Number.isFinite(n.qwenAnchorDistPx) ? n.qwenAnchorDistPx : null,
      fogCandidate: !!n.fogCandidate,
    };
  }

  function normalizeEdge(raw) {
    let from; let to; let cells = 1; let observed = true;
    let source = null; let structureStatus = null; let cellsStatus = null;
    let frameId = null; let templateId = null; let templateVersion = null;
    let confirmationSource = null;
    let cellsKnown = null; let cellsSource = null;
    let pixelStatus = null; let suspectedNoPath = false;
    if (Array.isArray(raw)) {
      from = raw[0]; to = raw[1]; cells = int(raw[2], 1); observed = raw[3] !== false;
    } else if (raw && typeof raw === 'object') {
      from = raw.from || raw.a; to = raw.to || raw.b; cells = int(raw.cells, 1); observed = raw.observed !== false;
      source = raw.source || null; structureStatus = raw.structureStatus || null;
      cellsStatus = raw.cellsStatus || null; frameId = raw.frameId || null;
      templateId = raw.templateId || null; templateVersion = raw.templateVersion || null;
      confirmationSource = raw.confirmationSource || null;
      cellsKnown = raw.cellsKnown == null ? null : !!raw.cellsKnown;
      cellsSource = raw.cellsSource || null;
      pixelStatus = raw.pixelStatus || null;
      suspectedNoPath = !!raw.suspectedNoPath;
    }
    if (!from || !to || from === to) return null;
    if (String(from) > String(to)) { const t = from; from = to; to = t; }
    const confirmed = observed && (cellsStatus || 'confirmed') === 'confirmed'
      && ['confirmed', 'user-confirmed'].includes(structureStatus || 'confirmed');
    return {
      from: String(from), to: String(to), cells: clamp(cells, 1, 9),
      observed: !!confirmed,
      source: source || (confirmed ? 'manual' : 'screenshot'),
      structureStatus: structureStatus || (confirmed ? 'confirmed' : 'needs-review'),
      cellsStatus: cellsStatus || (confirmed ? 'confirmed' : 'needs-review'),
      frameId, templateId, templateVersion,
      confirmationSource: confirmationSource || (confirmed ? 'user' : null),
      cellsKnown, cellsSource, pixelStatus, suspectedNoPath,
      unitCandidate: raw.source === 'memory' && raw.unitCandidate === true,
    };
  }

  function naturalSaleValue(items) {
    if (!Array.isArray(items)) return null;
    let total = 0;
    for (const item of items) {
      if (item?.kind !== 'goods' && !String(item?.id).startsWith('rogue_6_scrap_G_')) continue;
      if (!Number.isInteger(item.value) || item.value < 0 || item.value > 999) return null;
      total += item.value;
    }
    return total;
  }

  function normalizeMap(raw) {
    const base = emptyMap();
    const src = raw && typeof raw === 'object' ? raw : {};
    const cash = src.resource?.originium;
    // Older saves used 0 as a placeholder even before any input.
    const cashKnown = Number.isInteger(cash) && cash >= 0 && cash <= 999 &&
      (src.resource.originiumKnown ?? cash > 0) === true;
    const sale = src.resource?.saleValue;
    // Exported snapshots keep the minimal inventory under ownedParts.
    const goods = Array.isArray(src.memoryGoods) ? src.memoryGoods :
      src.resource?.inventoryKnown === true && Array.isArray(src.ownedParts) ? src.ownedParts : null;
    const map = {
      ...base,
      layer: clamp(int(src.layer, base.layer), 1, 7),
      ap: clamp(int(src.ap, base.ap), 0, 30),
      difficulty: window.RunState.validGrade(Number(src.difficulty)) ? Number(src.difficulty) : 0,
      riskMode: src.riskMode === 'conservative' ? 'conservative' : 'aggressive',
      huntPolicy: { mode: (src.huntPolicy && src.huntPolicy.mode) || src.huntMode || 'auto' },
      comboReserve: src.comboReserve !== false,
      endingLanding: Number(src.layer) === 5 && typeof src.endingLanding === 'string' ? src.endingLanding : null,
      squadId: src.squadId ?? base.squadId,
      endingId: src.endingId || base.endingId,
      manualStart: typeof src.manualStart === 'string' ? src.manualStart : null,
      memoryStart: typeof src.memoryStart === 'string' ? src.memoryStart : null,
      memoryNodeCount: Number.isInteger(src.memoryNodeCount) ? src.memoryNodeCount : null,
      memoryZoneId: typeof src.memoryZoneId === 'string' ? src.memoryZoneId : null,
      memoryZone: Number.isInteger(src.memoryZone) ? src.memoryZone : null,
      memorySession: typeof src.memorySession === 'string' ? src.memorySession : null,
      memoryRelicIds: Array.isArray(src.memoryRelicIds) ? src.memoryRelicIds.map(String) : [],
      memoryRelics: Array.isArray(src.memoryRelics) ? src.memoryRelics : null,
      memoryLimit: Number.isInteger(src.memoryLimit) ? src.memoryLimit : null,
      memoryGoods: goods,
      memoryMoves: Array.isArray(src.memoryMoves) ? src.memoryMoves : [],
      relicIds: Array.isArray(src.relics || src.relicIds) ? (src.relics || src.relicIds).map(String) : [],
      goal: { requireExit: !(src.goal && src.goal.requireExit === false), exitKind: (src.goal && src.goal.exitKind) || 'any' },
      current: src.current ? String(src.current) : null,
      currentConfirmed: !!src.currentConfirmed,
      resource: {
        originium: cashKnown ? cash : 0, originiumKnown: cashKnown,
        originiumSource: cashKnown ? (src.resource.originiumSource === 'memory' ? 'memory' : 'manual') : null,
        saleValue: naturalSaleValue(goods) === null && Number.isInteger(sale) && sale >= 0 ? clamp(sale,0,99999) : null,
        hope: clamp(int((src.resource || {}).hope, 0), 0, 999),
        life: clamp(int((src.resource || {}).life, 0), 0, 99),
        huntCount: clamp(int((src.resource || {}).huntCount, 0), 0, 99),
        collectibles: clamp(int((src.resource || {}).collectibles, 0), 0, 9999),
        goods: Array.isArray((src.resource || {}).goods) ? (src.resource || {}).goods.map((g) => ({ name: String(g.name || ''), uses: clamp(int(g.uses, 1), 0, 99) })) : [],
      },
      flight: (() => {
        const f = src.flight && typeof src.flight === 'object' ? src.flight : {};
        return {
          reachKind: ['any', 'list'].includes(f.reachKind) ? f.reachKind : '',
          targets: Array.isArray(f.targets) ? f.targets.map(String) : [],
          name: String(f.name || '结构性原理').slice(0, 24),
          uses: clamp(int(f.uses, 0), 0, 9),
          apCost: clamp(int(f.apCost, 1), 0, 5),
          hardReserve: clamp(int(f.hardReserve, 0), 0, 9),
          saveFlight: f.saveFlight !== false,
          // A blank manual field delegates to the current backend defaults. Zero is explicit.
          keepCost: f.keepCost == null || f.keepCost === '' || !Number.isFinite(+f.keepCost)
            ? undefined : clamp(+f.keepCost, 0, 5),
          highValueGain: clamp(num(f.highValueGain, 7), 0, 50),
          crossLayer: !!f.crossLayer,
          source: 'manual',
        };
      })(),
      nextLayerApDelta: clamp(int(src.nextLayerApDelta, 0), -10, 10),
      civilization: { tier: ['0', '1', '2'].includes(String((src.civilization || {}).tier)) ? Number(src.civilization.tier) : 'unknown', unlocked: true },
      observation: src.observation && typeof src.observation === 'object' ? src.observation : {},
      constraints: Array.isArray(src.constraints) ? src.constraints.map((c) => ({ ...(c || {}) })) : [],
      endingProgress: src.endingProgress && typeof src.endingProgress === 'object' && !Array.isArray(src.endingProgress) ? { ...src.endingProgress } : {},
      exited: !!src.exited,
      revision: int(src.revision, 0),
      nodes: [],
      edges: [],
      candidateEdges: [],
      idealDomain: (src.idealDomain && typeof src.idealDomain === 'object') ? {
        present: !!src.idealDomain.present,
        manual: src.idealDomain.manual===true,
        fromMemory: src.idealDomain.fromMemory===true,
        areaKnown: src.idealDomain.areaKnown===true,
        sourceNode: String(src.idealDomain.sourceNode || ''),
        name: String(src.idealDomain.name || ''),
        effect: String(src.idealDomain.effect || ''),
        policy: String(src.idealDomain.policy || ''),
        policyEffect: String(src.idealDomain.policyEffect || ''),
        source: src.idealDomain.source || null,
        rangeCells: src.idealDomain.rangeCells ?? null,
        affected: Array.isArray(src.idealDomain.affected) ? src.idealDomain.affected.map(String) : [],
        boundary: Array.isArray(src.idealDomain.boundary) ? src.idealDomain.boundary : [],
      } : null,
    };
    const seen = new Set();
    (src.nodes || []).forEach((item) => {
      const n = normalizeNode(item);
      if (seen.has(n.id)) return;
      seen.add(n.id);
      map.nodes.push(n);
    });
    const edgeKeys = new Set();
    (src.edges || []).forEach((item) => {
      const e = normalizeEdge(item);
      if (!e || !seen.has(e.from) || !seen.has(e.to)) return;
      const key = e.from + '|' + e.to;
      if (edgeKeys.has(key)) return;
      edgeKeys.add(key);
      map.edges.push(e);
    });
    (src.candidateEdges || []).forEach((item) => {
      const e = normalizeEdge(item);
      if (!e || !seen.has(e.from) || !seen.has(e.to)) return;
      map.candidateEdges.push({ ...e, pixelStatus: 'unverified', suspectedNoPath: true });
    });
    (src.pendingNodes || []).forEach((item) => {      const n = normalizeNode({ ...(item || {}), pendingResolution: true });
      map.pendingNodes.push(n);
    });
    (src.pendingEdges || []).forEach((item) => {
      const e = normalizeEdge(item);
      if (e) map.pendingEdges.push(e);
    });
    if (map.current && !seen.has(map.current)) { map.current = null; map.currentConfirmed = false; }
    const marks = src.endingMarks;
    map.endingMarks = marks && marks.layer === map.layer && (map.memoryZoneId === 'zone_' + map.layer ||
      (map.layer === 4 && map.memoryZoneId === 'zone_4_1'))
      ? {...marks} : null;
    for (const n of map.nodes) {
      n.ending2Entry &&= map.layer === 5 && map.endingMarks?.entry === n.id;
      n.ending4Prelude &&= map.endingMarks?.fourth === n.id;
    }
    if (!map.currentConfirmed) map.currentConfirmed = false;
    window.RunState.restore(map, src);
    return map;
  }

  function sampleMap() {
    const map = normalizeMap({
      schemaVersion: 2, layer: 2, ap: 5, difficulty: 16, riskMode: 'aggressive',
      squadId: 'civilization', endingId: 'ending_1', current: 'n1', currentConfirmed: true,
      civilization: { tier: 'unknown', unlocked: true },
      nodes: [
        { id: 'n1', x: 0.1, y: 0.55, type: 'safe_corner', revealed: true },
        { id: 'n2', x: 0.32, y: 0.3, type: 'shop_yellow', revealed: true },
        { id: 'n3', x: 0.32, y: 0.78, type: 'ideal_source', revealed: true },
        { id: 'n4', x: 0.55, y: 0.55, type: 'unknown', revealed: false, unknownKind: 'combat' },
        { id: 'n5', x: 0.76, y: 0.32, type: 'combat_elite', revealed: true },
        { id: 'n6', x: 0.9, y: 0.62, type: 'dangerous_end', revealed: true },
      ],
      edges: [
        { from: 'n1', to: 'n2', cells: 1 }, { from: 'n1', to: 'n3', cells: 1 },
        { from: 'n2', to: 'n4', cells: 1 }, { from: 'n3', to: 'n4', cells: 2 },
        { from: 'n4', to: 'n5', cells: 1 }, { from: 'n5', to: 'n6', cells: 1 },
      ],
    });
    map.relicIds = [];
    return map;
  }

  function saveMap() {
    try { localStorage.setItem(STORAGE_KEY, JSON.stringify(state.map)); } catch (e) { /* 隐私模式忽略 */ }
  }
  function loadMap() {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      if (!raw) return null;
      return normalizeMap(JSON.parse(raw));
    } catch (e) { return null; }
  }

  // ------------------------------------------------------------------
  // 表单 / 下拉框
  // ------------------------------------------------------------------
  function fillTypeOptions(select) {
    if (!select) return;
    const current = select.value;
    select.innerHTML = '';
    (DATA.nodes.types || []).forEach((t) => {
      if (t.selectable === false || t.legacy_ambiguous) return;
      const opt = document.createElement('option');
      opt.value = t.id;
      opt.textContent = t.name;
      select.appendChild(opt);
    });
    if (current) select.value = current;
  }

  function fillSelect(select, items, labelKey) {
    if (!select) return;
    const current = select.value;
    select.innerHTML = '';
    items.forEach((item) => {
      const opt = document.createElement('option');
      opt.value = item.id;
      opt.textContent = item[labelKey || 'name'] || item.id;
      select.appendChild(opt);
    });
    if (current && Array.from(select.options).some((o) => o.value === current)) select.value = current;
  }

  function buildForms() {
    fillTypeOptions(els.nodeType);
    fillTypeOptions(els.selNodeType);
    fillSelect(els.squad, DATA.squads || []);
    window.RunState.init(DATA.squads || []);
    fillSelect(els.ending, DATA.endings || []);
    els.relicList.innerHTML = (DATA.relics || []).map((r) => `
      <label class="check"><input type="checkbox" data-relic="${esc(r.id)}" value="${esc(r.id)}"> ${esc(r.name)} <span class="muted small">${esc((r.tags || []).join('/'))}</span></label>
    `).join('');
  }

  function fillEdge(edge) {
    els.edgeCells.value = String(edge.cells);
    els.edgeObserved.checked = !!edge.observed;
    const cellsStatus = edge.cellsStatus || "confirmed";
    const structureStatus = edge.structureStatus || "confirmed";
    if (els.edgeStatus) {
      els.edgeStatus.textContent = `结构：${structureStatus} · cells：${cellsStatus} · 来源：${edge.source || 'manual'}` +
        (cellsStatus !== "confirmed" ? "（未确认成本，不参与正式推荐）" : "");
    }
    if (els.btnConfirmEdge) {
      els.btnConfirmEdge.disabled = cellsStatus === "confirmed" && structureStatus === "confirmed";
    }
  }

  function renderOriginium() {
    const r = state.map.resource;
    const source = r.originiumSource === 'memory' ? '自动' : '手填';
    $('#originium-label').textContent = '源石锭' + (r.originiumKnown ? '（' + source + '）' : '');
    const brief = $('#mem-cash');
    if (brief) {
      brief.textContent = r.originiumKnown ? '源石锭 ' + r.originium + ' · ' : '';
      brief.title = source;
    }
  }

  function syncForm() {
    const m = state.map;
    els.ap.value = String(m.ap);
    els.layer.value = String(m.layer);
    els.difficulty.value = String(m.difficulty);
    els.riskMode.value = m.riskMode;
    els.huntMode.value = m.huntPolicy.mode;
    els.squad.value = m.squadId || '';
    els.ending.value = m.endingId || '';
    els.rOriginium.value = m.resource.originiumKnown ? String(m.resource.originium) : '';
    const sale = naturalSaleValue(m.memoryGoods);
    els.rSaleValue.readOnly = sale !== null;
    els.rSaleValue.value = sale ?? m.resource.saleValue ?? '';
    els.rSaleValue.placeholder = m.memoryGoods ? '缺价，补填总额' : '未读取，可补填';
    $('#sale-label').textContent = sale !== null ? '可售自然物（自动）' : '可售自然物估价';
    els.rHope.value = String(m.resource.hope);
    els.rLife.value = String(m.resource.life);
    els.rHunt.value = String(m.resource.huntCount);
    els.rGoods.value = (m.resource.goods || []).map((g) => g.name + ':' + g.uses).join(', ');
    const fl = m.flight || {};
    if (els.flightName) els.flightName.value = fl.name || '结构性原理';
    if (els.flightUses) els.flightUses.value = String(fl.uses || 0);
    if (els.flightAp) els.flightAp.value = String(fl.apCost ?? 1);
    if ($('#flight-reach')) $('#flight-reach').value = fl.reachKind || '';
    if ($('#flight-targets')) $('#flight-targets').value = (fl.targets || []).join(',');
    const saved = $('#mem-saved');
    if (saved) {
      saved.replaceChildren();
      const rows = [...(m.memoryGoods || []), ...(m.memoryRelics || [])].filter(Boolean);
      if (m.memoryGoods || m.memoryRelics) {
        const parts = [];
        if (m.memoryGoods) parts.push('零件箱 ' + m.memoryGoods.length +
          (Number.isInteger(m.memoryLimit) ? ' / ' + m.memoryLimit : ''));
        if (m.memoryRelics) parts.push('藏品 ' + m.memoryRelics.filter(r => r?.kind === 'relic').length);
        const view = document.createElement('details');
        const title = document.createElement('summary');
        const cash = document.createElement('span');
        cash.id = 'mem-cash';
        title.append(cash, parts.join(' · '));
        title.title = '展开查看估价和物品明细';
        view.append(title);
        window.ItemBook.summary(view, m);
        for (const item of rows) view.append(window.ItemBook.detail(item));
        saved.append(view);
      } else window.ItemBook.summary(saved, m);
    }
    renderOriginium();
    if (els.flightReserve) els.flightReserve.value = String(fl.hardReserve || 0);
    $('#flight-save').checked = fl.saveFlight!==false;
    if (els.flightKeep) els.flightKeep.value = fl.keepCost ?? '';
    if (els.flightCross) els.flightCross.checked = !!fl.crossLayer;
    Array.from(els.relicList.querySelectorAll('input[type=checkbox]')).forEach((cb) => {
      cb.checked = (m.relicIds || []).includes(cb.value);
      cb.parentElement.title = (DATA.relics || []).find(r=>r.id===cb.value)?.desc || '';
    });
    renderCurrentSelect();
    renderSelected();
  }

  function renderCurrentSelect() {
    const m = state.map;
    window.RunState.render(m);
    els.current.innerHTML = '<option value="">（未指定）</option>' +
      m.nodes.map((n) => `<option value="${esc(n.id)}">${esc(n.id)} · ${esc(typeName(n.type))}${n.completed ? ' · 已完成' : ''}</option>`).join('');
    els.current.value = m.current || '';
    if (!m.current) els.currentState.textContent = '未指定当前位置';
    else if (m.currentConfirmed) els.currentState.textContent = '✅ 已确认：' + m.current;
    else els.currentState.textContent = '⚠ 未确认：不输出可执行推荐';
    els.btnConfirmCurrent.disabled = !m.current || m.currentConfirmed;
    els.btnConfirmCurrent.hidden = !!m.currentConfirmed;
  }

  function eligibleLanding(n) {
    if (!n || n.id===state.map.current || n.completed || n.existsConfirmed===false ||
        ['completed','unknown','current'].includes(n.completionStatus)) return false;
    if (n.knowledgeReason==='game-fog')
      return n.existsConfirmed===true && n.typeStatus!=='confirmed' && n.completionStatus==='not-started';
    return n.confirmed && n.revealed && !n.type.startsWith('unknown');
  }

  function autoLanding() {
    const m = state.map, marks = m.endingMarks;
    if (m.layer !== 5 || !marks?.target || marks.layer !== 5) return null;
    const n = nodeById(marks.target);
    if (!eligibleLanding(n) || !n.revealed || !n.confirmed || n.knowledgeReason==='game-fog' ||
        n.type !== 'destiny_point' || n.completionStatus !== 'not-started') return null;
    const fourth = marks.prayer && !marks.pact;
    const flag = fourth ? 'ending4Prelude' : 'ending2Entry';
    return n[flag] && m.nodes.filter(r=>r[flag]).length === 1 ? n.id : null;
  }

  function endingHint() {
    const m = state.map, marks = m.endingMarks;
    if (!marks || marks.layer !== m.layer || m.layer < 1 || m.layer > 5) return '';
    const parts = [];
    if (marks.alpha && marks.beta) parts.push('双沙盘已齐');
    else if (marks.alpha) parts.push('已有沙盘 α');
    else if (marks.alpha === false && [2,3].includes(m.layer) && m.comboReserve !== false)
      parts.push(marks.beta ? '已有 β，缺沙盘 α' : '缺沙盘 α');
    else if (marks.beta) parts.push('已有沙盘 β');
    if (marks.pact) parts.push('已得祭日之契');
    else if (marks.prayer) parts.push('持有谒日之祈');
    else if (m.layer <= 2 && m.comboReserve !== false) {
      parts.push(marks.prayer === false && marks.pact === false ?
        (m.layer === 2 ? '未持有谒日之祈，必走险路尽头' : '未持有谒日之祈，优先险路尽头') : '前置藏品待核对');
    }
    if (nodeById(marks.fourth)?.ending4Prelude) parts.push('四结局前置 ' + marks.fourth);
    if (nodeById(marks.entry)?.ending2Entry) parts.push('二结局真入口 ' + marks.entry);
    return parts.length ? parts.join(' · ') + '。' : '';
  }

  function renderReserveControls() {
    const m = state.map, enabled = m.comboReserve !== false;
    const auto = autoLanding();
    $('#combo-reserve').checked = enabled;
    $('#combo-hint').textContent = endingHint() + (!enabled ? '组合预留已关闭。' :
      m.layer < 5 ? '留 1 次大飞时，另留 3 次移动，含远距和八向。' :
      auto ? (auto === m.endingMarks.fourth ? '拿契后重新读取。' : '按真入口规划。') :
      m.layer === 5 && eligibleLanding(nodeById(m.endingLanding)) ? '手动指定 ' + m.endingLanding + '，最后一次大飞仅用于该点。' :
      m.layer === 5 ? '未定位到下一落点。可重新读取或手动指定，最后一次大飞暂留。' :
      '已过五层，组合预留解除。');
    $('#landing-row').hidden = !enabled || m.layer !== 5 || !!auto;
    if (m.layer !== 5) return;
    const select = $('#ending-landing');
    select.replaceChildren(new Option('未指定 · 锁住最后一次大飞', ''));
    for (const n of m.nodes.filter(eligibleLanding))
      select.add(new Option(n.id + ' · ' + typeName(n.type), n.id));
    select.value = m.endingLanding || '';
    if (select.selectedIndex < 0) select.value = '';
    const selected = state.selected?.kind === 'node' && nodeById(state.selected.id);
    $('#pin-landing').disabled = !eligibleLanding(selected);
    $('#pin-landing').textContent = eligibleLanding(selected)
      ? '指定 ' + selected.id + ' 为结局落点' : '请选中存在已确认的未完成节点';
  }

  function carryText(c) {
    return '大飞 ' + c.big + ' · 远距 ' + c.line + ' · 八向 ' + c.near +
      (c.flex ? ' · 两用 ' + c.flex : '');
  }

  function renderReserveResult(result) {
    const box = $('#reserve-advice'), policy = result?.mobilityReserve;
    const early = result?.prayerExit;
    const sand = result?.sandRoute;
    box.hidden = !policy || (!early && !sand && !result.flight && !state.map.memoryGoods && result.meta.layer !== 5);
    if (box.hidden) return;
    const c = policy.initial, dest = policy.landing, fifth = result.meta.layer === 5;
    if (result.itinerary) {
      const stop = result.itinerary.checkpoint;
      const advice = stop===state.map.endingMarks?.entry ? '按回程路线抵达真入口 '+stop+'。' :
        stop===state.map.endingMarks?.fourth ? '前往 '+stop+' 拿契后重新读取。' :
        '先走到 '+stop+'，再读取当前局。';
      box.textContent = carryText(c) + '　' + advice;
      return;
    }
    let note = '';
    if (fifth) note = !dest ? (c.big ? '最后一次大飞锁定，等待指定结局落点。' : '请核对结局落点和机动。')
      : result.primary?.nodes.includes(dest) ? '已规划至结局落点 ' + dest
      : '推荐未到达 ' + dest + '，请检查落点、方向和行动力。';
    else if (!c.big) note = '没有可确认的大飞，优先补充。';
    else if (c.big === 1 && !c.covered) note = '机动不足，保住余量并补齐远距和八向。';
    else if (c.big === 2 && !c.covered) note = '其他移动不足，暂留 2 次大飞。';
    if (policy.automatic === 'fourth') {
      note += ' · 四结局前置，拿契后重新读取。';
      if (result.primary?.nodes.includes(dest) && result.primary.carry?.big === 0 && state.map.endingMarks?.entry)
        note += '到达后大飞用尽，请先核对能否回到真入口 ' + state.map.endingMarks.entry + '。';
    }
    if (policy.automatic === 'entry') note += ' · 二结局真入口';
    box.textContent = '二四连打　' + carryText(c) + (note ? '　' + note : '');
    function addTip(text) {
      if (!text) return;
      const line = document.createElement('div');
      line.textContent = text;
      box.prepend(line);
    }
    if (early) {
      const tip = {
        planned: (early.required ? '必走' : '优先') + '险路尽头 ' + early.target + ' · 留 10 源石锭选「帮助倒下的探险家同伴」。',
        unknown: '藏品读取不完整，先按普通路线规划。请重新读取当前局。',
        unlocated: '尚未确认险路尽头，揭开地图后重新读取。',
        'no-route': '暂未找到能到险路尽头的可执行路线，请核对行动力、通路和机动预留。'
      }[early.status];
      addTip(tip);
    }
    if (sand) {
      addTip({
        planned: sand.target + ' 线人与线索 · 选「我受雇于梅兰德」拿沙盘 α，随后重新读取。',
        conflict: '暂未找到兼顾 ' + sand.target + ' 和尽头的路线。先保谒日之祈，三层再找沙盘 α。',
        'no-route': '暂时走不到 ' + sand.target + ' 的沙盘 α 事件，请核对行动力和机动预留。',
        ambiguous: '多个不期而遇带有线索角标，请重新读取。',
        unlocated: '尚未定位沙盘 α 事件，揭开带角标的不期而遇后重新读取。'
      }[sand.status]);
    }
  }

  function renderSelected() {
    renderReserveControls();
    const sel = state.selected;
    els.selEmpty.hidden = !!sel;
    els.selNode.hidden = !(sel && sel.kind === 'node');
    els.selEdge.hidden = !(sel && sel.kind === 'edge');
    if (!sel) return;
    if (sel.kind === 'node') {
      const n = nodeById(sel.id);
      if (!n) { state.selected = null; els.selEmpty.hidden = false; els.selNode.hidden = true; return; }
      window.MapAtlas.markerControls($('#node-markers'), n);
      els.selNodeName.textContent = typeName(n.type);
      els.selNodeId.textContent = n.id;
      els.selNodeType.value = n.type;
      els.nRevealed.checked = n.revealed;
      els.nCompleted.checked = n.completed;
      els.nExists.checked = !!n.existsConfirmed;
      els.nCompletion.value = n.completionStatus || (n.completed ? 'completed' : 'unknown');
      els.nRepeatable.checked = n.repeatable;
      els.nIdeal.checked = n.idealSource;
      els.nLocked.checked = n.locked;
      if (els.btnMarkDomain) {
        els.btnMarkDomain.hidden = !(n.type === 'ideal_source' || n.idealSource);
      }
      els.selNodeMeta.textContent = [
        n.source === 'memory' ? '当前局读取 · ' + (n.label || typeName(n.type)) : n.source === 'screenshot' ? '识别来源，相似度 ' + n.similarity.toFixed(2) + (n.confirmed ? '（已确认）' : '（未确认）') : '手工节点',
        'knowledge=' + (n.knowledgeReason || 'legacy') + ' · exists=' + (n.existsConfirmed ? 'yes' : 'no')
          + ' · type=' + (n.typeStatus || 'legacy') + ' · completion=' + (n.completionStatus || 'legacy'),
        state.map.current === n.id ? (state.map.currentConfirmed ? '当前位置（已确认）' : '当前位置（未确认）') : '',
      ].filter(Boolean).join(' · ');
    } else {
      const edge = state.map.edges.find((e) => e.from === sel.from && e.to === sel.to);
      if (!edge) { state.selected = null; els.selEdge.hidden = true; els.selEmpty.hidden = false; return; }
      els.selEdgePair.textContent = edge.from + ' — ' + edge.to;
      fillEdge(edge);
    }
  }

  // ------------------------------------------------------------------
  // 渲染
  // ------------------------------------------------------------------
  const SVG_NS = 'http://www.w3.org/2000/svg';

  // The shortest path contains both ends of the tunnel. Fold the zero-cost
  // crossing into the entrance step to match the main recommendation.
  function tunnelPreview(exit) {
    if (!exit?.teleports?.length) return null;
    const nodes = exit.path, steps = [];
    for (let i=1;i<nodes.length;i++) {
      const from=nodes[i-1], to=nodes[i];
      if (exit.teleports.some(t=>t.from===from && t.to===to)) {
        if (!steps.length || steps.at(-1).teleportTo) steps.push({from,nodeId:from,stage:'after'});
        steps.at(-1).teleportTo=to;
      } else steps.push({from,nodeId:to,stage:'after'});
    }
    return {nodes,steps};
  }

  function renderMap() {
    const m = state.map;
    els.layerEdges.innerHTML = '';
    els.layerNodes.innerHTML = '';
    const preview = state.result?.exploration?.[state.exploreIndex];
    const route = preview || state.result?.primary;
    const firstMove = nextStep.render(route);
    let trip = firstMove || (state.exitOverlay ? tunnelPreview(state.result?.meta?.exit) : !preview && state.result?.itinerary);
    // Reuse the numbered itinerary overlay so item jumps between disconnected
    // nodes do not disappear from the early ending route.
    if (!state.exitOverlay && !trip && route && (preview || state.result.sandRoute?.status === 'planned' ||
        state.result.prayerExit?.status === 'planned' || route.steps?.some(s=>s.teleportTo))) {
      trip = {nodes:route.nodes, steps:route.steps.map((s,i)=>({...s,from:route.nodes[i]}))};
    }
    const primaryPath = trip ? [] : state.exitOverlay || route?.nodes || [];
    const highlight = new Set(trip?.nodes || primaryPath);
    for (const step of trip?.steps || []) if (step.teleportTo) highlight.add(step.nodeId);

    // 实托邦范围：优先画模型给的边界折线；没有边界就只高亮受影响节点
    const domain = m.idealDomain;
    const domainIds = new Set(Array.isArray(domain && domain.affected) ? domain.affected.map(String) : []);
    window.MapAtlas.drawDomain(els.layerEdges,m,domainIds);
    if (domain && Array.isArray(domain.boundary) && domain.boundary.length >= 3) {
      const poly = document.createElementNS(SVG_NS, 'polygon');
      poly.setAttribute('points', domain.boundary
        .map((p) => `${clamp(num(p.x, 0), 0, 1) * 1000},${clamp(num(p.y, 0), 0, 1) * 640}`)
        .join(' '));
      poly.setAttribute('class', 'ideal-domain');
      poly.setAttribute('pointer-events', 'none');
      els.layerEdges.appendChild(poly);
    }

    m.edges.forEach((edge) => {
      const a = nodeById(edge.from); const b = nodeById(edge.to);
      if (!a || !b) return;
      const x1 = a.x * 1000; const y1 = a.y * 640; const x2 = b.x * 1000; const y2 = b.y * 640;
      const onPath = primaryPath.some((id, idx) => idx > 0 && ((primaryPath[idx - 1] === edge.from && id === edge.to) || (primaryPath[idx - 1] === edge.to && id === edge.from)));
      const line = document.createElementNS(SVG_NS, 'line');
      line.setAttribute('x1', x1); line.setAttribute('y1', y1);
      line.setAttribute('x2', x2); line.setAttribute('y2', y2);
      line.setAttribute('class', 'edge' + (onPath && state.exitOverlay ? ' edge-exit-preview' : onPath ? ' edge-on-path' : '') + (edge.observed === false ? ' edge-unobserved' : ''));
      line.dataset.from = edge.from; line.dataset.to = edge.to;
      line.dataset.kind = 'edge';
      els.layerEdges.appendChild(line);
      if (edge.cells > 1) {
        const label = document.createElementNS(SVG_NS, 'text');
        label.setAttribute('x', (x1 + x2) / 2); label.setAttribute('y', (y1 + y2) / 2 - 6);
        label.setAttribute('class', 'edge-label');
        label.setAttribute('text-anchor', 'middle');
        label.textContent = edge.cells + '格';
        els.layerEdges.appendChild(label);
      }
    });

    window.Itinerary.draw(els.layerEdges, m, trip);
    const columns = [...new Set(m.nodes.filter(n=>n.gridXY).map(n=>n.x))].sort((a,b)=>a-b);
    const tight = columns.some((x,i)=>i && (x-columns[i-1])*1000 < 74);
    m.nodes.forEach((node) => {
      const cx = node.x * 1000; const cy = node.y * 640;
      const g = document.createElementNS(SVG_NS, 'g');
      const classes = ['node'];
      if (tight && node.gridXY) classes.push('tight-grid');
      const segment = trip?.steps.find(s => s.nodeId === node.id) ||
        trip?.steps.find(s => s.teleportTo === node.id);
      if (segment) classes.push(segment.stage === 'after' ? 'trip-after' : 'trip-before');
      else if (trip?.alternative?.nodes.includes(node.id)) classes.push('trip-alt');
      if (node.completed) classes.push('node-completed');
      if (!node.revealed) {
        classes.push('node-fog');
        if (node.unknownKind) classes.push('fog-' + node.unknownKind);
      }
      if (node.idealSource) classes.push('node-ideal');
      if (node.idealDomain || domainIds.has(String(node.id))) classes.push('node-in-domain');
      if (typeEntry(node.type) && typeEntry(node.type).category === 'exit') classes.push('node-exit');
      if (state.map.current === node.id) classes.push(state.map.currentConfirmed ? 'node-current' : 'node-current-unconfirmed');
      if (state.selected && state.selected.kind === 'node' && state.selected.id === node.id) classes.push('node-selected');
      if (highlight.has(node.id)) classes.push('node-on-route');
      g.setAttribute('class', classes.join(' '));
      g.dataset.id = node.id;
      g.dataset.kind = 'node';
      g.setAttribute('tabindex', '0');
      const tunnels = state.result?.meta?.tunnels;
      const paired = tunnels && Object.hasOwn(tunnels,node.id) ? tunnels[node.id] : null;
      const tunnelHint = segment?.teleportTo ? (segment.nodeId===node.id
        ? '入口，传送至 '+segment.teleportTo : '落点，从 '+segment.nodeId+' 传送到此')
        : paired ? '对端 '+paired+'，传送不另扣 AP' : '';
      if (node.source === 'memory' || tunnelHint) {
        const tip = document.createElementNS(SVG_NS, 'title');
        tip.textContent = node.id + ' · ' + (node.label || typeName(node.type)) + (tunnelHint?' · '+tunnelHint:'');
        g.appendChild(tip);
      }

      const halo = document.createElementNS(SVG_NS, 'circle');
      halo.setAttribute('cx', cx); halo.setAttribute('cy', cy); halo.setAttribute('r', 26);
      halo.setAttribute('class', 'node-halo');
      g.appendChild(halo);

      const circle = document.createElementNS(SVG_NS, 'circle');
      circle.setAttribute('cx', cx); circle.setAttribute('cy', cy); circle.setAttribute('r', node.unlabeledDot && node.source === 'memory' ? 10 : 21);
      circle.setAttribute('fill', node.revealed ? typeColor(node.type) : '#2b313c');
      circle.setAttribute('class', 'node-dot');
      g.appendChild(circle);

      if (node.completed && !node.unlabeledDot) {
        const slash = document.createElementNS(SVG_NS, 'path');
        slash.setAttribute('d', `M ${cx - 14} ${cy + 14} L ${cx + 14} ${cy - 14}`);
        slash.setAttribute('class', 'node-slash');
        g.appendChild(slash);
      }

      const label = document.createElementNS(SVG_NS, 'text');
      label.setAttribute('x', cx); label.setAttribute('y', cy + 4);
      label.setAttribute('text-anchor', 'middle');
      label.setAttribute('class', 'node-label');
      label.textContent = node.unlabeledDot ? '' : (node.revealed ? shortName(node.type) : '?');
      g.appendChild(label);
      if(!node.unlabeledDot) window.MapAtlas.decorate(g,node,cx,cy);
      g.setAttribute('aria-label',node.id+' '+(node.revealed ? typeName(node.type) : '未知节点')+(tunnelHint?' · '+tunnelHint:''));
      if (tunnelHint) g.dataset.tunnelHint=tunnelHint;

      const name = document.createElementNS(SVG_NS, 'text');
      name.setAttribute('x', cx); name.setAttribute('y', cy + 38);
      name.setAttribute('text-anchor', 'middle');
      name.setAttribute('class', 'node-name');
      name.textContent = node.source === 'memory' && node.label && !node.unlabeledDot && !node.revealed ? node.label + '？' : node.unlabeledDot ? '' : (node.revealed ? typeName(node.type) : (node.unknownKind === 'combat' ? '未知·凶戾' : node.unknownKind === 'event' ? '未知·诡秘' : '未知'));
      g.appendChild(name);
      if (tight && node.gridXY && name.textContent.length >= 4)
        name.style.fontSize = (name.textContent.length >= 5 ? 11 : 12) + 'px';

      window.MapAtlas.badges(g,node,cx,cy);
      window.MapAtlas.fieldLabel(g,node,cx,cy,m.nodes);
      els.layerNodes.appendChild(g);
    });

    const occupied=m.nodes.filter(n=>window.NodeMarkers.active(n,'roamer'));
    const warning=$('#marker-advice');
    warning.hidden=!occupied.length;
    warning.textContent=occupied.length ? '流窜“居民”在 '+occupied.map(n=>n.id).join('、')+
      '。路线未计入占领阻挡，移动后请重新读取。' : '';
    els.mapSummary.textContent = `${m.nodes.length} 节点 / ${m.edges.length} 通路` + (m.current ? ` · 当前 ${m.current}` : '');
  }

  function fmtScore(v) { return Number(v).toFixed(2); }

  // Use the solver's totals, since later moves can cost more than the first charge.
  function routeMetrics(route) {
    const hasWeight = Number.isFinite(route.movementWeight);
    const label = hasWeight ? '路线收益' : '启发式评分';
    const weight = hasWeight
      ? `<span class="route-weight" title="仅比较同一路线的走法，越低越省。步行代价为 0。">移动代价 <b>${fmtScore(route.movementWeight)}</b></span>`
      : '';
    return `<div class="route-metrics"><span class="score" title="启发式收益评分，未校准"><span class="score-unit">${label}</span> ${fmtScore(route.score)}</span>${weight}</div>`;
  }

  function stepWeight(step) {
    if (!step.item || !Number.isFinite(step.movementWeight)) return '';
    const amount = '代价 ' + fmtScore(step.movementWeight);
    if (!step.keepReason) return ` <span class="step-weight">${amount}</span>`;
    const why = esc(step.keepReason);
    return ` <details class="step-weight"><summary title="${why}">${amount}</summary><span>${why}</span></details>`;
  }

  function endBadge(route) {
    if (route.endKind === 'exit') return '<span class="badge badge-exit">离层</span>';
    if (route.endKind === 'hunt') return '<span class="badge badge-hunt">将触发追猎</span>';
    return '<span class="badge">停在 ' + route.apLeft + ' AP</span>';
  }

  function pathText(route) {
    return (route.nodes || []).map((id,i,ids)=>{
      const step = route.steps?.[i-1];
      if (!step?.teleportTo) return id;
      const entry = step.nodeId === ids[i-1] ? '再访' : step.nodeId;
      return entry + ' ⇢ 传送至 ' + step.teleportTo;
    }).join(' → ');
  }

  function tunnelLink(id,role) {
    return '<button type="button" class="mem-target" data-target="'+esc(id)+
      '" title="在地图上选中密道'+role+'">'+esc(id)+'</button>';
  }

  let journal;
  function renderRouteCard(route, label, cls, exploreIndex = null) {
    if (!route) return `<div class="empty muted small">${esc(label)}：暂无可达方案</div>`;
    const classBadge = exploreIndex !== null
      ? '<button type="button" class="explore-toggle" data-index="'+exploreIndex+
        '" aria-controls="map" aria-pressed="false" aria-label="预览探索方案 '+(exploreIndex+1)+'">查看路线</button>'
      : route.routeClass === 'conditional'
      ? '<span class="badge badge-cond">条件</span>'
      : route.routeClass === 'exploration'
        ? '<span class="badge badge-cond">探索 · 估计收益</span>'
        : route.routeClass === 'infeasible' ? '<span class="badge badge-bad">不可行</span>' : '';
    const steps = (route.steps || []).map((s) => {
      const at=state.map.nodes.find(n=>n.id===s.nodeId);
      const label=at?.ending4Prelude?' · 四结局前置':at?.ending2Entry?' · 二结局真入口':
        state.map.comboReserve!==false && state.map.layer===5 && state.map.endingLanding===s.nodeId
        ?' · 指定结局落点':at?.ending2Clue?' · 二结局前置':at?.idealSource?' · 理想源':'';
      const mode = s.mode === 'item'
        ? `使用${esc(s.item || '加工品')}${s.usesBefore != null ? `（${s.usesBefore}→${s.usesAfter} 次）` : ''}`
        : (s.mode === 'exit' || s.kind === 'exit') ? '离层' :
          (s.mode === 'reenter' || s.kind === 'reenter') ? '原地再访' : '步行';
      const location = s.teleportTo
        ? '曲折密道入口 '+tunnelLink(s.nodeId,'入口')+' → 传送至 '+tunnelLink(s.teleportTo,'落点')
        : `<span class="mono">${esc(s.nodeId)}</span> ${esc(s.name || s.typeId)}`;
      return `
      <li>${location}${label} <span class="tag-mode">${mode}</span> <span class="muted">${route.rewardBasis !== 'confirmed' ? '~' : '+'}${Number(s.value).toFixed(2)} · ${s.cost} AP</span>${stepWeight(s)}${s.apRefund ? ` <span class="refund">返还 +${s.apRefund} AP</span>` : ''}${(s.inventoryNotes || []).map(note=>'<span class="item-effect">'+esc(note)+'</span>').join('')}</li>
    `;
    }).join('');
    const constraints = (route.constraints || []).filter((c) => c.status !== 'satisfied').map((c) => `<li class="tiny muted">约束 ${esc(c.id)}：${esc(c.status)}（${esc(c.evidence || '')}）</li>`).join('');
    return `
      <article class="card ${cls || ''}">
        <div class="card-head">
          <span class="card-label">${esc(route.label || label || '')}</span>
          ${classBadge}
          ${endBadge(route)}
        </div>
        ${routeMetrics(route)}
        ${route.reason ? `<p class="reason">${esc(route.reason)}</p>` : ''}
        ${((route.notes || []).length || (route.premises || []).length) ? `<ul class="card-notes">${(route.notes || []).map((n) => `<li>${esc(n)}</li>`).join('')}${(route.premises || []).map((p) => `<li>前提：${esc(p.reason || p.type)}（节点 ${esc(p.node)}）</li>`).join('')}</ul>` : ''}
        ${route.carry && (state.map.memoryMoves?.length || state.map.flight?.uses) ?
          '<div class="tiny carry-left">路线结束剩余　'+carryText(route.carry)+'</div>' : ''}
        ${journal?.route(route.economy)||''}
        ${journal?.evidence(route.history)||''}
        <ol class="steps">${steps}</ol>
        ${constraints ? `<ul class="card-constraints">${constraints}</ul>` : ''}
      </article>`;
  }

  // 缺失项清单：只显示“还缺什么”，不替用户确认任何出口/迷雾/完成态/边格数。
  // 有可执行推荐时，这些只是“其他待核对信息”，不能写成阻塞当前推荐的前提。
  function renderPrerequisites(result) {
    const box = els.prereq;
    if (!box) return;
    const prereq = (result && result.prerequisites) || null;
    const missing = (prereq && prereq.missing) || [];
    if (!result || !missing.length) {
      box.hidden = true;
      box.innerHTML = '';
      box.classList.remove('is-info');
      return;
    }
    const executable = !!(prereq && prereq.executable);
    const rows = missing.map((m) => {
      const samples = (m.samples || []).slice(0, 5)
        .map((s) => (s.node ? s.node : `${s.from}→${s.to}`));
      return `<li><b>${esc(m.label)}</b>：${esc(m.detail)}`
        + (samples.length ? ` <span class="mono tiny">${esc(samples.join('、'))}</span>` : '')
        + '</li>';
    }).join('');
    box.hidden = false;
    box.classList.toggle('is-info', executable);
    const expanded = !!box.querySelector('details[open]');
    box.innerHTML = '<details' + (expanded ? ' open' : '') + '><summary class="prereq-head">' +
      (executable ? '可选核对' : '地图待核对') + ' · ' + missing.length + ' 项</summary><ul>' + rows + '</ul></details>';
  }

  function renderFlight(flight) {
    if (!els.flightBlock) return;
    if (!flight) {
      els.flightBlock.hidden = true;
      els.flightBody.innerHTML = '';
      return;
    }
    const item = (flight.items || [])[0] || {};
    const decisionText = { use: '主路线使用', keep: '主路线保留', conditional: '条件输出（不可执行推荐）', 'no-route': '无可执行动作' }[flight.decision] || flight.decision;
    const walk = flight.walkBest;
    const best = flight.itemBest;
    const fmt = (r) => {
      if (!r) return '无';
      const weight = Number.isFinite(r.movementWeight) ? ' · 代价 ' + fmtScore(r.movementWeight) : '';
      return `${weight ? '收益' : '评分'} ${fmtScore(r.score)}${weight} · ${esc(pathText(r))}`;
    };
    const nextRows = (state.result && state.result.next || []).slice(0, 3).map((n) => {
      const mode = n.mode === 'item' ? `使用${n.item || item.name}` : n.mode === 'reenter' ? '原地再访' : '步行';
      const jump = n.teleportTo ? ' → 传送至 '+esc(n.teleportTo) : '';
      return `<li>${esc(mode)} → <span class="mono">${esc(n.nodeId || '')}</span>${jump}（${n.cost} AP）</li>`;
    }).join('');
    els.flightBlock.hidden = false;
    const price = r => r.configured && Number.isFinite(r.movementWeight) ? r.movementWeight : Infinity;
    const items = [...(flight.items || [])].sort((a,b) => price(a) - price(b));
    const details = items.map(r => {
      const weight = Number.isFinite(price(r)) ? ` <span class="single-cost">代价 ${fmtScore(r.movementWeight)}</span>` : '';
      const scope = r.rangeLabel || ({list:'指定节点', byFrom:'按起点计算', any:'全图非出口'})[r.reach?.kind] || '范围待核实';
      const targets = r.currentTargets || [];
      const role = {big:'大飞',line:'远距',near:'八向',flex:'两用'}[r.carryRole];
      const origin = (r.source === 'memory' ? '读取' : '手动') + (role ? ' · ' + role : '');
      const costs = r.freeNow ? '0 AP（果腹）' : (r.apCost ?? '?') + ' AP';
      const info = !r.configured ? '缺少参数，暂不规划' : targets.length
        ? targets.map(id => '<button type="button" class="mem-target" data-target="' + esc(id) + '">' + esc(id) + '</button>').join('')
        : '当前没有符合条件的目标';
      return `<div class="mem-compare"><b>${esc(r.name)}</b>${weight} · 可用 ${esc(String(r.uses ?? '?'))} 次 · ${esc(costs)}${r.breakOnUse ? ' · 用后损毁' : ''}
        <div>${esc(scope)} · ${origin} · 预留 ${esc(String(r.hardReserve || 0))} 次${r.saveFlight?' · 已计前四层额外代价':''}</div>
        <div class="muted">${info}</div></div>`;
    }).join('');
    els.flightBody.innerHTML = `
      ${details}
      <p><b>${esc(decisionText)}</b></p>
      <p>步行最佳：${fmt(walk)}<br>加工品最佳：${fmt(best)}</p>
      ${nextRows ? `<ul>${nextRows}</ul>` : ''}
      ${(flight.reasons || []).length ? `<ul>${flight.reasons.map((r) => `<li>${esc(r)}</li>`).join('')}</ul>` : ''}
      `;
  }

  // Previews are visual only. Keep the recommendation used by the journal intact.
  function setRoutePreview(index = null, exitPath = null) {
    state.exploreIndex = index;
    state.exitOverlay = exitPath;
    nextStep.resetAlternative();
    const previewing = index !== null;
    $('#map-title').textContent = previewing ? '探索方案 ' + (index + 1) : '主地图';
    $('#explore-back').hidden = !previewing;
    for (const button of els.explorationList.querySelectorAll('.explore-toggle')) {
      const selected = index === Number(button.dataset.index);
      button.closest('.card-explore').classList.toggle('is-preview', selected);
      button.setAttribute('aria-pressed', String(selected));
      button.textContent = selected ? '预览中' : '查看路线';
    }
    const walk = $('#walk-exit button');
    if (walk) {
      walk.textContent = exitPath ? '返回推荐路线' : '查看最短通路';
      walk.setAttribute('aria-pressed', String(!!exitPath));
    }
    renderMap();
  }

  function renderExitDistance(meta) {
    const box = $('#walk-exit');
    if (!box) return;
    const info = meta.exit;
    const path = info?.path || [];
    box.hidden = true;
    box.replaceChildren();
    const sand = state.result?.sandRoute;
    if ((sand?.status === 'planned' && !path.includes(sand.target)) ||
        (state.result?.prayerExit?.required && !state.result.primary)) return;
    if (path.length < 2 || !state.map.currentConfirmed || state.map.exited ||
        path[0] !== state.map.current || !Number.isInteger(info.distance)) return;
    const nodes = path.map(nodeById);
    if (nodes.some(n => !n)) return;
    const goal = nodes[nodes.length - 1];
    const fog = nodes.slice(1).filter(n => n.knowledgeReason === 'game-fog').length;
    const diff = meta.ap - info.distance;
    const budget = diff < 0 ? '差 ' + (-diff) + ' AP' : '余 ' + diff + ' AP';
    const line = document.createElement('strong');
    const transfers = (info.teleports || []).map(t=>t.from+' → 传送至 '+t.to);
    line.textContent = (transfers.length ? '经密道至' : '步行至') + typeName(goal.type) + ' · 最短 ' +
      info.distance + (transfers.length ? ' AP' : ' 格');
    const details = document.createElement('div');
    details.className = 'tiny muted';
    details.textContent = (transfers.length ? transfers.join('，')+'，传送不另扣 AP · ' : '仅按格数计算，') +
      budget + (fog ? ' · 途经 ' + fog + ' 个迷雾点' : '') + ' · 未计事件与加工品';
    const action = document.createElement('button');
    action.className = 'btn btn-small';
    action.textContent = '查看最短通路';
    action.setAttribute('aria-pressed', 'false');
    action.onclick = () => setRoutePreview(null, state.exitOverlay ? null : path);
    box.append(line, details, action);
    box.hidden = false;
  }

  function renderConceptResult(result) {
    const box = $('#concept-advice');
    const concepts = result?.movementConcepts || [];
    box.replaceChildren();
    box.hidden = !concepts.length;
    if (box.hidden) return;
    const summary = document.createElement('strong');
    const total = (result.primary?.steps || []).reduce((v, s) => v + (s.conceptBonus || 0), 0);
    summary.textContent = '概念体加权' + (total ? ' · 主路线已计 +' + total + ' 分' : ' · 仅加工品抵达加分');
    box.append(summary);
    for (const c of concepts) {
      const line = document.createElement('div');
      const targets = c.targets.length === 0 ? ' · 暂无已确认目标' :
        c.targets.length <= 3 ? ' · ' + c.targets.join('、') : ' · 已确认 ' + c.targets.length + ' 处';
      line.textContent = c.name + ' ×' + c.copies + ' → ' + c.target + ' +' + c.bonus + ' 分'
        + (c.once ? '（限一次）' : '') + targets;
      box.append(line);
    }
    if (concepts.some(c => c.copies > 1 && c.id !== 'rogue_6_scrap_P_01')) {
      const caveat = document.createElement('div');
      caveat.className = 'muted';
      caveat.textContent = '同名效果按件估分，叠加数量待实测。';
      box.append(caveat);
    }
  }

  function renderResults(result, failure = '') {
    nextStep.setStatus('', failure);
    renderReserveResult(result);
    renderConceptResult(result);
    window.Itinerary.render($('#itinerary-advice'), result?.itinerary, state.map);
    state.result = result;
    $('#route-method').hidden = ![result?.primary, result?.exploration?.[0], result?.conditional?.[0], result?.conditionalExit]
      .some(route => Number.isFinite(route?.movementWeight));
    const meta = (result && result.meta) || {};
    renderExitDistance(meta);
    els.resultMeta.textContent = result ? '第 ' + meta.layer + ' 层 · ' + meta.ap + ' AP · ' +
      (meta.riskMode === 'conservative' ? '离层优先' : '收益优先') +
      (meta.exit?.known ? (meta.exit.distance == null ? ' · 通路待核' : '') : ' · 出口未知') : '';
    if (!result) {
      els.blocked.hidden = true;
      if (els.prereq) { els.prereq.hidden = true; els.prereq.innerHTML = ''; }
      els.primary.innerHTML = '<div class="empty muted small">编辑地图或点「规划」</div>';
      els.alternative.innerHTML = '';
      els.routes.innerHTML = '';
      els.explorationList.replaceChildren();
      els.explorationBlock.hidden = true;
      els.conditionalList.replaceChildren();
      els.conditionalBlock.hidden = true;
      els.warnings.innerHTML = '';
      if (els.flightBlock) { els.flightBlock.hidden = true; els.flightBody.innerHTML = ''; }
      setRoutePreview();
      return;
    }
    // 每次规划先清空阻断提示，避免上一次的旧文本残留在页面上
    els.blocked.hidden = true;
    els.blocked.textContent = '';
    if (result.blocked === 'current-unconfirmed') {
      els.blocked.hidden = false;
      els.blocked.textContent = '请重新读取当前局，或在左侧确认当前位置。';
    } else if (result.blocked === 'no-legal-route') {
      const counts = result.meta?.routeCounts || {};
      els.blocked.hidden = false;
      els.blocked.textContent = result.prayerExit?.required ? '二层必须经过险路尽头。暂未找到符合条件的路线。'
        : result.exploration?.length ? '暂无确定路线，可参考下方探索方案。'
        : (counts.conditional || result.conditionalExit) ? '路线条件待核实，请查看下方条件方案。'
        : result.mobilityReserve?.limited ? '按二四连打预留后暂无路线，请核对库存和可走通路。'
        : '暂无可走路线，请检查行动力、通路和离层目标。';
    } else if (result.blocked) {
      els.blocked.hidden = false;
      els.blocked.textContent = '规划被阻止：' + result.blocked;
    } else {
      els.blocked.hidden = true;
    }
    renderPrerequisites(result);
    renderFlight(result.flight);
    els.primary.innerHTML = result.primary ? renderRouteCard(result.primary, '主推荐', 'card-primary') : '';
    els.alternative.innerHTML = result.alternative ? renderRouteCard(result.alternative, '不同首步备选', 'card-alt') : '';
    els.routes.innerHTML = (result.routes || []).map((r, i) => `
      <div class="route-row">
        <span class="route-rank">${i + 1}</span>
        <span class="route-score" title="路线收益">${fmtScore(r.score)}${Number.isFinite(r.movementWeight) ? `<small>代价 ${fmtScore(r.movementWeight)}</small>` : ''}</span>
        ${endBadge(r)}
        <span class="route-nodes mono small" title="${esc(pathText(r))}">${esc(pathText(r))}</span>
      </div>`).join('') || '<div class="empty muted small">暂无路线</div>';
    const exploration = result.exploration || [];
    els.explorationBlock.hidden = exploration.length === 0;
    els.explorationList.innerHTML = exploration.map((r,i) =>
      renderRouteCard(r, '探索方案 ' + (i+1), 'card-explore', i)).join('');
    let conditional = result.conditional || [];
    const condExit = result.conditionalExit;
    if (condExit) {
      conditional = [condExit, ...conditional.filter((r) => JSON.stringify(r.nodes) !== JSON.stringify(condExit.nodes))];
    }
    els.conditionalBlock.hidden = conditional.length === 0;
    els.conditionalList.innerHTML = conditional.map((r) =>
      renderRouteCard(r, condExit && JSON.stringify(r.nodes) === JSON.stringify(condExit.nodes)
        ? '条件出口路线' : '条件方案', 'card-cond')).join('');
    const warns = (result.warnings || []).map((w) => `<li>${esc(w)}</li>`).join('');
    els.warnings.innerHTML = warns || '<li class="muted">暂无提示</li>';
    setRoutePreview();
  }

  // ------------------------------------------------------------------
  // 规划
  // ------------------------------------------------------------------
  function buildStatePayload() {
    const m = state.map;
    return {
      schemaVersion: 2,
      layer: m.layer, ap: m.ap, difficulty: m.difficulty, riskMode: m.riskMode,
      huntPolicy: { mode: m.huntPolicy.mode },
      comboReserve: m.comboReserve !== false,
      endingMarks: m.endingMarks || null,
      endingLanding: m.layer === 5 && eligibleLanding(nodeById(m.endingLanding)) ? m.endingLanding : null,
      squadId: m.squadId, endingId: m.endingId, relicIds: Array.from(new Set([...(m.relicIds || []), ...(m.memoryRelicIds || [])])),
      goal: m.goal, current: m.current, currentConfirmed: m.currentConfirmed,
      resource: {...m.resource, inventoryKnown:Array.isArray(m.memoryGoods)}, civilization: m.civilization, observation: m.observation,
      constraints: m.constraints || [], endingProgress: m.endingProgress || {},
      exited: !!m.exited, nextLayerApDelta: m.nextLayerApDelta || 0,
      revision: state.revision,
      nodes: m.nodes.map((n) => ({ ...n })),
      edges: m.edges.map((e) => ({ ...e })),
      economy: journal?.settings(),
      useHistory: $('#hist-use').checked, previewHistory: true, historySide: $('#hist-side').checked,
      ownedParts: (m.memoryGoods || []).filter(Boolean).map(r=>({id:r.id,key:r.key,value:r.value,
        remainingUses:r.remainingUses,used:r.used,count:r.count})),
      movementItems: (() => {
        const f = m.flight || {};
        const uses = clamp(int(f.uses, 0), 0, 9);
        const moves = (m.memoryMoves || []).filter(r => r && r.name).map(r=>
          r.autoRule ? {...r,saveFlight:f.saveFlight!==false,
            ...(r.id==='rogue_6_scrap_M_11' ? {hardReserve:clamp(int(f.hardReserve,0),0,9)} : {})} : r);
        if (!f.name || uses <= 0 || moves.some(r=>r.name===f.name && r.id==='rogue_6_scrap_M_11')) return moves;
        return [...moves, {
          name: String(f.name).slice(0, 24),
          uses,
          apCost: clamp(int(f.apCost, 1), 0, 5),
          reach: f.reachKind === 'any' ? { kind: 'any' } : f.reachKind === 'list'
            ? {kind:'list', ids:(f.targets || []).filter(id => m.nodes.some(n => n.id === id))} : null,
          crossLayer: !!f.crossLayer,
          ...(Number.isFinite(f.keepCost) ? {keepCost: clamp(f.keepCost, 0, 5)} : {}),
          highValueGain: Math.max(0, Math.min(50, Number(f.highValueGain) || 0)),
          hardReserve: clamp(int(f.hardReserve, 0), 0, 9),
          source: 'manual',
        }];
      })(),
      pendingNodes: (m.pendingNodes || []).map((n) => ({ ...n })),
      pendingEdges: (m.pendingEdges || []).map((e) => ({ ...e })),
    };
  }

  function schedulePlan() {
    clearTimeout(state.planTimer);
    nextStep.setStatus('正在规划…');
    state.planTimer = setTimeout(() => runPlan({ silent: true }), 220);
  }

  async function runPlan(opts) {
    if (!state.dataReady) return;
    clearTimeout(state.planTimer);
    const seq = ++state.planSeq;
    const requestRevision = state.revision;
    nextStep.setStatus('正在规划…');
    const started = performance.now();
    setStatus('规划中…');
    try {
      const res = await fetch('/api/plan', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ state: buildStatePayload(), topK: 3, nextK: 2 }),
      });
      const json = await res.json();
      if (seq !== state.planSeq || requestRevision !== state.revision) return;
      if (!res.ok) throw new Error(json.error || ('HTTP ' + res.status));
      state.result = json;
      const planMs = Math.round(performance.now() - started);
      const renderStart = performance.now();
      renderResults(json);journal?.refresh();
      const renderMs = Math.round(performance.now() - renderStart);
      state.timing = { ...(state.timing || {}), planMs, renderMs };
      els.timing.textContent = `规划 ${planMs} ms · 渲染 ${renderMs} ms` +
        (state.timing.transferMs ? ` · 传输 ${state.timing.transferMs} ms` : '');
      setStatus(`规划完成 · ${(json.routes || []).length} 条路线 · ${planMs} ms`);
      if (!opts || !opts.silent) saveMap();
    } catch (err) {
      if (seq !== state.planSeq || requestRevision !== state.revision) return;
      setStatus('规划失败');
      renderResults(null, '规划失败，请重试');
      els.blocked.hidden = false;
      els.blocked.textContent = '规划失败：' + err.message;
      toast('规划失败：' + err.message, true);
    }
  }

  // ------------------------------------------------------------------
  // 编辑操作
  // ------------------------------------------------------------------
  function setMode(mode) {
    state.mode = mode;
    state.linkFrom = null;
    document.querySelectorAll('.mode-btn').forEach((b) => b.classList.toggle('is-active', b.dataset.mode === mode));
    els.map.style.cursor = mode === 'add' ? 'crosshair' : mode === 'link' ? 'cell' : 'default';
  }

  function select(obj) {
    state.selected = obj;
    if (obj?.kind === 'node') fogPanel?.focus(nodeById(obj.id));
    renderSelected();
    renderMap();
  }

  function addNodeAt(nx, ny) {
    const type = els.nodeType.value;
    const node = normalizeNode({ id: uid(), x: clamp(nx, 0.02, 0.98), y: clamp(ny, 0.03, 0.97), type, revealed: type !== 'unknown' });
    state.map.nodes.push(node);
    touch();
    select({ kind: 'node', id: node.id });
    renderCurrentSelect();
    saveMap();
    schedulePlan();
  }

  function removeNode(id) {
    state.map.nodes = state.map.nodes.filter((n) => n.id !== id);
    state.map.edges = state.map.edges.filter((e) => e.from !== id && e.to !== id);
    if (state.map.current === id) { state.map.current = null; state.map.currentConfirmed = false; }
    if (state.map.endingLanding === id) state.map.endingLanding = null;
    if (state.selected && state.selected.kind === 'node' && state.selected.id === id) state.selected = null;
    touch();
    renderAll();
    saveMap();
    schedulePlan();
  }

  function toggleEdge(a, b) {
    if (a === b) return;
    let from = a; let to = b;
    if (from > to) { const t = from; from = to; to = t; }
    const idx = state.map.edges.findIndex((e) => e.from === from && e.to === to);
    if (idx >= 0) state.map.edges.splice(idx, 1);
    else state.map.edges.push({ from, to, cells: 1, observed: true });
    touch();
    renderMap();
    saveMap();
    schedulePlan();
  }

  function onNodeClick(id) {
    if (state.mode === 'delete') { removeNode(id); return; }
    if (state.mode === 'link') {
      if (!state.linkFrom) { state.linkFrom = id; select({ kind: 'node', id }); }
      else if (state.linkFrom === id) { state.linkFrom = null; }
      else { toggleEdge(state.linkFrom, id); state.linkFrom = null; }
      renderMap();
      return;
    }
    select({ kind: 'node', id });
  }

  // ------------------------------------------------------------------
  // 截图候选（B 轮）
  // ------------------------------------------------------------------
  function arrayBufferToBase64(buffer) {
    const bytes = new Uint8Array(buffer);
    const chunk = 0x8000;
    let binary = '';
    for (let i = 0; i < bytes.length; i += chunk) {
      binary += String.fromCharCode.apply(null, bytes.subarray(i, i + chunk));
    }
    return btoa(binary);
  }

  function openCandidates(res, imageBase64) {
    state.importCandidates = {
      res, currentId: null, confirmReplace: false, template: null,
      openedRevision: state.revision,
      token: ++state.candidateSeq,
      frameId: res.captureId || res.frameId || ('shot-' + Date.now()),
      imageBase64: imageBase64 || res.imageBase64 || null,
      lockedNodes: state.map.nodes.filter((n) => n.locked || n.confirmed)
        .map((n) => ({ id: n.id, x: n.x, y: n.y })),
    };
    if (els.candQwen) {
      els.candQwen.disabled = !state.importCandidates.imageBase64;
      if (els.candQwenHint) els.candQwenHint.textContent = state.importCandidates.imageBase64
        ? '同帧 PNG 可用于本地 Qwen；结果只进候选确认' : '当前没有同帧 PNG；请用 Qwen 一键捕获';
    }
    state.templateState = null;
    state.templateRequestSeq += 1;
    if (els.templateHint) els.templateHint.textContent = '';
    if (els.templateModal) els.templateModal.hidden = true;
    if (els.btnTemplate) els.btnTemplate.disabled = (res.nodes || []).length < 3;
    els.shotPreview.src = res.overlay;
    const nodes = res.nodes || [];
    els.candList.innerHTML = nodes.map((n) => `
      <label class="cand-row">
        <input type="radio" name="cand-current" value="${esc(n.id)}">
        <span class="mono">${esc(n.id)}</span>
        <span class="cand-type">${esc(typeName(n.type))}</span>
        ${n.inferred ? `<span class="cand-type">inferred · ${esc(n.source || '')}</span>` : ''}
        <span class="cand-conf ${n.confidence < 0.55 ? 'low' : ''}">${Math.round((n.confidence || 0) * 100)}%</span>
      </label>`).join('');
    els.candList.querySelectorAll('input[name=cand-current]').forEach((radio) => {
      radio.addEventListener('change', () => {
        state.importCandidates.currentId = radio.value;
        els.candApply.disabled = !radio.value;
      });
    });
    const t = res.timings || {};
    els.candMeta.textContent = `原图 ${res.width}×${res.height} → 分析 ${res.analysisWidth}×${res.analysisHeight}（scale ${res.scale}）· 解码 ${t.decodeMs || 0} ms · 识别 ${t.detectMs || 0} ms · 预览编码 ${t.previewEncodeMs || 0} ms · 节点 ${nodes.length} / 通路 ${(res.edges || []).length}`;
    const locked = state.map.nodes.filter((n) => n.locked).length;
    els.candWarn.textContent = locked
      ? `当前地图有 ${locked} 个人工锁定节点；没有可靠配准，默认不会自动合并。勾选后仅按坐标 ≤0.2% 精确匹配保留，仍需复核。`
      : '当前地图没有人工锁定节点。';
    const preview = matchNodes(state.map.nodes, (res.nodes || []).map((n) => normalizeNode({
      id: n.id, x: n.x, y: n.y, type: n.type, revealed: true,
      confirmed: false, source: 'screenshot', similarity: n.confidence,
    })));
    state.importCandidates.matchPreview = preview;
    if (!preview.reliable) {
      els.candWarn.textContent = `与当前地图配准不可靠（匹配 ${preview.pairs.length}/${(res.nodes || []).length}，最大偏移 ${(preview.maxDist * 100).toFixed(1)}%）：勾选「保留」会要求二次确认替换，不会静默合并。`;
    }
    const canonical = (a, b) => (String(a) < String(b) ? a + "|" + b : b + "|" + a);
    const edgeCellKeys = new Set((res.edgeCells || []).map((e) => canonical(e.from, e.to)));
    const noMetaEdges = (res.edges || []).filter(([a, b]) => !edgeCellKeys.has(canonical(a, b)));
    const uncertainCells = (res.edgeCells || []).filter((e) => e.status && e.status !== "confirmed");
    if (noMetaEdges.length || uncertainCells.length) {
      const parts = [];
      if (noMetaEdges.length) parts.push(`${noMetaEdges.length} 条截图新边没有步数元数据`);
      if (uncertainCells.length) parts.push(`${uncertainCells.length} 条边的 cells 未核实`);
      els.candWarn.textContent += `（另有 ${parts.join("；")}：应用后为 needs-review，不参与正式推荐，请逐条确认）`;
    }
    els.candApply.textContent = '应用候选';
    els.candApply.disabled = true;
    els.shotModal.hidden = false;
  }

  function closeCandidates() {
    closeTemplateAssist();
    els.shotModal.hidden = true;
    els.shotPreview.removeAttribute('src');
    els.candList.innerHTML = '';
    state.importCandidates = null;
  }

  async function openTemplateAssist(refetch, top) {
    const pending = state.importCandidates;
    if (!pending || !(pending.res.nodes || []).length) return;
    const token = pending.token;
    const frameId = pending.frameId;
    const revision = pending.openedRevision;
    const requestSeq = ++state.templateRequestSeq;
    if (refetch) pending.template = null;
    const nodes = pending.res.nodes;
    const topN = Number(top) || 3;
    const idx = new Map(nodes.map((n, i) => [n.id, i]));
    const edges = (pending.res.edges || [])
      .map(([a, b]) => [idx.get(a), idx.get(b)])
      .filter(([a, b]) => Number.isInteger(a) && Number.isInteger(b));
    if (!refetch && els.templateLayer && !els.templateLayer.value && state.map && state.map.layer) {
      els.templateLayer.value = String(state.map.layer);
    }
    const layer = els.templateLayer && els.templateLayer.value;
    const section = els.templateSection && els.templateSection.value;
    els.btnTemplate.disabled = true;
    els.templateHint.textContent = '正在匹配本地模板…';
    try {
      const r = await fetch('/api/templates/match', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ nodes: nodes.map((n) => ({
          x: n.rawX ?? n.x, y: n.rawY ?? n.y, id: n.id,
          locked: !!n.locked, confirmed: !!n.confirmed,
        })), edges, top: topN,
          layer: layer || null, section: section || null,
          currentIndex: pending.currentId ? nodes.findIndex((n) => n.id === pending.currentId) : null,
          gridSpacingX: pending.res.grid ? pending.res.grid.spacingX : null,
          gridSpacingY: pending.res.grid ? pending.res.grid.spacingY : null,
          imageWidth: pending.res.width, imageHeight: pending.res.height }),
      });
      const data = await r.json();
      if (!r.ok) throw new Error(data.error || '模板匹配失败');
      if (state.importCandidates !== pending || pending.token !== token
          || pending.frameId !== frameId || pending.openedRevision !== revision
          || state.templateRequestSeq !== requestSeq) return;
      if (!(data.candidates || []).length) {
        els.templateHint.textContent = '没有可用模板；可继续手工编辑或重截。';
        return;
      }
      state.templateState = { result: data, index: 0, res: pending.res,
        token, frameId, pending, requestSeq, revision, top: topN };
      els.templateHint.textContent = '';
      els.templateImage.src = pending.res.overlay;
      els.templateModal.hidden = false;
      renderTemplateCandidate(0);
    } catch (err) {
      if (state.importCandidates === pending && pending.token === token) {
        els.templateHint.textContent = '模板匹配失败：' + (err.message || err);
      }
    } finally {
      els.btnTemplate.disabled = false;
    }
  }


  function templateConflicts(c, st) {
    const res = st.res || {};
    const pending = st.pending || {};
    const nodes = res.nodes || [];
    const tplNodes = (st.reconciled && st.reconciled.nodes) || c.nodes || [];
    const pairs = c.pairs || [];
    const obsUsed = new Set(pairs.map((p) => p.obs));
    const tplUsed = new Set(pairs.map((p) => p.template));
    const tplObs = new Map(pairs.map((p) => [p.template, p.obs]));
    const canonical = (a, b) => (String(a) < String(b) ? a + "|" + b : b + "|" + a);
    const metaMap = new Map((res.edgeCells || []).map((e) => [canonical(e.from, e.to), e]));
    const obsById = new Map(nodes.map((n) => [n.id, n]));
    const obsEdges = (res.edges || []).map(([a, b]) => ({
      a, b, key: canonical(a, b), meta: metaMap.get(canonical(a, b)) || null,
    }));
    const templateNodes = new Map(tplNodes.map((n) => [n.id, n]));
    const screenshotUnmatched = nodes
      .map((n, i) => ({ n, i }))
      .filter(({ i }) => !obsUsed.has(i))
      .map(({ n, i }) => ({ kind: "screenshot-unmatched", index: i, id: n.id, x: n.x, y: n.y,
        label: `截图节点 ${n.id} 未进模板 (${n.x.toFixed(3)}, ${n.y.toFixed(3)})` }));
    const templateInferred = tplNodes
      .map((n, i) => ({ n, i }))
      .filter(({ i }) => !tplUsed.has(i))
      .map(({ n, i }) => ({ kind: "template-inferred", index: i, id: n.id, x: n.x, y: n.y,
        label: `模板补点 ${n.id} · class=${n.class || "unknown"}` }));
    const edgeConflicts = [];
    const cellsPending = [];
    const observedOnly = [];
    const usedObs = new Set();
    (c.edges || []).forEach(([a, b], i) => {
      const na = templateNodes.get(a);
      const nb = templateNodes.get(b);
      if (!na || !nb) return;
      const oa = tplObs.get(a);
      const ob = tplObs.get(b);
      if (oa == null || ob == null) {
        edgeConflicts.push({ kind: "template-only-edge", index: i, x: na.x, y: na.y, x2: nb.x, y2: nb.y,
          label: `模板独有边 ${a}→${b}（端点未匹配，inferred）` });
        cellsPending.push({ kind: "cells-pending", index: i, x: na.x, y: na.y, x2: nb.x, y2: nb.y,
          label: `模板边 ${a}→${b} · cells=1 inferred（结构确认后仍需核实）` });
        return;
      }
      const key = canonical(oa, ob);
      const found = obsEdges.find((e) => e.key === key);
      if (!found) {
        edgeConflicts.push({ kind: "template-only-edge", index: i, x: na.x, y: na.y, x2: nb.x, y2: nb.y,
          label: `模板边 ${a}→${b} 在截图边中不存在` });
        cellsPending.push({ kind: "cells-pending", index: i, x: na.x, y: na.y, x2: nb.x, y2: nb.y,
          label: `模板边 ${a}→${b} · cells=1 inferred` });
        return;
      }
      usedObs.add(found);
      const status = found.meta && found.meta.status ? found.meta.status : "needs-review";
      const cells = found.meta && found.meta.cells ? found.meta.cells : 1;
      if (status !== "confirmed" || cells !== 1) {
        edgeConflicts.push({ kind: "edge-conflict", index: i, x: na.x, y: na.y, x2: nb.x, y2: nb.y,
          label: `边 ${a}→${b} 冲突：截图 cells=${cells}/${status}，模板 cells=1/inferred` });
      }
      cellsPending.push({ kind: "cells-pending", index: i, x: na.x, y: na.y, x2: nb.x, y2: nb.y,
        label: `模板边 ${a}→${b} · cells=1 inferred` });
    });
    obsEdges.forEach((e) => {
      if (usedObs.has(e)) return;
      const oa = obsById.get(e.a) || { x: 0, y: 0 };
      const ob = obsById.get(e.b) || { x: 0, y: 0 };
      observedOnly.push({ kind: "observed-only-edge", index: observedOnly.length,
        x: oa.x, y: oa.y, x2: ob.x, y2: ob.y,
        label: `截图边 ${e.a}→${e.b} 未进模板（cells=${(e.meta && e.meta.cells) || 1}/` +
          `${(e.meta && e.meta.status) || "needs-review"}）` });
      if (!e.meta || e.meta.status !== "confirmed") {
        cellsPending.push({ kind: "cells-pending", index: observedOnly.length - 1,
          x: observedOnly[observedOnly.length - 1].x, y: observedOnly[observedOnly.length - 1].y,
          x2: observedOnly[observedOnly.length - 1].x2, y2: observedOnly[observedOnly.length - 1].y2,
          label: `截图边 ${e.a}→${e.b} · cells 待确认` });
      }
    });
    const lockedConflicts = [];
    (pending.lockedNodes || []).forEach((lock, i) => {
      let best = null;
      nodes.forEach((n, oi) => {
        const d = Math.hypot(n.x - lock.x, n.y - lock.y);
        if (d <= 0.03 && (best === null || d < best.d)) best = { d, oi };
      });
      if (!best || !obsUsed.has(best.oi)) {
        lockedConflicts.push({ kind: "locked-conflict", index: i, x: lock.x, y: lock.y,
          label: `人工锁定/确认节点 ${lock.id} 未进入模板匹配` });
      }
    });
    return { screenshotUnmatched, templateInferred, edgeConflicts, observedOnly,
      cellsPending, lockedConflicts };
  }

  function renderTemplateConflicts(c, st) {
    const box = els.templateConflicts;
    if (!box) return;
    const detail = templateConflicts(c, st);
    st.conflictDetail = detail;
    const groups = [
      ["screenshotUnmatched", "截图节点未匹配", "#e0b34d"],
      ["templateInferred", "模板推断补点", "#56c8ff"],
      ["edgeConflicts", "边冲突/模板独有", "#ff6b6b"],
      ["observedOnly", "截图独有边（未进模板）", "#d98cff"],
      ["cellsPending", "成本待确认（needs-review/inferred）", "#d8a657"],
      ["lockedConflicts", "人工锁定/确认冲突", "#ff4fd8"],
    ];
    const total = groups.reduce((s, [k]) => s + detail[k].length, 0);
    const summary = groups.map(([k, title, color]) =>
      `<span style="color:${color}">${title.split("（")[0]} ${detail[k].length}</span>`).join(" · ");
    box.innerHTML = `<div class="template-conflict-head">冲突诊断：${total} 条（选择模板=只确认结构，不代表类型/成本已确认）</div>` +
      `<div class="tiny muted" style="margin:2px 0 6px">${summary}</div>` +
      groups.map(([k, title, color]) => `
        <div class="template-conflict-group">
          <div class="template-conflict-title" style="color:${color}">${title}（${detail[k].length}）</div>
          ${detail[k].map((item, i) => `<button class="template-conflict-item" data-kind="${k}" data-i="${i}" style="--dot:${color}">${esc(item.label)}</button>`).join("")}
        </div>`).join("");
    box.querySelectorAll('.template-conflict-item').forEach((btn) => {
      btn.addEventListener('click', () => {
        const item = st.conflictDetail[btn.dataset.kind][Number(btn.dataset.i)];
        if (item) focusTemplateConflict(item);
      });
    });
    return detail;
  }

  function focusTemplateConflict(item) {
    if (!els.templateSvg) return;
    els.templateSvg.querySelectorAll('.conflict-focus').forEach((el) => el.remove());
    const NS = 'http://www.w3.org/2000/svg';
    if (item.x2 != null) {
      const line = document.createElementNS(NS, 'line');
      line.setAttribute('x1', item.x); line.setAttribute('y1', item.y);
      line.setAttribute('x2', item.x2); line.setAttribute('y2', item.y2);
      line.setAttribute('stroke', '#fff'); line.setAttribute('stroke-width', '0.008');
      line.setAttribute('class', 'conflict-focus');
      line.setAttribute('opacity', '0.95');
      els.templateSvg.appendChild(line);
    } else {
      const ring = document.createElementNS(NS, 'circle');
      ring.setAttribute('cx', item.x); ring.setAttribute('cy', item.y);
      ring.setAttribute('r', '0.016'); ring.setAttribute('fill', 'none');
      ring.setAttribute('stroke', '#fff'); ring.setAttribute('stroke-width', '0.004');
      ring.setAttribute('class', 'conflict-focus');
      els.templateSvg.appendChild(ring);
    }
  }


  function templateReconciliation(c, res, frameId) {
    const currentScreenshotId = state.importCandidates && state.importCandidates.currentId;
    const rec = window.BlackflowMerge.reconcileTemplate(c, res, frameId, currentScreenshotId);
    return {
      ...rec,
      nodes: rec.nodes.map((n) => normalizeNode(n)),
      pendingNodes: rec.pendingNodes.map((n) => normalizeNode(n)),
      pendingEdges: rec.pendingEdges || [],
      unresolvedPending: BlackflowMerge.unresolvedPending(
        rec, state.importCandidates ? state.importCandidates.pendingDispositions : null),
    };
  }

  function renderTemplatePending(rec) {
    const box = els.templatePending;
    if (!box) return;
    const pending = rec.pendingNodes || [];
    if (!pending.length) {
      box.innerHTML = '';
      return;
    }
    box.innerHTML = `<div class="template-conflict-head">待处理截图点：${pending.length} 个（逐项确认前不能应用）</div>` +
      pending.map((n) => `<div class="template-conflict-group">
        <div class="template-conflict-title">${esc(n.id)} · ${(n.x * 100).toFixed(1)}%, ${(n.y * 100).toFixed(1)}%</div>
        <button class="template-conflict-item" data-pending-id="${esc(n.id)}">确认误检</button>
        <button class="template-conflict-item" data-pending-keep="${esc(n.id)}">保留为真实节点（需改图，暂不应用）</button>
      </div>`).join('');
    box.querySelectorAll('[data-pending-id]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const p = state.importCandidates;
        if (!p) return;
        p.pendingDispositions = p.pendingDispositions || {};
        p.pendingDispositions[btn.dataset.pendingId] = 'false-positive';
        renderTemplateCandidate(state.templateState.index);
      });
    });
    box.querySelectorAll('[data-pending-keep]').forEach((btn) => {
      btn.addEventListener('click', () => toast('保留真实节点需先手动改图/换模板；未处置前不能 apply。', true));
    });
  }

  function renderTemplateCandidate(index) {
    const st = state.templateState;
    if (!st) return;
    const list = st.result.candidates || [];
    st.index = clamp(index, 0, list.length - 1);
    const c = list[st.index];
    const svg = els.templateSvg;
    svg.innerHTML = '';
    const NS = 'http://www.w3.org/2000/svg';
    const rec = templateReconciliation(c, st.res, st.frameId);
    st.reconciled = rec;
    const recById = new Map(rec.nodes.map((n) => [n.id, n]));
    rec.edges.forEach((e) => {
      const na = recById.get(e.from);
      const nb = recById.get(e.to);
      if (!na || !nb) return;
      const line = document.createElementNS(NS, 'line');
      line.setAttribute('x1', na.x); line.setAttribute('y1', na.y);
      line.setAttribute('x2', nb.x); line.setAttribute('y2', nb.y);
      line.setAttribute('stroke', '#56c8ff');
      line.setAttribute('stroke-width', '0.003');
      line.setAttribute('opacity', '0.9');
      svg.appendChild(line);
    });
    const classById = new Map((c.nodes || []).map((n) => [n.id, n.class]));
    rec.nodes.forEach((n) => {
      const el = document.createElementNS(NS, 'circle');
      el.setAttribute('cx', n.x); el.setAttribute('cy', n.y);
      el.setAttribute('r', '0.010');
      el.setAttribute('fill', classById.get(n.id) === 'start' ? '#e0b34d' : '#56c8ff');
      el.setAttribute('stroke', n.inferred ? '#ffd479' : '#fff');
      el.setAttribute('stroke-width', '0.001');
      el.setAttribute('opacity', '0.9');
      svg.appendChild(el);
    });
    rec.pendingNodes.forEach((n) => {
      const el = document.createElementNS(NS, 'circle');
      el.setAttribute('cx', n.x); el.setAttribute('cy', n.y); el.setAttribute('r', '0.014');
      el.setAttribute('fill', 'none'); el.setAttribute('stroke', '#e0b34d');
      el.setAttribute('stroke-width', '0.003'); el.setAttribute('stroke-dasharray', '0.006 0.004');
      svg.appendChild(el);
    });
    const conflicts = renderTemplateConflicts(c, st);
    // 冲突彩色标记：截图未匹配/补点/边/成本/锁定
    (conflicts.screenshotUnmatched || []).forEach((item) => {
      const ring = document.createElementNS(NS, 'circle');
      ring.setAttribute('cx', item.x); ring.setAttribute('cy', item.y); ring.setAttribute('r', '0.013');
      ring.setAttribute('fill', 'none'); ring.setAttribute('stroke', '#e0b34d');
      ring.setAttribute('stroke-width', '0.0025'); ring.setAttribute('stroke-dasharray', '0.006 0.004');
      svg.appendChild(ring);
    });
    (conflicts.lockedConflicts || []).forEach((item) => {
      const ring = document.createElementNS(NS, 'circle');
      ring.setAttribute('cx', item.x); ring.setAttribute('cy', item.y); ring.setAttribute('r', '0.018');
      ring.setAttribute('fill', 'none'); ring.setAttribute('stroke', '#ff4fd8');
      ring.setAttribute('stroke-width', '0.003'); svg.appendChild(ring);
    });
    [...(conflicts.edgeConflicts || []), ...(conflicts.cellsPending || [])].forEach((item) => {
      if (item.x2 == null) return;
      const line = document.createElementNS(NS, 'line');
      line.setAttribute('x1', item.x); line.setAttribute('y1', item.y);
      line.setAttribute('x2', item.x2); line.setAttribute('y2', item.y2);
      line.setAttribute('stroke', item.kind === 'cells-pending' ? '#d8a657' : '#ff6b6b');
      line.setAttribute('stroke-width', '0.002');
      line.setAttribute('stroke-dasharray', '0.005 0.004');
      line.setAttribute('opacity', '0.75');
      svg.appendChild(line);
    });
    els.templateMeta.textContent = `${c.templateId} · ${c.section} 层 ${c.layer ?? 'unknown'} · 匹配分 ${c.score}（不是概率）· 覆盖 ${(c.coverage * 100).toFixed(0)}% · 对上 ${c.matched}/${(c.nodes || []).length} 节点${c.partial ? '（部分匹配，缺的用模板补）' : ''}${c.mapAmbiguous ? ` · 同结构地图 ${c.aliases.length} 张（${c.aliases.slice(0, 4).join(' / ')}）` : ''} · 残差 ${c.residual} · current 重投影 ${c.currentResidualPx != null ? c.currentResidualPx + 'px' : (c.currentResidual == null ? '不在匹配' : c.currentResidual)} / 阈值 ${c.currentThresholdPx != null ? c.currentThresholdPx + 'px' : c.currentThreshold} · ${c.currentTrusted ? 'current 可信' : 'current 证据不足'}${c.currentClass ? ' · class=' + c.currentClass : ''}${c.currentSemanticWarning ? '（' + c.currentSemanticWarning + '）' : ''} · 第一/第二差距 ${st.result.gap} · ${st.result.accepted ? '结构证据较足，仍需人工确认' : '证据不足，必须人工选择'} · 类型/迷雾未确认`;
    els.templateList.innerHTML = list.map((item, i) => `
      <button class="template-choice ${i === st.index ? 'active' : ''}" data-index="${i}">
        <b>${esc(item.templateId)}</b>
        <span>匹配分 ${item.score} · 覆盖 ${(item.coverage * 100).toFixed(0)}% · 残差 ${item.residualPx != null ? item.residualPx + 'px' : item.residual} · current ${item.currentResidualPx != null ? item.currentResidualPx + 'px' : (item.currentResidual == null ? '—' : item.currentResidual)}${item.currentTrusted ? '✓' : '✗'} · ${item.conflicts} 冲突</span>
      </button>`).join('');
    els.templateList.querySelectorAll('.template-choice').forEach((btn) => {
      btn.addEventListener('click', () => renderTemplateCandidate(Number(btn.dataset.index)));
    });
    els.templateNext.disabled = list.length <= 1;
    if (els.templateMore) els.templateMore.disabled = list.length >= 20;
  }

  function closeTemplateAssist() {
    state.templateRequestSeq += 1;
    state.templateState = null;
    if (els.templateModal) els.templateModal.hidden = true;
    if (els.templateSvg) els.templateSvg.innerHTML = '';
    if (els.templateHint) els.templateHint.textContent = '';
  }

  function confirmTemplate() {
    const st = state.templateState;
    const pending = state.importCandidates;
    if (!st || !pending) return;
    if (state.importCandidates !== st.pending || pending.token !== st.token
        || pending.frameId !== st.frameId || pending.openedRevision !== st.revision
        || state.templateRequestSeq !== st.requestSeq) {
      closeTemplateAssist();
      toast('候选帧已变化，旧模板结果已失效', true);
      return;
    }
    const c = st.result.candidates[st.index];
    pending.template = c;
    closeTemplateAssist();
    pending.templateRequestSeq = state.templateRequestSeq;
    els.templateHint.textContent = `已选择 ${c.templateId}（结构 inferred；类型/迷雾不确认）。应用候选时一并填入，未观测结构需人工复核。`;
    toast('已选择模板结构；应用候选时才写入地图，可撤销', false);
  }

  function nextTemplate() {
    const st = state.templateState;
    if (!st) return;
    renderTemplateCandidate((st.index + 1) % st.result.candidates.length);
  }

  function matchNodes(oldNodes, newNodes, tol) {
    return window.BlackflowMerge.matchNodes(oldNodes, newNodes, tol);
  }

  function applyCandidates() {
    const pending = state.importCandidates;
    if (!pending || !pending.currentId) return;
    if (pending.openedRevision != null && pending.openedRevision !== state.revision) {
      toast('地图已修改，识别候选已过期；请重新截图或重新导入', true);
      closeCandidates();
      return;
    }
    if (state.importCandidates !== pending || pending.token !== state.candidateSeq
        || (pending.template && pending.templateRequestSeq !== state.templateRequestSeq)) {
      toast('识别候选或模板选择已失效，请重新截图/重选模板', true);
      return;
    }
    const res = pending.res;
    const preserveRequested = els.candPreserve.checked;
    const old = state.map;

    let rawNodes = (res.nodes || []).map((n) => normalizeNode({
      id: n.id, x: n.x, y: n.y, type: n.type,
      revealed: !n.inferred, confirmed: false,
      source: n.source || 'screenshot', similarity: n.confidence,
      inferred: !!n.inferred, smallCircleGrid: !!n.smallCircleGrid,
      status: n.status || 'auto',
      knowledgeReason: n.knowledgeReason,
      existsConfirmed: n.existsConfirmed,
      typeStatus: n.typeStatus,
      completionStatus: n.completionStatus,
    }));
    const frameId = pending.frameId || res.captureId || ('shot-' + Date.now());
    const canonicalEdge = (a, b) => (String(a) < String(b) ? a + "|" + b : b + "|" + a);
    const edgeMetaMap = new Map((res.edgeCells || []).map((e) => [canonicalEdge(e.from, e.to), e]));
    let rawEdges = (res.edges || []).map(([a, b]) => {
      const meta = edgeMetaMap.get(canonicalEdge(a, b));
      const confirmed = !!meta && meta.status === "confirmed";
      return {
        from: a, to: b, cells: (meta && meta.cells) || 1,
        observed: confirmed, source: "screenshot",
        structureStatus: confirmed ? "confirmed" : "needs-review",
        cellsStatus: confirmed ? "confirmed" : "needs-review",
        frameId,
      };
    });
    let pendingNodes = [];
    let pendingEdges = [];
    let templateRec = null;
    if (pending.template) {
      templateRec = templateReconciliation(pending.template, res, frameId);
      rawNodes = templateRec.nodes;
      rawEdges = templateRec.edges;
      pendingNodes = templateRec.pendingNodes;
      pendingEdges = templateRec.pendingEdges || [];
      pending.templateCurrentId = templateRec.currentId;
      pending.templateConflicts = pendingNodes.length;
      if (templateRec.unresolvedPending && templateRec.unresolvedPending.length) {
        toast(`还有 ${templateRec.unresolvedPending.length} 个未处置截图点；先逐项确认误检或换模板，不能应用。`, true);
        return;
      }
    }
    const match = window.BlackflowMerge.matchNodes(old.nodes, rawNodes);

    if (preserveRequested && !match.reliable && !pending.confirmReplace) {
      pending.confirmReplace = true;
      els.candApply.textContent = '再次点击：替换并丢弃人工修正';
      els.candWarn.textContent = `配准不可靠（匹配 ${match.pairs.length}/${rawNodes.length}，最大偏移 ${(match.maxDist * 100).toFixed(1)}%）：不会自动合并。再次点击将整体替换，请先核对。`;
      return;
    }
    const effectivePreserve = preserveRequested && match.reliable;
    pending.confirmReplace = false;

    state.undoSnapshot = JSON.parse(JSON.stringify(old));
    const merged = window.BlackflowMerge.mergeCandidates({
      oldNodes: old.nodes,
      oldEdges: old.edges,
      rawNodes,
      rawEdges,
      preserve: effectivePreserve,
      currentNewId: (templateRec && templateRec.currentId) || pending.currentId,
      match,
    });
    const finalCurrent = (templateRec && templateRec.currentId)
      || merged.current
      || (!pending.template && merged.nodes[0] ? merged.nodes[0].id : null)
      || null;

    state.map = normalizeMap({
      ...old,
      memoryStart:null, manualStart:null, memoryNodeCount:null,
      nodes: merged.nodes,
      edges: merged.edges,
      pendingNodes,
      pendingEdges,
      current: finalCurrent,
      currentConfirmed: !!finalCurrent && !pending.template,
      observation: {
        frameId,
        capturedAt: new Date().toISOString(),
        source: 'screenshot',
        original: { width: res.width, height: res.height },
        roi: { x: 0, y: 0, w: res.width, h: res.height },
        scale: res.scale,
        similarity: (res.nodes || []).reduce((s, n) => s + (n.confidence || 0), 0) / Math.max(1, (res.nodes || []).length),
        similarityNote: '相似度是匹配得分，不是概率',
        registration: {
          reliable: match.reliable,
          matched: match.pairs.length,
          maxOffset: Number(match.maxDist.toFixed(4)),
          renamed: merged.renamed,
          duplicateRawIds: merged.duplicateRawIds,
          templateId: pending.template ? pending.template.templateId : null,
          templatePairs: templateRec ? templateRec.pairs.length : 0,
          currentReprojection: pending.template ? pending.template.currentResidual : null,
          pendingScreenshotNodes: pendingNodes.length,
          pendingScreenshotEdges: pendingEdges.length,
        },
      },
    });
    touch();
    state.timing = { transferMs: 0 };
    els.btnUndoImport.hidden = false;
    closeCandidates();
    syncForm();
    renderAll();
    saveMap();
    runPlan();
    const renameNote = merged.renamed.length ? `，重编号 ${merged.renamed.length} 个` : '';
    const dupNote = merged.duplicateRawIds.length ? `，识别重复 id ${merged.duplicateRawIds.length} 个已重编号` : '';
    toast(`已应用候选：${merged.nodes.length} 节点、${merged.edges.length} 通路${renameNote}${dupNote}（识别未确认，请复核）`, merged.renamed.length > 0);
  }

  function undoImport() {
    if (!state.undoSnapshot) return;
    state.map = normalizeMap(state.undoSnapshot);
    state.result = null;
    fogPanel?.invalidate();
    state.undoSnapshot = null;
    if ($('#mem-undo')) {
      $('#mem-undo').hidden = true;
      $('#mem-result').replaceChildren();
      $('#mem-note').textContent = '已撤销导入 · 可重新读取';
    }
    state.revision += 1;
    state.map.revision = state.revision;
    state.planSeq += 1;
    state.analyzeSeq += 1;
    state.selected = null;
    state.linkFrom = null;
    els.btnUndoImport.hidden = true;
    syncForm();
    renderAll();
    saveMap();
    runPlan();
    toast('已撤销上次导入');
  }

  function autoConnectCurrentMap() {
    const nodes = (state.map && state.map.nodes) || [];
    if (nodes.length < 2) {
      toast('至少需要 2 个节点才能推断连线', true);
      return;
    }
    const candidates = inferCandidateEdges(nodes);
    const key = (from, to) => String(from) < String(to)
      ? from + '|' + to : to + '|' + from;
    const existing = new Set((state.map.edges || []).map((e) => key(e.from, e.to)));
    const added = candidates.filter((e) => !existing.has(key(e.from, e.to)));
    if (!added.length) {
      toast('没有发现新的可推断连线');
      return;
    }
    state.undoSnapshot = JSON.parse(JSON.stringify(state.map));
    state.map.edges.push(...added);
    els.btnUndoImport.hidden = false;
    touch();
    renderAll();
    saveMap();
    schedulePlan();
    toast(`已补 ${added.length} 条推断连线（未确认，可删除）`);
  }

  async function importScreenshot(file) {
    if (!file) return;
    if (!/png$/i.test(file.type || '') && !/\.png$/i.test(file.name || '')) { toast('目前只支持 PNG（P1）', true); return; }
    if (file.size > 16 * 1024 * 1024) { toast('图片太大（上限 16MB）', true); return; }
    els.btnShot.disabled = true;
    const analyzeSeq = ++state.analyzeSeq;
    const requestRevision = state.revision;
    setStatus('识别中…');
    try {
      const buffer = await file.arrayBuffer();
      const imageBase64 = arrayBufferToBase64(buffer);
      const t0 = performance.now();
      const resp = await fetch('/api/analyze', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ imageBase64 }),
      });
      const transferMs = Math.round(performance.now() - t0);
      const json = await resp.json();
      if (analyzeSeq !== state.analyzeSeq || requestRevision !== state.revision) {
        setStatus('识别结果已过期（地图在识别期间被修改）');
        toast('地图已变化，本次识别结果已丢弃，请重新识别', true);
        return;
      }
      if (!resp.ok) throw new Error(json.error || ('HTTP ' + resp.status));
      state.timing = { ...(state.timing || {}), transferMs };
      openCandidates(json, imageBase64);
      setStatus(`识别完成 · ${(json.nodes || []).length} 节点 / ${(json.edges || []).length} 通路`);
    } catch (err) {
      setStatus('识别失败');
      toast('识别失败：' + err.message, true);
    } finally {
      els.btnShot.disabled = false;
    }
  }

  // ------------------------------------------------------------------
  // 本地 Qwen 候选（捕获/热键同帧；只读分析；导入仍不是 confirmed）
  // ------------------------------------------------------------------
  function invalidateQwen() {
    state.qwenSeq += 1;
    state.qwenPending = null;
    state.qwen = null;
  }

  function resetQwenImportChoice() {
    state.qwenImportAction = null;
    if (els.qwenImportWarning) {
      els.qwenImportWarning.hidden = true;
      els.qwenImportWarning.textContent = '';
    }
    if (els.qwenMerge) els.qwenMerge.hidden = true;
    if (els.qwenNewMap) els.qwenNewMap.hidden = true;
    if (els.qwenApply) els.qwenApply.hidden = false;
    if (els.qwenTemplateStatus) els.qwenTemplateStatus.textContent = '';
  }

  function closeQwen() {
    if (els.qwenPreview) els.qwenPreview.removeAttribute('src');
    if (els.qwenList) els.qwenList.innerHTML = '';
    if (els.qwenModal) els.qwenModal.hidden = true;
    resetQwenTemplateManual();
    resetQwenImportChoice();
    invalidateQwen();
  }

  function showQwenImportWarning(match, count) {
    const oldCount = state.map && state.map.nodes ? state.map.nodes.length : 0;
    if (els.qwenImportWarning) {
      els.qwenImportWarning.hidden = false;
      els.qwenImportWarning.textContent = `现有地图 ${oldCount} 个节点，本次勾选 ${count} 个；仅 ${match.pairs.length} 个可靠匹配。请选择：合并到旧图（保留旧节点/边），或作为新地图导入（保留 AP/难度/队伍/资源，旧图可撤销，当前位置需人工指定）。`;
    }
    if (els.qwenApply) els.qwenApply.hidden = true;
    if (els.qwenMerge) els.qwenMerge.hidden = false;
    if (els.qwenNewMap) els.qwenNewMap.hidden = false;
    if (els.qwenStatus) els.qwenStatus.textContent = '配准不可靠：未导入，等待选择导入方式。';
  }

  function qwenTypeOptions(selected) {
    const options = [`<option value="unknown"${selected === 'unknown' ? ' selected' : ''}>未知</option>`];
    [...TYPES.values()]
      .sort((a, b) => String(a.name).localeCompare(String(b.name), 'zh-CN'))
      .forEach((t) => {
        options.push(`<option value="${esc(t.id)}"${t.id === selected ? ' selected' : ''}>${esc(t.name)}</option>`);
      });
    return options.join('');
  }

  function inferCandidateEdges(nodes) {
    const list = (nodes || []).filter((n) => n && Number.isFinite(n.x) && Number.isFinite(n.y));
    if (list.length < 2) return [];
    const edges = [];
    const seen = new Set();
    const add = (a, b) => {
      if (!a || !b || a.id === b.id) return;
      const key = String(a.id) < String(b.id)
        ? a.id + '|' + b.id : b.id + '|' + a.id;
      if (seen.has(key)) return;
      const dist = Math.hypot(a.x - b.x, a.y - b.y);
      if (dist > 0.36) return;
      seen.add(key);
      edges.push({
        from: a.id, to: b.id, cells: 1, observed: false,
        source: 'qwen-auto', structureStatus: 'inferred',
        cellsStatus: 'inferred', confirmationSource: null,
      });
    };
    list.forEach((n) => {
      const right = list
        .filter((o) => o.x > n.x + 0.05 && o.x - n.x <= 0.30
          && Math.abs(o.y - n.y) <= 0.10)
        .sort((a, b) => Math.hypot(a.x - n.x, a.y - n.y)
          - Math.hypot(b.x - n.x, b.y - n.y))[0];
      if (right) add(n, right);
      const vertical = list
        .filter((o) => Math.abs(o.x - n.x) <= 0.035
          && o.y > n.y + 0.05 && o.y - n.y <= 0.28)
        .sort((a, b) => (a.y - n.y) - (b.y - n.y))[0];
      if (vertical) add(n, vertical);
    });
    return edges;
  }

  function isBlankQwenCandidate(n) {
    if (n && n.unlabeledDot) return true;
    const label = String((n && n.label) || '').trim();
    return label === '' || /^[?？]+$/.test(label);
  }

  function resetQwenTemplateManual() {
    // 统一清理：任何拖动/监听都不能活过 manual 的生命周期
    if (typeof state.qwenDragCleanup === 'function') {
      try { state.qwenDragCleanup(); } catch (err) { /* 清理失败不阻塞重置 */ }
    }
    state.qwenSuppressClick = false;
    state.qwenTemplateManualSeq += 1;
    state.qwenTemplateManual = null;
    qwenResetView(true);
    if (els.qwenTemplateSelect) {
      els.qwenTemplateSelect.innerHTML = '';
      els.qwenTemplateSelect.hidden = true;
    }
    if (els.qwenTemplateClear) els.qwenTemplateClear.hidden = true;
    if (els.qwenCurrentNode) {
      els.qwenCurrentNode.innerHTML = '<option value="">未指定</option>';
      els.qwenCurrentNode.disabled = true;
    }
    if (els.qwenTemplateNode) {
      els.qwenTemplateNode.innerHTML = '';
      els.qwenTemplateNode.hidden = true;
    }
    if (els.qwenTemplateCalibrate) els.qwenTemplateCalibrate.disabled = true;
    if (els.qwenTemplateConfirm) els.qwenTemplateConfirm.disabled = true;
    if (els.qwenTemplateCalibrateStatus) els.qwenTemplateCalibrateStatus.textContent = '';
    if (els.qwenTemplateHint) els.qwenTemplateHint.textContent = '';
    if (els.qwenTemplateOverlay) {
      els.qwenTemplateOverlay.innerHTML = '';
      els.qwenTemplateOverlay.hidden = true;
    }
  }

  function qwenManualPicks(data) {
    const picks = [...els.qwenList.querySelectorAll('.qwen-pick:checked')].map((el) => {
      const idx = Number(el.value);
      const row = el.closest('.cand-row');
      const chosen = row && row.querySelector('.qwen-type')
        ? row.querySelector('.qwen-type').value : 'unknown';
      return { ...(data.nodes[idx] || {}), type: chosen || 'unknown' };
    }).filter((n) => n && n.x != null && n.y != null);
    const unique = [];
    picks.forEach((n) => {
      const duplicate = unique.find((o) => Math.abs(o.x - n.x) < 0.005
        && Math.abs(o.y - n.y) < 0.005 && (o.label || '') === (n.label || ''));
      if (!duplicate) unique.push(n);
    });
    return unique;
  }

  function qwenImageSize() {
    const img = els.qwenPreview;
    return {
      W: img && img.naturalWidth ? img.naturalWidth : 0,
      H: img && img.naturalHeight ? img.naturalHeight : 0,
    };
  }

  // object-fit: contain 的真实内容盒（含留白）。用 offset 尺寸计算，避免被视图缩放污染。
  // 视图缩放/平移只影响显示：锚点始终存 natural 像素（px/py），缩放不改变它们。
  function qwenView() {
    if (!state.qwenView) state.qwenView = { z: 1, ox: 0, oy: 0 };
    return state.qwenView;
  }
  function qwenResetView(silent) {
    state.qwenView = { z: 1, ox: 0, oy: 0 };
    if (els.qwenPreview) {
      els.qwenPreview.style.transform = '';
      els.qwenPreview.style.transformOrigin = '';
    }
    if (els.qwenZoomLabel) els.qwenZoomLabel.textContent = '100%';
    if (!silent) renderQwenTemplateManual();
  }
  function qwenGeometry() {
    const img = els.qwenPreview;
    if (!img) return null;
    const W = img.naturalWidth || 0;
    const H = img.naturalHeight || 0;
    if (!W || !H || !img.offsetWidth || !img.offsetHeight) return null;
    const wrap = img.parentElement;
    if (!wrap) return null;
    const wr = wrap.getBoundingClientRect();
    const s = Math.min(img.offsetWidth / W, img.offsetHeight / H);
    const dw = W * s;
    const dh = H * s;
    const contentLocalLeft = (img.offsetWidth - dw) / 2;
    const contentLocalTop = (img.offsetHeight - dh) / 2;
    const v = qwenView();
    const baseLeft = wr.left + wrap.clientLeft + img.offsetLeft;
    const baseTop = wr.top + wrap.clientTop + img.offsetTop;
    return {
      W, H, s, dw, dh, contentLocalLeft, contentLocalTop, baseLeft, baseTop, view: v,
      screen: {
        left: baseLeft + contentLocalLeft * v.z + v.ox,
        top: baseTop + contentLocalTop * v.z + v.oy,
        width: dw * v.z, height: dh * v.z, scale: s * v.z,
      },
      inWrap: {
        left: (baseLeft + contentLocalLeft * v.z + v.ox) - (wr.left + wrap.clientLeft),
        top: (baseTop + contentLocalTop * v.z + v.oy) - (wr.top + wrap.clientTop),
        width: dw * v.z, height: dh * v.z,
      },
    };
  }
  function applyQwenOverlayBox(g) {
    const svg = els.qwenTemplateOverlay;
    if (!svg || !g) return;
    svg.style.left = `${g.inWrap.left}px`;
    svg.style.top = `${g.inWrap.top}px`;
    svg.style.width = `${g.inWrap.width}px`;
    svg.style.height = `${g.inWrap.height}px`;
    svg.style.right = 'auto';
    svg.style.bottom = 'auto';
  }
  function qwenApplyView() {
    const v = qwenView();
    if (els.qwenPreview) {
      els.qwenPreview.style.transformOrigin = '0 0';
      els.qwenPreview.style.transform = `translate(${v.ox}px, ${v.oy}px) scale(${v.z})`;
    }
    if (els.qwenZoomLabel) els.qwenZoomLabel.textContent = `${Math.round(v.z * 100)}%`;
    applyQwenOverlayBox(qwenGeometry());
  }
  // 视口坐标 → natural 像素（考虑视图缩放/平移）
  function qwenClientToNatural(clientX, clientY) {
    const g = qwenGeometry();
    if (!g) return null;
    const x = (clientX - g.baseLeft - g.view.ox) / g.view.z - g.contentLocalLeft;
    const y = (clientY - g.baseTop - g.view.oy) / g.view.z - g.contentLocalTop;
    const nx = x / (g.W * g.s);
    const ny = y / (g.H * g.s);
    return {
      nx, ny, px: nx * g.W, py: ny * g.H,
      inside: nx >= -0.001 && nx <= 1.001 && ny >= -0.001 && ny <= 1.001,
    };
  }
  function qwenZoomAt(factor, clientX, clientY) {
    const v = qwenView();
    const z1 = v.z;
    const z2 = clamp(z1 * factor, 1, 6);
    if (Math.abs(z2 - z1) < 1e-6) return;
    const g = qwenGeometry();
    if (!g) return;
    // 保持鼠标下的点不动：q = (p - base)/z + ox 的逆变换
    const k = z2 / z1;
    const p = typeof clientX === 'number' ? clientX : g.screen.left + g.screen.width / 2;
    const q = typeof clientY === 'number' ? clientY : g.screen.top + g.screen.height / 2;
    v.ox = (p - g.baseLeft) * (1 - k) + v.ox * k;
    v.oy = (q - g.baseTop) * (1 - k) + v.oy * k;
    v.z = z2;
    qwenApplyView();
  }

  // 统一缩放 + 平移（不含各向异性）。各向异性只在诊断里记录，不用于落地。
  // 关键：用模板 grid 单位对锚点拟合，不能用已被 Qwen 摆放过的 x/y。
  function qwenFitManualCalibration(manual) {
    const candidate = manual && manual.candidate;
    const pairs = (manual && manual.pairs) || [];
    if (!candidate) return { ok: false, reason: '未选择模板' };
    const { W, H } = qwenImageSize();
    const byId = new Map((candidate.nodes || []).map((n) => [n.id, n]));
    const input = [];
    pairs.forEach((p) => {
      const n = byId.get(p.templateId);
      if (!n) return;
      if (!Number.isFinite(n.gridX) || !Number.isFinite(n.gridY)) return;
      if (!Number.isFinite(p.px) || !Number.isFinite(p.py)) return;
      input.push({
        templateNodeId: p.templateId,
        gridX: n.gridX, gridY: n.gridY, px: p.px, py: p.py,
      });
    });
    const cellGrid = Math.max(1, Number(candidate.gridWidth || 96) / 4);
    const lib = window.BlackflowCalib;
    if (!lib) return { ok: false, reason: '标定模块未加载' };
    const fit = lib.fitUniform(input, { width: W, height: H, cellGrid });
    if (!fit.ok) {
      return { ok: false, reason: fit.reason, pairs: fit.pairs };
    }
    const nodes = (candidate.nodes || []).map((node) => {
      if (!Number.isFinite(node.gridX) || !Number.isFinite(node.gridY)) return node;
      return {
        ...node,
        x: (fit.scale * node.gridX + fit.tx) / W,
        y: (fit.scale * node.gridY + fit.ty) / H,
      };
    });
    return {
      ok: true, reason: '',
      candidate: { ...candidate, nodes },
      scale: fit.scale, tx: fit.tx, ty: fit.ty,
      residualMeanPx: fit.residualMeanPx, residualMaxPx: fit.residualMaxPx,
      pairs: fit.pairs, mode: 'uniform',
      diagScaleX: fit.diagScaleX, diagScaleY: fit.diagScaleY,
      anisotropy: fit.anisotropy,
      pixelPerGrid: { x: fit.diagScaleX, y: fit.diagScaleY },
      looResiduals: fit.looResiduals || [],
      tolerancePx: fit.tolerancePx,
      inconsistent: !!fit.inconsistent,
    };
  }

  function seedAnchorsFromPairs(manual) {
    // 匹配结果本身已经给出 obs↔template 的对应关系：预填成锚点，
    // 用户只需核对/微调后点“确认使用此模板”，不必从零手点两个点。
    const cand = manual && manual.candidate;
    const picks = manual && manual.picks;
    if (!cand || !picks || !picks.length) return 0;
    const size = qwenImageSize();
    let W = size.W;
    let H = size.H;
    if (!W || !H) {
      W = Number(state.qwen && state.qwen.width) || 0;
      H = Number(state.qwen && state.qwen.height) || 0;
    }
    if (!W || !H) return 0;
    const pairs = [];
    const used = new Set();
    for (const p of cand.pairs || []) {
      const tn = (cand.nodes || [])[p.template];
      const obs = picks[p.obs];
      if (!tn || !obs || used.has(tn.id)) continue;
      used.add(tn.id);
      pairs.push({
        templateId: tn.id,
        px: Math.round(obs.x * W * 10) / 10,
        py: Math.round(obs.y * H * 10) / 10,
      });
    }
    if (pairs.length < 2) return 0;
    manual.pairs = pairs.slice(0, 12);
    manual.confirmed = false;
    manual.calibrated = qwenFitManualCalibration(manual);
    return manual.pairs.length;
  }

  function qwenManualCalibrationText(manual) {
    // 说明：cal.ok=false 时只显示原因；ok 时显示拟合与第三点核对
    if (!manual || !manual.candidate) return '';
    const cal = manual.calibrated;
    if (!cal) return `已标定 ${manual.pairs.length} 点（至少 2 点）`;
    if (!cal.ok) return `不可应用：${cal.reason}（已标定 ${manual.pairs.length} 点）`;
    const aniso = cal.anisotropy != null ? cal.anisotropy.toFixed(3) : '?';
    const hold = (cal.looResiduals || []).slice(2);
    const holdTxt = hold.length
      ? ` · 第三点核对=${hold.map((h) => `${h.templateNodeId}:${h.looResidualPx.toFixed(1)}px`).join(',')}`
      : ' · 第三点核对：需再加 1 个锚点';
    return `已标定 ${cal.pairs} 点 · 统一 scale=${cal.scale.toFixed(3)} px/grid · `
      + `平均误差=${cal.residualMeanPx.toFixed(1)}px · 最大=${cal.residualMaxPx.toFixed(1)}px · `
      + `诊断各向异性=${aniso}（未应用）${holdTxt}`;
  }

  function renderQwenAnchorList(manual) {
    const box = els.qwenAnchorList;
    if (!box) return;
    const pairs = (manual && manual.pairs) || [];
    const cal = manual && manual.calibrated;
    box.innerHTML = pairs.length ? pairs.map((p) => {
      const res = (cal && cal.anchorResiduals)
        ? cal.anchorResiduals.find((r) => r.templateNodeId === p.templateId) : null;
      const loo = (cal && cal.looResiduals)
        ? cal.looResiduals.find((r) => r.templateNodeId === p.templateId) : null;
      return `<div class="qwen-anchor-row" data-anchor="${esc(p.templateId)}">
        <span class="mono">${esc(p.templateId)}</span>
        <span class="tiny muted">px ${p.px.toFixed(1)}, ${p.py.toFixed(1)}</span>
        <span class="tiny muted">拟合残差 ${res ? res.residualPx.toFixed(1) : '-'}px</span>
        <span class="tiny muted">留一 ${loo ? loo.looResidualPx.toFixed(1) : '-'}px</span>
        <button class="btn btn-small" data-anchor-del="${esc(p.templateId)}">删除</button>
      </div>`;
    }).join('') : '<p class="tiny muted">还没有锚点：选模板节点 → 点原图真实中心。</p>';
  }

  function qwenRefreshManualControls(manual) {
    if (!manual || !manual.candidate) return;
    const nodes = manual.candidate.nodes || [];
    if (els.qwenTemplateNode) {
      els.qwenTemplateNode.innerHTML = '<option value="">选择模板节点…</option>'
        + nodes.map((n) => `<option value="${esc(n.id)}"${manual.activeNodeId === n.id ? ' selected' : ''}>${esc(n.id)} · ${esc(n.class || 'node')}</option>`).join('');
      els.qwenTemplateNode.hidden = false;
    }
    if (els.qwenTemplateCalibrate) {
      els.qwenTemplateCalibrate.disabled = !manual.activeNodeId;
      els.qwenTemplateCalibrate.textContent = manual.calibrationMode ? '点击原图…' : '点原图中心标定';
    }
    if (els.qwenTemplateConfirm) {
      const cal = manual.calibrated;
      els.qwenTemplateConfirm.disabled = !(cal && cal.ok && manual.candidate);
    }
    if (els.qwenCurrentNode) {
      els.qwenCurrentNode.innerHTML = '<option value="">未指定</option>'
        + nodes.map((n) => `<option value="${esc(n.id)}"${manual.currentNodeId === n.id ? ' selected' : ''}>${esc(n.id)} · ${esc(n.class || 'node')}</option>`).join('');
      els.qwenCurrentNode.disabled = !manual.candidate;
    }
    renderQwenAnchorList(manual);
    if (els.qwenTemplateCalibrateStatus) {
      els.qwenTemplateCalibrateStatus.textContent = qwenManualCalibrationText(manual);
    }
    if (els.qwenTemplateParams) {
      const cal = manual.calibrated;
      if (!cal || !cal.ok) {
        els.qwenTemplateParams.hidden = true;
        els.qwenTemplateParams.textContent = '';
      } else {
        els.qwenTemplateParams.hidden = false;
        els.qwenTemplateParams.textContent = JSON.stringify({
          templateId: manual.candidate.templateId,
          mode: cal.mode,
          scalePxPerGrid: Number(cal.scale.toFixed(4)),
          tx: Number(cal.tx.toFixed(3)),
          ty: Number(cal.ty.toFixed(3)),
          residualMeanPx: Number(cal.residualMeanPx.toFixed(2)),
          residualMaxPx: Number(cal.residualMaxPx.toFixed(2)),
          anchors: manual.pairs.map((p) => ({
            node: p.templateId,
            px: [Number(p.px.toFixed(1)), Number(p.py.toFixed(1))],
          })),
          anchorResidualsPx: (cal.anchorResiduals || []).map((r) => ({
            node: r.templateNodeId, residualPx: Number(r.residualPx.toFixed(2)),
          })),
          holdoutResidualsPx: (cal.looResiduals || []).slice(2).map((r) => ({
            node: r.templateNodeId, looResidualPx: Number(r.looResidualPx.toFixed(2)),
          })),
          tolerancePx: cal.tolerancePx != null ? Number(cal.tolerancePx.toFixed(2)) : null,
          diagnosticAnisotropyNotApplied: cal.anisotropy == null
            ? null : Number(cal.anisotropy.toFixed(3)),
        }, null, 1);
      }
    }
  }

  // 窗口/布局变化后必须按新的内容盒重画叠加层；否则叠图会停在旧像素位置上。
  let qwenOverlayRaf = 0;
  function scheduleQwenOverlayRefresh() {
    if (qwenOverlayRaf) return;
    const raf = (typeof requestAnimationFrame === 'function')
      ? requestAnimationFrame : (fn) => setTimeout(fn, 16);
    qwenOverlayRaf = raf(() => {
      qwenOverlayRaf = 0;
      const manual = state.qwenTemplateManual;
      if (manual && manual.candidate && state.qwen) renderQwenTemplateManual();
    });
  }

  function renderQwenTemplateManual() {
    const manual = state.qwenTemplateManual;
    const data = state.qwen;
    const svg = els.qwenTemplateOverlay;
    if (!manual || !data || !svg) {
      resetQwenTemplateManual();
      return;
    }
    if (!manual.candidate) {
      svg.innerHTML = '';
      svg.hidden = true;
      return;
    }
    const { W, H } = qwenImageSize();
    const candidate = (manual.calibrated && manual.calibrated.ok)
      ? manual.calibrated.candidate : manual.candidate;
    svg.setAttribute('viewBox', `0 0 ${W} ${H}`);
    // 位置/尺寸按当前视图（缩放+平移）计算；锚点坐标本身不变
    const geom = qwenGeometry();
    if (geom) applyQwenOverlayBox(geom);
    svg.innerHTML = '';
    svg.hidden = false;
    const NS = 'http://www.w3.org/2000/svg';
    const picks = qwenManualPicks(data);
    // 预览与「应用」必须用同一套匹配，否则会显示“未匹配 0 点”却在应用时丢掉建议。
    const pickMatch = matchPicksToTemplateNodes(candidate.nodes || [], picks, QWEN_PICK_TOL_NS);
    const matchedPairs = pickMatch.matched;
    const byId = new Map((candidate.nodes || []).map((n) => [n.id, n]));
    (candidate.edges || []).forEach(([a, b]) => {
      const na = byId.get(a); const nb = byId.get(b);
      if (!na || !nb) return;
      const line = document.createElementNS(NS, 'line');
      line.setAttribute('x1', na.x * W); line.setAttribute('y1', na.y * H);
      line.setAttribute('x2', nb.x * W); line.setAttribute('y2', nb.y * H);
      line.setAttribute('stroke', '#56c8ff'); line.setAttribute('stroke-width', '2');
      line.setAttribute('opacity', '0.85');
      svg.appendChild(line);
    });
    (candidate.nodes || []).forEach((n) => {
      const c = document.createElementNS(NS, 'circle');
      c.setAttribute('cx', n.x * W); c.setAttribute('cy', n.y * H);
      c.setAttribute('r', '8'); c.setAttribute('fill', n.class === 'start' ? '#e0b34d' : '#56c8ff');
      c.setAttribute('data-node', n.id);
      c.setAttribute('stroke', n.id === manual.activeNodeId ? '#fff' : '#fff');
      c.setAttribute('stroke-width', n.id === manual.activeNodeId ? '3' : '1.5');
      svg.appendChild(c);
      if (n.id === manual.activeNodeId) {
        const ring = document.createElementNS(NS, 'circle');
        ring.setAttribute('cx', n.x * W); ring.setAttribute('cy', n.y * H);
        ring.setAttribute('r', '13'); ring.setAttribute('fill', 'none');
        ring.setAttribute('stroke', '#ffe45e'); ring.setAttribute('stroke-width', '2');
        ring.setAttribute('stroke-dasharray', '4 3'); svg.appendChild(ring);
      }
    });
    const pairMap = new Map(matchedPairs.map((p) => [p.qwenIndex, p]));
    const matchedTpl = new Set(matchedPairs.map((p) => p.templateIndex));
    const missingNodes = (candidate.nodes || []).filter((n, i) => !matchedTpl.has(i));
    // 模板中未被任何可见点匹配的节点：虚线圈 + 缺失标注（inferred）
    missingNodes.forEach((n) => {
      const c = document.createElementNS(NS, 'circle');
      c.setAttribute('cx', n.x * W); c.setAttribute('cy', n.y * H);
      c.setAttribute('r', '11'); c.setAttribute('fill', 'none');
      c.setAttribute('stroke', '#ff9f43'); c.setAttribute('stroke-width', '2');
      c.setAttribute('stroke-dasharray', '5 3');
      svg.appendChild(c);
      const t = document.createElementNS(NS, 'text');
      t.setAttribute('x', n.x * W + 14); t.setAttribute('y', n.y * H - 10);
      t.setAttribute('fill', '#ff9f43'); t.setAttribute('font-size', '13');
      t.textContent = `缺失 ${n.id}`;
      svg.appendChild(t);
    });
    picks.forEach((n, i) => {
      const c = document.createElementNS(NS, 'circle');
      c.setAttribute('cx', n.x * W); c.setAttribute('cy', n.y * H);
      c.setAttribute('r', '6'); c.setAttribute('fill', 'none');
      c.setAttribute('stroke', '#ff5a5a'); c.setAttribute('stroke-width', '2');
      svg.appendChild(c);
      const p = pairMap.get(i);
      if (p) {
        const t = (candidate.nodes || [])[p.templateIndex];
        if (t) {
          const line = document.createElementNS(NS, 'line');
          line.setAttribute('x1', n.x * W); line.setAttribute('y1', n.y * H);
          line.setAttribute('x2', t.x * W); line.setAttribute('y2', t.y * H);
          line.setAttribute('stroke', '#ffe45e'); line.setAttribute('stroke-width', '1.5');
          line.setAttribute('opacity', '0.75'); svg.appendChild(line);
        }
      }
    });
    (manual.pairs || []).forEach((p) => {
      if (manual.calibrated && manual.calibrated.ok) {
        // 锚点只存 natural 像素（px/py）；grid 坐标从模板节点取，不能读 p.gridX（不存在 → NaN）
        const node = byId.get(p.templateId);
        const gx = node ? node.gridX : p.gridX;
        const gy = node ? node.gridY : p.gridY;
        const pr = window.BlackflowCalib.project(manual.calibrated,
          Number.isFinite(gx) ? gx : 0, Number.isFinite(gy) ? gy : 0);
        const line = document.createElementNS(NS, 'line');
        line.setAttribute('x1', p.px); line.setAttribute('y1', p.py);
        line.setAttribute('x2', pr.px); line.setAttribute('y2', pr.py);
        line.setAttribute('stroke', '#7CFC9A'); line.setAttribute('stroke-width', '1.5');
        svg.appendChild(line);
        const cross = document.createElementNS(NS, 'path');
        cross.setAttribute('d', `M ${pr.px - 6} ${pr.py} L ${pr.px + 6} ${pr.py} `
          + `M ${pr.px} ${pr.py - 6} L ${pr.px} ${pr.py + 6}`);
        cross.setAttribute('stroke', '#7CFC9A'); cross.setAttribute('stroke-width', '1.5');
        svg.appendChild(cross);
        const residual = Math.hypot(pr.px - p.px, pr.py - p.py);
        if (Number.isFinite(residual)) {
          const label = document.createElementNS(NS, 'text');
          label.setAttribute('x', p.px + 12); label.setAttribute('y', p.py + 18);
          label.setAttribute('fill', '#7CFC9A'); label.setAttribute('font-size', '12');
          label.textContent = `${residual.toFixed(1)}px`;
          svg.appendChild(label);
        }
      }
      const c = document.createElementNS(NS, 'circle');
      c.setAttribute('cx', Number.isFinite(p.px) ? p.px : p.x * W);
      c.setAttribute('cy', Number.isFinite(p.py) ? p.py : p.y * H);
      c.setAttribute('r', '10'); c.setAttribute('fill', 'none');
      c.setAttribute('stroke', '#7CFC9A'); c.setAttribute('stroke-width', '3');
      // 可拖动微调：拖的是显示位置，改的是 natural 像素（并取消已确认）
      c.setAttribute('class', 'qwen-anchor-drag');
      c.setAttribute('data-anchor-drag', p.templateId);
      c.setAttribute('pointer-events', 'all');
      svg.appendChild(c);
    });
    qwenRefreshManualControls(manual);
    const unmatchedQwen = picks.filter((_, i) => !pairMap.has(i)).length;
    const visibleMatched = picks.length - unmatchedQwen;
    if (els.qwenTemplateHint) {
      const unusedNote = (manual.confirmed && unmatchedQwen > 0)
        ? `应用时将不采用 ${unmatchedQwen} 个未对齐的 Qwen 点：只忽略其类型建议，`
          + '不据此判定这些点不存在；需要时请人工补点。'
        : '';
      els.qwenTemplateHint.textContent =
        `预览 ${candidate.templateId}：可见点匹配 ${visibleMatched}/${picks.length}，`
        + `模板缺失 ${missingNodes.length} 点（inferred），未匹配 Qwen ${unmatchedQwen} 点。`
        + `红圈=Qwen，蓝圈=模板，橙虚线圈=模板缺失，绿圈=人工锚点，黄线=匹配。`
        + (manual.confirmed ? `模板已确认；应用后才写地图。${unusedNote}` : '需至少 2 个锚点并点击“确认使用此模板”。');
    }
  }

  async function matchQwenTemplateManual() {
    const data = state.qwen;
    if (!data) return;
    const picks = qwenManualPicks(data);
    if (picks.length < 3) {
      if (els.qwenTemplateHint) els.qwenTemplateHint.textContent = '至少勾选 3 个可见节点';
      return;
    }
    const seq = ++state.qwenTemplateManualSeq;
    const layerPick = els.qwenTemplateLayer ? els.qwenTemplateLayer.value : '';
    const layer = layerPick ? Number(layerPick) : undefined;
    if (els.qwenTemplateHint) {
      els.qwenTemplateHint.textContent = `按层 ${layer == null ? '全部' : layer} 匹配 ${picks.length} 个节点中…`;
    }
    if (els.qwenTemplateSelect) { els.qwenTemplateSelect.hidden = true; els.qwenTemplateSelect.innerHTML = ''; }
    if (els.qwenTemplateClear) els.qwenTemplateClear.hidden = true;
    try {
      let matched = await matchQwenTemplate(picks, layer);
      let usedLayer = layer;
      let fellBack = false;
      if (layer != null && !((matched.data.candidates || []).length)) {
        // 层选错时不要直接判“无模板”：回退全层再找一次，并在提示里说明
        matched = await matchQwenTemplate(picks, undefined);
        usedLayer = undefined;
        fellBack = true;
      }
      if (seq !== state.qwenTemplateManualSeq || !qwenImportStillCurrent(data)) return;
      const list = (matched.data.candidates || []).slice(0, 8);
      if (!list.length) {
        if (els.qwenTemplateHint) {
          els.qwenTemplateHint.textContent =
            `层 ${layer == null ? '全部' : layer}、${picks.length} 个节点：没有可用模板；`
            + '可换一个层，或多勾选几个分布更开的点再试。';
        }
        return;
      }
      if (els.qwenTemplateHint) {
        els.qwenTemplateHint.textContent =
          `层 ${usedLayer == null ? '全部' : usedLayer}${fellBack ? `（原层 ${layer} 无候选，已回退全层）` : ''}`
          + ` · ${picks.length} 个节点：请在下方手动选一个模板。`;
      }
      state.qwenTemplateManual = {
        result: matched.data, candidate: null, list,
        index: -1, pairs: [], activeNodeId: null, calibrationMode: false,
        calibrated: null, confirmed: false, picks,
      };
      if (els.qwenTemplateSelect) {
        els.qwenTemplateSelect.innerHTML = '<option value="">请选择模板（必须手动选）…</option>'
          + list.map((c, i) =>
            `<option value="${i}">${esc(c.templateId)} · 匹配 ${c.score} · ${c.matched} 对</option>`).join('');
        els.qwenTemplateSelect.value = '';
        els.qwenTemplateSelect.hidden = false;
      }
      if (els.qwenTemplateClear) els.qwenTemplateClear.hidden = false;
      if (els.qwenTemplateConfirm) els.qwenTemplateConfirm.disabled = true;
      if (els.qwenTemplateNode) {
        els.qwenTemplateNode.innerHTML = '';
        els.qwenTemplateNode.hidden = true;
      }
      if (els.qwenTemplateCalibrate) els.qwenTemplateCalibrate.disabled = true;
      if (els.qwenTemplateOverlay) {
        els.qwenTemplateOverlay.innerHTML = '';
        els.qwenTemplateOverlay.hidden = true;
      }
      if (els.qwenTemplateCalibrateStatus) els.qwenTemplateCalibrateStatus.textContent = '';
      if (els.qwenTemplateHint) {
        els.qwenTemplateHint.textContent =
          `找到 ${list.length} 个候选模板：请在下拉里明确选一个，再选节点点原图中心对齐。`
          + '不会自动采用第一个。';
      }
    } catch (err) {
      if (seq === state.qwenTemplateManualSeq) {
        if (els.qwenTemplateHint) els.qwenTemplateHint.textContent = '模板匹配失败：' + (err.message || err);
      }
    }
  }

  function qwenRecogInfo(data, nodes) {
    const ap = Number.isFinite(data.ap) ? data.ap : null;
    const layer = Number.isFinite(data.layer) ? data.layer : null;
    const marker = (data.current && Number.isFinite(data.current.x) && Number.isFinite(data.current.y))
      ? { x: data.current.x, y: data.current.y } : null;
    let curId = null;
    let curDist = null;
    if (marker) {
      let best = Infinity;
      for (const n of nodes) {
        if (!Number.isFinite(n.x) || !Number.isFinite(n.y)) continue;
        const d = Math.hypot(n.x - marker.x, n.y - marker.y);
        if (d < best) { best = d; curId = n.id; }
      }
      if (curId && best <= 0.02) curDist = best;
      else { curId = null; curDist = null; }
    }
    return { ap, layer, curId, curDist, marker };
  }

  function renderQwenRecog(data, nodes) {
    if (!els.qwenRecogMeta) return;
    const info = qwenRecogInfo(data, nodes);
    const show = info.ap != null || info.layer != null || !!info.curId;
    els.qwenRecogMeta.hidden = !show;
    if (!show) return;
    els.qwenRecogAp.textContent = info.ap != null ? String(info.ap) : '未知';
    els.qwenRecogLayer.textContent = info.layer != null ? String(info.layer) : '未知';
    els.qwenRecogCurrent.textContent = info.curId
      ? `${info.curId}（距 ${((info.curDist || 0) * 100).toFixed(1)}%）`
      : (info.marker ? '按 YOU ARE HERE 标记新建点位（未确认）' : '未识别');
    if (els.qwenRecogUse) els.qwenRecogUse.checked = true;
    if (els.qwenRecogKeep) els.qwenRecogKeep.checked = false;
    els.qwenRecogMeta.title = (info.ap != null && Number(state.map.ap) !== info.ap)
      || (info.layer != null && Number(state.map.layer) !== info.layer)
      ? '识别值与当前地图不同：导入新地图时可选使用识别值或保留手填值' : '';
  }

  function renderQwen(data, pending) {
    if (!window.BlackflowMerge.qwenStillValid(pending, state.qwenSeq, state.revision)) return false;
    resetQwenImportChoice();
    resetQwenTemplateManual();
    if (els.qwenTemplateLayer) {
      els.qwenTemplateLayer.value = (state.map && [1, 2, 3, 4, 5].includes(Number(state.map.layer)))
        ? String(Number(state.map.layer)) : '';
    }
    state.qwen = { ...data, token: pending.token, frameId: pending.frameId,
      openedRevision: pending.openedRevision };
    const nodes = data.nodes || [];
    const blanks = nodes.filter(isBlankQwenCandidate).length;
    const nodesHtml = nodes.length ? nodes.map((n, i) => {
      const blank = isBlankQwenCandidate(n);
      return `
      <label class="cand-row${blank ? ' cand-blank' : ''}">
        <input type="checkbox" class="qwen-pick" value="${i}" checked>
        <span class="mono">q${i + 1}</span>
        <span class="cand-type">${blank ? (n.unlabeledDot ? '空白' : '[空/无标签]') : esc(n.label || typeName(n.type))}</span>
        <select class="qwen-type" data-index="${i}" title="Qwen 类型可在此修正">${qwenTypeOptions(n.type || 'unknown')}</select>
        <span class="cand-type">model=${esc(n.modelType || 'unknown')}</span>
        <span class="cand-conf">${esc(String(n.x))}, ${esc(String(n.y))}</span>
        <span class="cand-conf">${Math.round((n.confidence || 0) * 100)}%</span>
      </label>`;
    }).join('') : '<p class="hint">未返回节点。</p>';
    const unverifiedEdges = (data.edges || []).filter((e) => e.pixelStatus === 'unverified' || e.suspectedNoPath);
    const edgesHtml = unverifiedEdges.length ? `
      <p class="hint">疑似无通路（像素未验证，默认不采用）：勾选可恢复为未确认候选。</p>
      ${unverifiedEdges.map((e) => `
      <label class="cand-row">
        <input type="checkbox" class="edge-pick" value="${e.from}|${e.to}" data-cells="${e.cells || 1}">
        <span class="mono">q${Number(e.from) + 1}→q${Number(e.to) + 1}</span>
        <span class="cand-type">${e.cellsKnown === false ? '格数未知' : (e.cells || 1) + ' 格'} · 像素未验证</span>
      </label>`).join('')}` : '';
    els.qwenList.innerHTML = nodesHtml + edgesHtml;
    els.qwenStatus.textContent = data.isMap
      ? `识别为地图；当前 ${nodes.length} 个候选${blanks ? `，其中 ${blanks} 个空白点位（已默认勾选，可取消）` : ''}`
        + `${data.idealDomain && data.idealDomain.present ? `；实托邦影响 ${(data.idealDomain.affected || []).length} 个节点（未确认）` : ''}。类型可修正，数量不保证完整。`
      : '识别为非地图；未改动地图。';
    els.qwenMeta.textContent = `model=${data.model || '?'} · ${data.elapsedMs || 0} ms · frame=${pending.frameId} · 未确认`;
    if (els.qwenSourceTitle) {
      els.qwenSourceTitle.textContent = `线上识图（${data.model || '未知模型'}）候选 · 未应用前不改地图`;
    }
    renderQwenRecog(data, nodes);
    els.qwenApply.disabled = !nodes.length || !data.isMap;
    els.qwenTemplateStatus.textContent = (els.qwenUseTemplate && els.qwenUseTemplate.checked)
      ? '导入时优先套用已知地图模板（结构 inferred，类型仍来自 Qwen/人工）' : '';
    return true;
  }


  let visionRequest = 0;
  async function refreshVisionStatus() {
    const request = ++visionRequest;
    els.btnShot.disabled = true;
    els.visionStatus.classList.remove('ready');
    els.visionStatus.textContent = '正在检查配置…';
    try {
      const res = await fetch('/api/vision/status', { cache: 'no-store' });
      if (!res.ok) throw new Error('status');
      const data = await res.json();
      if (request !== visionRequest) return;
      const ds = data.providers?.deepseek;
      if (!ds?.configured) {
        els.visionStatus.textContent = '未配置。可在服务端设置 API Key 或 vision.json。';
        return;
      }
      els.visionStatus.textContent = ds.model ? '已配置 · ' + ds.model : '已配置';
      els.visionStatus.classList.add('ready');
      els.btnShot.disabled = false;
    } catch {
      if (request === visionRequest) els.visionStatus.textContent = '无法检查配置，请重新展开高级设置重试。';
    }
  }
  async function analyzeQwenBase64(imageBase64, meta = {}) {
    const token = ++state.qwenSeq;
    const pending = {
      token,
      frameId: meta.frameId || ('qwen-' + Date.now()),
      openedRevision: meta.openedRevision == null ? state.revision : meta.openedRevision,
    };
    state.qwenPending = pending;
    state.qwen = null;
    resetQwenTemplateManual();
    resetQwenImportChoice();
    els.qwenModal.hidden = false;
    // 只走线上识图：provider=deepseek 是服务端兼容参数名，实际模型见返回
    const provider = 'deepseek';
    const providerLabel = '线上识图';
    els.qwenList.innerHTML = `<p class="hint">${providerLabel} 识别中…超时/无效 JSON 不会改动地图。</p>`;
    els.qwenStatus.textContent = `识别中…（${providerLabel}）`;
    els.qwenMeta.textContent = `frame=${pending.frameId}`;
    els.qwenApply.disabled = true;
    if (els.qwenConfirmExists) els.qwenConfirmExists.checked = false;
    els.qwenPreview.src = 'data:image/png;base64,' + imageBase64;
    try {
      // 坐标绑定：把实际上传尺寸一起发过去，服务端按原图/裁剪变换归一化
      const frame = await new Promise((resolve) => {
        const probe = new Image();
        probe.onload = () => resolve({ width: probe.naturalWidth, height: probe.naturalHeight });
        probe.onerror = () => resolve({});
        probe.src = 'data:image/png;base64,' + imageBase64;
      });
      const resp = await fetch('/api/qwen/analyze', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ imageBase64, provider, frame }),
      });
      const data = await resp.json();
      if (!resp.ok) {
        let detail = data.error;
        if (typeof detail === 'string') {
          try { const parsed = JSON.parse(detail); detail = parsed.message || detail; } catch (e) { /* 保留原文 */ }
        } else if (detail && detail.message) { detail = detail.message; }
        throw new Error(detail || ('HTTP ' + resp.status));
      }
      if (!renderQwen(data, pending)) {
        els.qwenStatus.textContent = '这个 Qwen 结果已过期；未改动地图。';
        els.qwenList.innerHTML = '';
      }
    } catch (err) {
      if (window.BlackflowMerge.qwenStillValid(pending, state.qwenSeq, state.revision)) {
        els.qwenList.innerHTML = '';
        els.qwenStatus.textContent = providerLabel + ' 失败；旧地图未改动。' + (err.message || '');
        els.qwenApply.disabled = true;
      }
    }
  }

  async function captureQwen() {
    if (captureState.busy) return;
    captureState.busy = true;
    els.btnQwen.disabled = true;
    const revision = state.revision;
    try {
      const resp = await fetch('/api/capture', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ revision }),
      });
      const data = await resp.json();
      if (!data.imageBase64) throw new Error((data.error && data.error.message) || '捕获没有返回 PNG');
      if (data.revision !== undefined && data.revision !== revision) throw new Error('捕获期间地图已修改');
      await analyzeQwenBase64(data.imageBase64, {
        frameId: data.captureId || ('capture-' + Date.now()), openedRevision: revision,
      });
    } catch (err) {
      toast('Qwen 捕获失败：' + err.message, true);
    } finally {
      captureState.busy = false;
      els.btnQwen.disabled = false;
    }
  }

  async function analyzeQwenFile(file) {
    if (!file || !els.advanced.open || els.btnShot.disabled) return;
    if (!/png$/i.test(file.type || '') && !/jpe?g$/i.test(file.type || '')
        && !/\.(png|jpe?g)$/i.test(file.name || '')) {
      toast('导入截图目前只接受 PNG / JPEG', true);
      return;
    }
    if (file.size > 16 * 1024 * 1024) { toast('图片太大（上限 16MB）', true); return; }
    if (els.btnQwenUpload) els.btnQwenUpload.disabled = true;
    try {
      const buffer = await file.arrayBuffer();
      await analyzeQwenBase64(arrayBufferToBase64(buffer), {
        frameId: 'upload-' + Date.now(), openedRevision: state.revision,
      });
    } finally {
      if (els.btnQwenUpload) els.btnQwenUpload.disabled = false;
    }
  }

  async function matchQwenTemplate(nodes, layerOverride) {
    const layer = layerOverride != null ? layerOverride
      : (state.map && Number.isFinite(Number(state.map.layer))
        ? Number(state.map.layer) : undefined);
    const resp = await fetch('/api/templates/match', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        nodes: nodes.map((n) => ({ x: n.x, y: n.y })),
        top: 3,
        ...(layer != null ? { layer } : {}),
      }),
    });
    const data = await resp.json();
    if (!resp.ok) throw new Error(data.error || ('HTTP ' + resp.status));
    const candidate = (data.candidates && data.candidates[0]) || null;
    return { data, candidate, accepted: !!data.accepted };
  }

  function remapUiNodeReferences(oldToFinal) {
    const mapped = (id) => (oldToFinal && oldToFinal.has(String(id))
      ? oldToFinal.get(String(id)) : null);
    if (state.selected && state.selected.kind === 'node') {
      const next = mapped(state.selected.id);
      state.selected = next ? { kind: 'node', id: next } : null;
    } else if (state.selected && state.selected.kind === 'edge') {
      const from = mapped(state.selected.from);
      const to = mapped(state.selected.to);
      state.selected = from && to ? { kind: 'edge', from, to } : null;
    }
    if (state.linkFrom) {
      state.linkFrom = mapped(state.linkFrom);
    }
  }

  // Qwen 建议点与模板节点的匹配容差（normalized 空间）。
  const QWEN_PICK_TOL_NS = 0.04;

  // 预览与应用共用：模板节点 ↔ 已勾选 Qwen 点的最近匹配（每个点最多用一次）。
  function matchPicksToTemplateNodes(tplNodes, picks, tol) {
    const used = new Set();
    const matched = [];
    (tplNodes || []).forEach((tn, ti) => {
      let best = -1;
      let bestD = tol;
      (picks || []).forEach((p, i) => {
        if (used.has(i)) return;
        const d = Math.hypot((p.x || 0) - tn.x, (p.y || 0) - tn.y);
        if (d <= bestD) { best = i; bestD = d; }
      });
      if (best >= 0) {
        used.add(best);
        matched.push({ templateIndex: ti, templateId: tn.id, qwenIndex: best, dist: bestD });
      }
    });
    return { matched, used };
  }

  // 用人工锚点定出的模板几何生成节点；Qwen 仅在容差内提供类型建议。
  // The reviewed dropdown wins over the original model label, including a
  // deliberate reset to generic unknown. Only explicit fog kinds are eligible.
  function reviewedCandidateType(pick) {
    const type = pick && pick.type || 'unknown';
    const unknownKind = type === 'unknown_fierce' ? 'combat'
      : type === 'unknown_sly' ? 'event' : null;
    const revealed = type !== 'unknown' && !unknownKind;
    return {
      type, revealed, unknownKind, fogCandidate: !!unknownKind,
      knowledgeReason: !pick ? 'template-inferred'
        : unknownKind ? 'game-fog' : 'recognition-uncertain',
    };
  }

  function buildManualTemplateNodes(calibrated, picks, opts) {
    const tol = opts.tolNs == null ? QWEN_PICK_TOL_NS : opts.tolNs;
    const confirmExists = !!opts.confirmExists;
    const frameId = opts.frameId || null;
    const tplNodes = calibrated.nodes || [];
    const pickMatch = matchPicksToTemplateNodes(tplNodes, picks, tol);
    const used = pickMatch.used;
    const matched = pickMatch.matched;
    const nodes = tplNodes.map((tn, ti) => {
      const hit = matched.find((m) => m.templateIndex === ti) || null;
      const suggestion = hit ? picks[hit.qwenIndex] : null;
      const review = reviewedCandidateType(suggestion);
      return normalizeNode({
        id: tn.id,
        // 位置来自人工锚点标定后的模板，不用 Qwen 坐标
        x: tn.x, y: tn.y,
        ...review,
        confirmed: false,
        source: 'manual-template',
        positionSource: 'manual-anchors',
        templateId: calibrated.templateId || null,
        similarity: suggestion ? suggestion.confidence : null,
        status: 'candidate-imported',
        // 位置、类型、存在、完成态分开：这里只标位置来源
        typeStatus: review.revealed ? 'suggested' : 'unknown',
        existsConfirmed: suggestion ? confirmExists : false,
        completionStatus: 'unknown',
        inferred: !suggestion,
      });
    });
    // 类型建议保留来源，便于复核；不按列表顺序绑定。
    // 距离只写明确单位：normalized（匹配器空间）与按当前帧 W/H 换算的像素距离，
    // 不再用固定 1919 宽度冒充像素距离。
    const frame = opts.frame || {};
    const fw = Number.isFinite(frame.W) ? frame.W : 0;
    const fh = Number.isFinite(frame.H) ? frame.H : 0;
    nodes.forEach((n) => {
      const m = matched.find((x) => x.templateId === n.id);
      if (!m) return;
      const src = picks[m.qwenIndex];
      n.qwenLabel = src.rawLabel || src.label || '';
      n.qwenModelType = src.modelType || null;
      n.qwenTypeSuggestion = src.type || 'unknown';
      n.qwenDistNormalized = Math.round(m.dist * 1e4) / 1e4;
      n.qwenAnchorDistPx = (fw > 0 && fh > 0)
        ? Math.round(Math.hypot(((src.x || 0) - n.x) * fw, ((src.y || 0) - n.y) * fh) * 10) / 10
        : null;
      n.qwenFrameId = frameId;
    });
    const edges = (calibrated.edges || []).map(([a, b]) => ({
      from: a, to: b, cells: 1, observed: false, source: 'manual-template',
      structureStatus: 'needs-review', cellsStatus: 'inferred',
      frameId, templateId: calibrated.templateId || null, templateVersion: null,
      confirmationSource: null,
    }));
    return {
      nodes, edges, matched,
      typed: nodes.filter((n) => n.typeStatus === 'suggested').length,
      missing: nodes.filter((n) => n.inferred).length,
      unusedQwen: picks.length - used.size,
    };
  }

  function qwenImportStillCurrent(data) {
    return state.qwen === data
      && window.BlackflowMerge.qwenStillValid(data, state.qwenSeq, state.revision);
  }

  async function applyQwenCandidates() {
    try {
      await applyQwenCandidatesInner();
    } catch (err) {
      console.error('Qwen import failed', err);
      toast('导入失败：' + (err && err.message ? err.message : String(err)), true);
    }
  }

  async function applyQwenCandidatesInner() {
    const data = state.qwen;
    if (!data || !data.isMap) return;
    if (!qwenImportStillCurrent(data)) {
      toast('Qwen 候选已过期（关闭/重截/改图），请重新识别', true);
      closeQwen();
      return;
    }
    const confirmExists = !!(els.qwenConfirmExists && els.qwenConfirmExists.checked);
    const picks = [...els.qwenList.querySelectorAll('.qwen-pick:checked')]
      .map((el) => {
        const idx = Number(el.value);
        const row = el.closest('.cand-row');
        const chosen = row && row.querySelector('.qwen-type')
          ? row.querySelector('.qwen-type').value : 'unknown';
        return { ...(data.nodes[idx] || {}), type: chosen || 'unknown', _srcIndex: idx };
      }).filter((n) => n && n.id != null || n && n.x != null);
    if (!picks.length) { toast('没有勾选候选', true); return; }
    // Deduplicate exact/near-identical candidates first; conflicting labels stay
    // as alternatives for review instead of being silently dropped.
    const uniquePicks = [];
    picks.forEach((n) => {
      const duplicate = uniquePicks.find((o) => Math.abs(o.x - n.x) < 0.005
        && Math.abs(o.y - n.y) < 0.005 && (o.label || '') === (n.label || ''));
      if (!duplicate) uniquePicks.push(n);
    });
    let rawNodes = uniquePicks.map((n, i) => {
      const review = reviewedCandidateType(n);
      const node = normalizeNode({
        id: `q${i + 1}`, x: n.x, y: n.y, ...review,
        confirmed: false, source: 'qwen',
        similarity: n.confidence,
        status: confirmExists ? 'agent-reviewed' : 'candidate-imported',
        typeStatus: review.revealed ? 'reviewed' : 'unknown',
        existsConfirmed: confirmExists, completionStatus: 'unknown',
        idealSource: !!n.idealSource || n.type === 'ideal_source',
        idealDomain: !!n.idealDomain,
      });
      node.qwenLabel = n.rawLabel || n.label || '';
      node.label = n.label == null ? '' : String(n.label);
      node.qwenModelType = n.modelType || null;
      node.qwenCanonicalType = n.type || 'unknown';
      node.qwenFrameId = data.frameId;
      // 空白点位在导入后仍保留标记（label 保持空白，不额外命名）
      if (n.unlabeledDot && review.type === 'unknown') {
        node.unlabeledDot = true;
      }
      return node;
    });
    let rawEdges = [];
    let unverifiedCandidates = [];
    let templateApplied = false;
    let pendingManualCurrent = null;
    const idxToNodeId = new Map();
    uniquePicks.forEach((n, i) => { if (rawNodes[i]) idxToNodeId.set(n._srcIndex, rawNodes[i].id); });
    // YOU ARE HERE 标记不是已识别节点：按标记坐标新建「当前位置（未确认）」，不拿最近节点冒充
    const recogMarker = (data.current && Number.isFinite(data.current.x) && Number.isFinite(data.current.y))
      ? data.current : null;
    let recogCurrentId = null;
    if (recogMarker) {
      const near = rawNodes.find((n) => Math.hypot(n.x - recogMarker.x, n.y - recogMarker.y) <= 0.02);
      if (near) recogCurrentId = near.id;
      else {
        const markerNode = normalizeNode({
          id: 'qcur', x: recogMarker.x, y: recogMarker.y, type: 'unknown',
          revealed: true, confirmed: false, source: 'qwen',
          status: 'candidate-imported', knowledgeReason: 'recognition-uncertain',
          typeStatus: 'unknown', existsConfirmed: false, completionStatus: 'unknown',
        });
        markerNode.label = '当前位置（未确认）';
        markerNode.unlabeledDot = true;
        markerNode.qwenFrameId = data.frameId;
        rawNodes.push(markerNode);
        recogCurrentId = 'qcur';
      }
    }
    const manual = state.qwenTemplateManual;
    const manualTemplate = manual && manual.candidate;
    if (els.qwenUseTemplate && els.qwenUseTemplate.checked && manual && !manualTemplate) {
      els.qwenTemplateStatus.textContent = '已匹配到候选模板，但尚未明确选择：请在下拉里选一个模板并完成锚点对齐。';
      toast('先明确选择模板并完成锚点对齐，再应用', true);
      return;
    }
    if (els.qwenUseTemplate && els.qwenUseTemplate.checked && manualTemplate) {
      if (!manual.confirmed) {
        const fit = manual.calibrated;
        if (fit && !fit.ok) {
          els.qwenTemplateStatus.textContent = `不可应用：${fit.reason}`;
          toast(`不可应用：${fit.reason}`, true);
          return;
        }
        els.qwenTemplateStatus.textContent = '手动模板尚未确认：请至少标定 2 点并点击“确认使用此模板”。';
        toast('先标定并确认模板，再应用', true);
        return;
      }
      // 几何只来自「人工锚点 + 模板统一缩放」，不再用 Qwen 全图坐标定位置。
      // Qwen 只在容差内提供类型建议，且不按列表顺序绑定。
      const calibrated = (manual.calibrated && manual.calibrated.ok)
        ? manual.calibrated.candidate : null;
      if (!calibrated) {
        const why = (manual.calibrated && manual.calibrated.reason) || '锚点未完成';
        els.qwenTemplateStatus.textContent = `不可应用：${why}`;
        toast(`不可应用：${why}`, true);
        return;
      }
      const tolNs = 0.04;
      const placed = buildManualTemplateNodes(calibrated, uniquePicks, {
        tolNs, confirmExists, frameId: data.frameId, frame: qwenImageSize(),
      });
      rawNodes = placed.nodes;
      rawEdges = placed.edges;
      templateApplied = true;
      const curSel = els.qwenCurrentNode ? els.qwenCurrentNode.value : '';
      pendingManualCurrent = curSel || null;
      els.qwenTemplateStatus.textContent =
        `已用手动模板 ${manualTemplate.templateId}（锚点 ${manual.pairs.length} 点，统一 scale=${manual.calibrated.scale.toFixed(3)}；`
        + `模板 ${rawNodes.length} 点/${rawEdges.length} 边，其中带 Qwen 类型建议 ${placed.typed} 点、`
        + `未匹配 ${placed.missing} 点 inferred、未用 Qwen 点 ${placed.unusedQwen} 个）`;
    } else if (els.qwenUseTemplate && els.qwenUseTemplate.checked && rawNodes.length >= 3) {
      try {
        els.qwenTemplateStatus.textContent = '匹配已知地图模板…';
        const matched = await matchQwenTemplate(rawNodes);
        if (!qwenImportStillCurrent(data)) return;
        if (matched.accepted && matched.candidate) {
          const rec = templateReconciliation(matched.candidate, { nodes: rawNodes }, data.frameId);
          if (rec.pendingNodes.length) {
            els.qwenTemplateStatus.textContent =
              `模板命中 ${matched.candidate.label || matched.candidate.templateId}，`
              + `但有 ${rec.pendingNodes.length} 个 Qwen 点未对齐；未套用模板。`;
            toast(`模板有 ${rec.pendingNodes.length} 个未对齐点；请调整勾选/模板后再导入`, true);
            return;
          }
          rawNodes = rec.nodes;
          rawEdges = rec.edges;
          templateApplied = true;
          els.qwenTemplateStatus.textContent =
            `已套用模板 ${matched.candidate.label || matched.candidate.templateId}`
            + `（结构 inferred；${rawNodes.length} 点/${rawEdges.length} 边，类型仍来自 Qwen/人工）`;
        } else {
          const why = (matched.data && matched.data.reason) || '匹配不足';
          els.qwenTemplateStatus.textContent = `模板未可靠匹配：${why}；未自动套用。`;
        }
      } catch (err) {
        if (!qwenImportStillCurrent(data)) return;
        els.qwenTemplateStatus.textContent = '模板匹配失败：' + (err.message || err) + '；未自动套用。';
      }
    }
    if (!qwenImportStillCurrent(data)) {
      console.warn('stale template response discarded');
      return;
    }
    if (!templateApplied) {
      // 线上识图的边只作为“未确认候选”保留，供逐条在原图核对；绝不自动当可走边
      const isOnline = data.source === 'deepseek-online' || data.provider === 'deepseek';
      const modelEdges = isOnline && Array.isArray(data.edges) ? data.edges : [];
      const present = new Set(rawNodes.map((n) => n.id));
      const seen = new Set();
      const mapped = [];
      unverifiedCandidates = [];
      for (const e of modelEdges) {
        const from = idxToNodeId.get(Number(e && e.from));
        const to = idxToNodeId.get(Number(e && e.to));
        if (!from || !to || from === to || !present.has(from) || !present.has(to)) continue;
        const key = String(from) < String(to) ? from + '|' + to : to + '|' + from;
        if (seen.has(key)) continue;
        seen.add(key);
        const cells = Math.max(1, Math.min(4, Number(e && e.cells) || 1));
        const base = { from, to, cells, cellsKnown: e.cellsKnown !== false,
          cellsSource: e.cellsSource || 'model', observed: false, source: 'screenshot',
          structureStatus: 'needs-review' };
        if (e.pixelStatus === 'unverified' || e.suspectedNoPath) {
          // 像素未验证：默认不采用，保留为可恢复候选；勾选了才恢复
          unverifiedCandidates.push({ ...base, pixelStatus: 'unverified', suspectedNoPath: true });
          continue;
        }
        mapped.push(base);
      }
      for (const el of els.qwenList.querySelectorAll('.edge-pick:checked')) {
        const [fi, ti] = String(el.value || '').split('|').map(Number);
        const from = idxToNodeId.get(fi);
        const to = idxToNodeId.get(ti);
        if (!from || !to || from === to) continue;
        if (mapped.some((x) => x.from === from && x.to === to)) continue;
        mapped.push({ from, to, cells: Math.max(1, Math.min(4, Number(el.dataset.cells) || 1)),
          cellsKnown: false, cellsSource: 'unknown', observed: false, source: 'screenshot',
          structureStatus: 'needs-review', pixelStatus: 'unverified', suspectedNoPath: true });
      }
      if (mapped.length) {
        rawEdges = mapped;
        els.qwenTemplateStatus.textContent =
          `保留模型连线 ${mapped.length} 条作为未确认候选（不是可走边）；疑似无通路 ${unverifiedCandidates.length} 条默认不采用。`;
      } else {
        rawEdges = (els.qwenAutoEdges && els.qwenAutoEdges.checked)
          ? inferCandidateEdges(rawNodes) : [];
      }
    }
    const match = window.BlackflowMerge.matchNodes(state.map.nodes, rawNodes);
    const partialMatch = state.map.nodes.length > 0 && !match.reliable;
    const action = state.qwenImportAction;
    // 配准不可靠时必须由用户明确选“合并 / 新地图”，不能自动覆盖旧图
    if (partialMatch && !action) {
      showQwenImportWarning(match, rawNodes.length);
      return;
    }

    const oldCurrent = state.map.current;
    const oldCurrentConfirmed = !!state.map.currentConfirmed;
    state.undoSnapshot = JSON.parse(JSON.stringify(state.map));
    if (action === 'new') {
      const recog = qwenRecogInfo(data, rawNodes);
      const useRecog = !!(els.qwenRecogUse && els.qwenRecogUse.checked
        && els.qwenRecogMeta && !els.qwenRecogMeta.hidden);
      const cur = pendingManualCurrent
        && rawNodes.some((n) => String(n.id) === String(pendingManualCurrent))
        ? pendingManualCurrent
        : (useRecog && recogCurrentId ? recogCurrentId : null);
      state.map = normalizeMap({
        ...state.map,
        memoryStart:null, manualStart:null, memoryNodeCount:null, memoryZoneId: null, memoryZone: null, memorySession: null,
        ap: useRecog && recog.ap != null ? recog.ap : state.map.ap,
        layer: useRecog && recog.layer != null ? recog.layer : state.map.layer,
        nodes: rawNodes,
        edges: rawEdges,
        candidateEdges: unverifiedCandidates,
        idealDomain: data.idealDomain || null,
        pendingNodes: [],
        pendingEdges: [],
        current: cur,
        currentConfirmed: false,
      });
      state.qwenImportAction = null;
      state.selected = null;
      state.linkFrom = null;
      els.btnUndoImport.hidden = false;
      touch();
      renderAll(); saveMap(); schedulePlan();
      closeQwen();
      const apNote = useRecog && recog.ap != null ? `AP=${recog.ap} ` : '';
      const layerNote = useRecog && recog.layer != null ? `层=${recog.layer} ` : '';
      toast(`已作为新地图导入；${rawNodes.length} 候选、${rawEdges.length} 条未确认连线；`
        + (apNote || layerNote ? `${apNote}${layerNote}取自识图；` : '')
        + (cur ? `当前点=${cur}（未确认）` : '当前位置需人工指定'));
      return;
    }

    const merged = window.BlackflowMerge.mergeCandidates({
      oldNodes: state.map.nodes, oldEdges: state.map.edges,
      rawNodes, rawEdges, preserve: true, keepUnmatchedOld: true,
      currentOldId: oldCurrent, currentNewId: pendingManualCurrent, match,
    });
    state.qwenImportAction = null;
    state.map.current = merged.current || null;
    // 手动指定的当前点来自模板，未经用户确认完成态，一律不自动 confirmed
    state.map.currentConfirmed = (pendingManualCurrent && merged.current === pendingManualCurrent)
      ? false : (merged.current ? oldCurrentConfirmed : false);
    remapUiNodeReferences(merged.oldToFinal);
    els.btnUndoImport.hidden = false;
    state.map.nodes = merged.nodes;
    state.map.edges = merged.edges;
    if (data.idealDomain) state.map.idealDomain = data.idealDomain;
    state.map.candidateEdges = unverifiedCandidates.filter((e) =>
      state.map.nodes.some((n) => n.id === e.from) && state.map.nodes.some((n) => n.id === e.to));
    touch();
    renderAll(); saveMap(); schedulePlan();
    closeQwen();
    toast(`已导入 ${rawNodes.length} 个 Qwen 候选、${rawEdges.length} 条推断连线`
      + (partialMatch ? '；未完全配准，已保留未匹配的旧节点/边' : '')
      + `；存在确认=${confirmExists ? '是' : '否'}，未补迷雾`);
  }

  // ------------------------------------------------------------------
  // 渲染总入口
  // ------------------------------------------------------------------
  function renderCandidateEdges() {
    const box = document.querySelector('#candidate-edge-block');
    const list = document.querySelector('#candidate-edge-list');
    if (!box || !list) return;
    const ces = (state.map && state.map.candidateEdges) || [];
    if (!ces.length) { box.hidden = true; list.innerHTML = ''; return; }
    box.hidden = false;
    list.innerHTML = ces.map((e, i) => `
      <div class="cand-row">
        <span class="mono">${esc(e.from)}→${esc(e.to)}</span>
        <span class="cand-conf">${e.cellsKnown === false ? '格数未知' : (e.cells || 1) + ' 格'} · 像素未验证</span>
        <button class="btn-mini" data-cand="${i}" type="button">采用</button>
      </div>`).join('');
  }

  function renderAll() {
    renderMap();
    renderCurrentSelect();
    renderSelected();
    renderCandidateEdges();
    renderResults(state.result);
  }

  // ------------------------------------------------------------------
  // 事件绑定
  // ------------------------------------------------------------------
  function bindEvents() {
    els.explorationList.addEventListener('click', evt => {
      const card = evt.target.closest('.card-explore');
      if (!card || evt.target.closest('details, a, button:not(.explore-toggle), input, label, select, textarea')) return;
      const index = Number(card.querySelector('.explore-toggle').dataset.index);
      if (!state.result?.exploration?.[index]) return;
      setRoutePreview(index === state.exploreIndex ? null : index);
      if (matchMedia('(max-width: 1040px)').matches) els.map.scrollIntoView({block:'nearest'});
    });
    $('#explore-back').onclick = () => {
      const button = els.explorationList.querySelector('.explore-toggle[aria-pressed=true]');
      setRoutePreview();
      button?.focus();
    };
    $('.panel-right')?.addEventListener('click', evt => {
      const target = evt.target.closest('.mem-target');
      if (!target || !nodeById(target.dataset.target)) return;
      select({kind:'node', id:target.dataset.target});
    });
    document.addEventListener('click', (evt) => {
      const btn = evt.target.closest('[data-cand]');
      if (!btn) return;
      const idx = Number(btn.dataset.cand);
      const ces = (state.map && state.map.candidateEdges) || [];
      const cand = ces[idx];
      if (!cand) return;
      const edge = normalizeEdge({ ...cand, observed: false, structureStatus: 'needs-review' });
      if (edge) state.map.edges.push(edge);
      state.map.candidateEdges = ces.filter((_, i) => i !== idx);
      touch(); saveMap(); renderAll(); schedulePlan();
      toast('已恢复为未确认连线；仍需人工核对/确认后才参与规划');
    });
    document.querySelectorAll('.mode-btn').forEach((btn) => btn.addEventListener('click', () => setMode(btn.dataset.mode)));

    els.map.addEventListener('click', (evt) => {
      const nodeEl = evt.target.closest('[data-kind=node]');
      if (nodeEl) { onNodeClick(nodeEl.dataset.id); return; }
      const edgeEl = evt.target.closest('[data-kind=edge]');
      if (edgeEl) { select({ kind: 'edge', from: edgeEl.dataset.from, to: edgeEl.dataset.to }); return; }
      if (state.mode === 'add' && evt.target.closest('#map')) {
        const pt = mapPoint(evt);
        if (pt.x >= 0 && pt.x <= 1 && pt.y >= 0 && pt.y <= 1) addNodeAt(pt.x, pt.y);
      }
    });

    els.map.addEventListener('contextmenu', (evt) => {
      evt.preventDefault();
      const nodeEl = evt.target.closest('[data-kind=node]');
      if (!nodeEl) return;
      state.map.current = nodeEl.dataset.id;
      state.map.currentConfirmed = false;
      touch();
      renderAll(); saveMap(); schedulePlan();
      toast('已设为当前位置，请点「确认当前位置」后再规划');
    });

    els.map.addEventListener('keydown', (evt) => {
      if (evt.key === 'Delete' || evt.key === 'Backspace') {
        const id = evt.target.closest('[data-kind=node]') && evt.target.closest('[data-kind=node]').dataset.id;
        if (id) { evt.preventDefault(); removeNode(id); }
      }
    });

    // Convert through the SVG viewBox so resizing or centering the grid does not shift edits.
    function mapPoint(evt) {
      const p = new DOMPoint(evt.clientX, evt.clientY).matrixTransform(els.map.getScreenCTM().inverse());
      return {x:p.x / 1000, y:p.y / 640};
    }
    els.map.addEventListener('pointerdown', evt => {
      const el = evt.target.closest('[data-kind=node]');
      if (!el || state.mode !== 'select' || evt.button !== 0 || !evt.isPrimary) return;
      const node = nodeById(el.dataset.id);
      if (!node) return;
      const pt = mapPoint(evt);
      state.dragging = { id:node.id, pointer:evt.pointerId, x:evt.clientX, y:evt.clientY,
        dx:pt.x-node.x, dy:pt.y-node.y, moved:false };
      els.map.setPointerCapture(evt.pointerId);
    });
    els.map.addEventListener('pointermove', evt => {
      const drag = state.dragging;
      if (!drag || drag.pointer !== evt.pointerId) return;
      if (!drag.moved && Math.hypot(evt.clientX-drag.x, evt.clientY-drag.y) < 4) return;
      const node = nodeById(drag.id);
      if (!node) return;
      const pt = mapPoint(evt);
      node.x = clamp(pt.x - drag.dx, 0.02, 0.98);
      node.y = clamp(pt.y - drag.dy, 0.03, 0.97);
      drag.moved = true;
      renderMap();
    });
    const endDrag = evt => {
      const drag = state.dragging;
      if (!drag || drag.pointer !== evt.pointerId) return;
      state.dragging = null;
      if (drag.moved) { touch(); saveMap(); schedulePlan(); }
      else if (evt.type === 'pointerup' && nodeById(drag.id)) select({kind:'node',id:drag.id});
    };
    ['pointerup', 'pointercancel', 'lostpointercapture'].forEach(event => els.map.addEventListener(event, endDrag));

    // 节点面板
    els.selNodeType.addEventListener('change', () => {
      const n = currentSelNode();
      if (!n) return;
      if (n.source === 'memory') {
        n.label = null;
        n.manualType = true;
        n.memoryReviewed = false;
        n.unlabeledDot = els.selNodeType.value === 'forest_empty';
      }
      n.type = els.selNodeType.value;
      if(n.type!=='random_event')n.ending2Clue=false;
      if(n.type!=='destiny_point')n.ending2Entry=n.ending4Prelude=false;
      n.unknownKind = n.type === 'unknown_fierce' ? 'combat' : n.type === 'unknown_sly' ? 'event' : null;
      n.revealed = n.type !== 'unknown' && !n.unknownKind;
      n.idealSource = n.type === 'ideal_source' || (!n.manualIdeal && state.map.idealDomain?.sourceNode===n.id);
      n.confirmed = n.revealed;
      n.existsConfirmed = true;
      n.typeStatus = n.revealed ? 'confirmed' : 'unknown';
      n.knowledgeReason = n.revealed ? 'confirmed' : n.unknownKind ? 'game-fog' : 'recognition-uncertain';
      touch(); renderAll(); saveMap(); schedulePlan();
    });
    els.nExists.addEventListener('change', () => {
      const n = currentSelNode();
      if (!n) return;
      // 只确认“存在”；类型、完成态、迷雾/识别不确定性各有自己的控件，这里绝不代劳
      n.existsConfirmed = !!els.nExists.checked;
      touch(); renderAll(); saveMap(); schedulePlan();
    });
    els.nCompletion.addEventListener('change', () => {
      const n = currentSelNode();
      if (!n) return;
      if (n.source === 'memory') n.manualCompletion = els.nCompletion.value !== 'unknown';
      n.completionStatus = els.nCompletion.value;
      n.completed = n.completionStatus === 'completed';
      touch(); renderAll(); saveMap(); schedulePlan();
    });
    [['nRevealed', 'revealed'], ['nCompleted', 'completed'], ['nRepeatable', 'repeatable'], ['nIdeal', 'idealSource'], ['nLocked', 'locked']].forEach(([el, key]) => {
      els[el].addEventListener('change', () => {
        const n = currentSelNode();
        if (!n) return;
        n[key] = els[el].checked;
        if (n.source === 'memory' && key === 'completed') n.manualCompletion = true;
        if (n.source === 'memory' && key === 'idealSource') n.manualIdeal = true;
        if (key==='revealed' && !n.revealed) n.ending2Clue=n.ending2Entry=n.ending4Prelude=false;
        if (n.source === 'memory' && key === 'revealed') n.manualType = true;
        if (key === 'revealed') { if (!n.revealed) n.unknownKind = n.unknownKind || null; }
        if (key === 'locked' && n.locked) n.confirmed = true;
        if (key === 'completed') n.completionStatus = n.completed ? 'completed' : 'not-started';
        touch(); renderAll(); saveMap(); schedulePlan();
      });
    });
    els.btnSetCurrent.addEventListener('click', () => {
      const n = currentSelNode();
      if (!n) return;
      state.map.current = n.id;
      state.map.currentConfirmed = false;
      touch(); renderAll(); saveMap(); schedulePlan();
    });
    els.btnDelNode.addEventListener('click', () => { const n = currentSelNode(); if (n) removeNode(n.id); });
    if (els.btnMarkDomain) els.btnMarkDomain.addEventListener('click', () => {
      const n = currentSelNode();
      if (!n) return;
      const others = state.map.nodes.filter((o) => o.id !== n.id);
      const nearest = state.map.nodes.map((a) => {
        let best = null;
        state.map.nodes.forEach((b) => {
          if (a.id === b.id) return;
          const d = Math.hypot(a.x - b.x, a.y - b.y);
          if (best == null || d < best) best = d;
        });
        return best;
      }).filter((d) => d != null).sort((a, b) => a - b);
      const step = nearest.length ? nearest[Math.floor(nearest.length / 2)] : 0.12;
      // 实托邦范围：普通 1 格，保密等级 12+ 为 3 格（wiki 口径）
      const rangeCells = Number(state.map.difficulty) >= 12 ? 3 : 1;
      const radius = Math.max(0.03, step * rangeCells);
      const affected = others
        .filter((o) => Math.hypot(o.x - n.x, o.y - n.y) <= radius * 1.05)
        .map((o) => o.id);
      const boundary = [];
      for (let i = 0; i < 32; i += 1) {
        const a = (Math.PI * 2 * i) / 32;
        boundary.push({ x: n.x + Math.cos(a) * radius * 1.15,
          y: n.y + Math.sin(a) * radius * 1.15 });
      }
      state.map.idealDomain = {
        present: true, source: { x: n.x, y: n.y }, rangeCells,
        affected, boundary, sourceNode: n.id, manual: true,
      };
      n.idealSource = true;
      touch(); saveMap(); renderAll(); schedulePlan();
      toast(`已标记实托邦范围：${affected.length} 个节点（半径 ${rangeCells} 格，人工）`);
    });

    // 通路面板
    els.edgeCells.addEventListener('change', () => {
      const edge = currentSelEdge();
      if (!edge) return;
      edge.cells = clamp(int(els.edgeCells.value, 1), 1, 9);
      edge.confirmationSource = 'user';
      touch(); renderAll(); saveMap(); schedulePlan();
    });
    els.btnConfirmEdge.addEventListener('click', () => {
      const sel = state.selected;
      if (!sel || sel.kind !== 'edge') return;
      const edge = state.map.edges.find((e) => e.from === sel.from && e.to === sel.to);
      if (!edge) return;
      edge.cellsKnown = true;
      edge.cellsStatus = 'confirmed';
      edge.structureStatus = 'confirmed';
      edge.observed = true;
      edge.confirmationSource = 'user';
      fillEdge(edge);
      touch();
      saveMap();
      schedulePlan();
      toast('已确认该通路的步数与结构；现在才参与正式推荐', false);
    });
    els.edgeObserved.addEventListener('change', () => {
      const edge = currentSelEdge();
      if (!edge) return;
      edge.observed = els.edgeObserved.checked;
      touch(); renderMap(); saveMap(); schedulePlan();
    });
    els.btnDelEdge.addEventListener('click', () => {
      const edge = currentSelEdge();
      if (!edge) return;
      state.map.edges = state.map.edges.filter((e) => !(e.from === edge.from && e.to === edge.to));
      state.selected = null;
      touch(); renderAll(); saveMap(); schedulePlan();
    });

    // 对局状态
    const bindNumber = (el, apply) => el.addEventListener('change', () => { apply(); touch(); saveMap(); schedulePlan(); });
    bindNumber(els.ap, () => { state.map.ap = clamp(int(els.ap.value, 0), 0, 30); });
    const setLanding = id => {
      state.map.endingLanding = eligibleLanding(nodeById(id)) ? id : null;
      touch(); saveMap(); renderReserveControls(); schedulePlan();
    };
    $('#combo-reserve').onchange = e => {
      state.map.comboReserve = e.target.checked;
      setLanding(null);
    };
    $('#ending-landing').onchange = e => setLanding(e.target.value);
    $('#pin-landing').onclick = () => setLanding(state.selected?.id);
    bindNumber(els.layer, () => {
      const layer = clamp(int(els.layer.value, 1), 1, 7);
      if (layer !== state.map.layer) {
        state.map.endingLanding = null;
        state.map.endingMarks = null;
        for (const n of state.map.nodes) n.ending2Entry=n.ending4Prelude=n.ending2Clue=false;
        state.map.manualStart = state.map.memoryStart = null;
        state.map.memoryNodeCount = null;
        for(const n of state.map.nodes) Object.assign(n,window.NodeMarkers.normalize({}));
        renderSelected();
        renderMap();
      }
      state.map.layer = layer;
      renderReserveControls();
    });
    const readBudget = el => {
      if (!Number.isFinite(el.valueAsNumber)) return null;
      const value = clamp(Math.trunc(el.valueAsNumber), 0, Number(el.max));
      el.value = String(value);
      return value;
    };
    bindNumber(els.rOriginium, () => {
      const value = readBudget(els.rOriginium);
      state.map.resource.originiumKnown = value !== null;
      state.map.resource.originium = value ?? 0;
      state.map.resource.originiumSource = value !== null ? 'manual' : null;
      renderOriginium();
    });
    bindNumber(els.rSaleValue, () => {
      state.map.resource.saleValue = els.rSaleValue.readOnly ? null : readBudget(els.rSaleValue);
    });
    bindNumber(els.rHope, () => { state.map.resource.hope = clamp(int(els.rHope.value, 0), 0, 999); });
    bindNumber(els.rLife, () => { state.map.resource.life = clamp(int(els.rLife.value, 0), 0, 99); });
    bindNumber(els.rHunt, () => { state.map.resource.huntCount = clamp(int(els.rHunt.value, 0), 0, 99); });
    els.rGoods.addEventListener('change', () => {
      state.map.resource.goods = els.rGoods.value.split(',').map((p) => p.trim()).filter(Boolean).map((p) => {
        const [name, uses] = p.split(':');
        return { name: (name || '').trim(), uses: clamp(int(uses, 1), 0, 99) };
      });
      touch(); saveMap(); schedulePlan();
    });
    const saveFlight = () => {
      state.map.flight = {
        name: String(els.flightName.value || '').trim().slice(0, 24) || '结构性原理',
        uses: clamp(int(els.flightUses.value, 0), 0, 9),
        apCost: clamp(int(els.flightAp.value, 1), 0, 5),
        reachKind: $('#flight-reach').value,
        targets: $('#flight-targets').value.split(/[,，\s]+/).filter(Boolean),
        hardReserve: clamp(int(els.flightReserve.value, 0), 0, 9),
        saveFlight: $('#flight-save').checked,
        keepCost: Number.isFinite(els.flightKeep.valueAsNumber)
          ? clamp(els.flightKeep.valueAsNumber, 0, 5) : undefined,
        highValueGain: state.map.flight?.highValueGain ?? 7,
        crossLayer: !!els.flightCross.checked,
        source: 'manual',
      };
      touch(); saveMap(); schedulePlan();
    };
    [$('#flight-reach'), $('#flight-targets'), $('#flight-save'), els.flightName, els.flightUses, els.flightAp, els.flightReserve, els.flightKeep, els.flightCross]
      .forEach((el) => { if (el) el.addEventListener('change', saveFlight); });
    $('#adjust-run').onclick = () => {
      const panel = $('#run-adjust');
      panel.hidden = !panel.hidden;
      $('#adjust-run').setAttribute('aria-expanded', String(!panel.hidden));
      $('#adjust-run').textContent = panel.hidden ? '校正' : '收起';
    };
    const updateRun = () => {
      touch(); syncForm(); renderMap(); saveMap(); schedulePlan();
    };
    $('#reset-run').onclick = () => { window.RunState.reset(state.map); updateRun(); };
    els.difficulty.addEventListener('change', () => {
      state.map.difficulty = Number(els.difficulty.value);
      state.map.profile.manualGrade = true;
      updateRun();
    });
    els.riskMode.addEventListener('change', () => { state.map.riskMode = els.riskMode.value; window.RunState.render(state.map); touch(); saveMap(); runPlan(); });
    els.huntMode.addEventListener('change', () => { state.map.huntPolicy.mode = els.huntMode.value; window.RunState.render(state.map); touch(); saveMap(); schedulePlan(); });
    els.civTier.addEventListener('change', () => {
      const level = els.civTier.value === 'unknown' ? 'unknown' : Number(els.civTier.value);
      state.map.civilization.tier = state.map.squadId === 'civilization' ? level : 'unknown';
      state.map.profile.manualLevel = level;
      state.map.profile.manualSquad = true;
      updateRun();
    });
    els.squad.addEventListener('change', () => {
      state.map.squadId = els.squad.value;
      state.map.civilization.tier = 'unknown';
      state.map.profile.manualLevel = 'unknown';
      state.map.profile.manualSquad = true;
      updateRun();
    });
    els.ending.addEventListener('change', () => { state.map.endingId = els.ending.value; touch(); saveMap(); schedulePlan(); });
    els.relicList.addEventListener('change', () => {
      state.map.relicIds = Array.from(els.relicList.querySelectorAll('input[type=checkbox]:checked')).map((cb) => cb.value);
      syncForm();
      touch(); saveMap(); schedulePlan();
    });
    els.current.addEventListener('change', () => {
      state.map.current = els.current.value || null;
      state.map.currentConfirmed = false;
      touch(); renderAll(); saveMap(); schedulePlan();
    });
    els.btnConfirmCurrent.addEventListener('click', () => {
      if (!state.map.current) { toast('先选择一个当前节点', true); return; }
      state.map.currentConfirmed = true;
      const cn = state.map.nodes.find((n) => n.id === state.map.current);
      if (cn) {
        cn.completed = true;
        cn.completionStatus = 'completed';
        cn.existsConfirmed = true;
        if (cn.typeStatus === 'confirmed') cn.knowledgeReason = 'confirmed';
      }
      touch(); renderAll(); saveMap(); runPlan();
    });

    els.btnPlan.addEventListener('click', () => runPlan());
    els.btnSample.addEventListener('click', () => {
      state.map = sampleMap(); state.result = null; state.selected = null;
      state.revision += 1; state.map.revision = state.revision; fogPanel?.invalidate();
      syncForm(); renderAll(); saveMap(); runPlan();
    });
    els.btnClear.addEventListener('click', () => {
      if (!confirm('清空当前地图？')) return;
      state.map = emptyMap(); state.result = null; state.selected = null;
      state.revision += 1; state.map.revision = state.revision; fogPanel?.invalidate();
      syncForm(); renderAll(); saveMap();
    });
    els.btnExport.addEventListener('click', () => {
      const snapshot = {...buildStatePayload(), memoryZoneId:state.map.memoryZoneId, memoryNodeCount:state.map.memoryNodeCount};
      const blob = new Blob([JSON.stringify(snapshot, null, 2)], { type: 'application/json' });
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = 'blackflow-map.json';
      a.click();
      URL.revokeObjectURL(a.href);
    });
    els.btnImport.addEventListener('click', () => els.fileInput.click());
  if (els.btnCapture) els.btnCapture.addEventListener('click', captureGame);
  els.btnCaptureBind.addEventListener('click', openCaptureWindows);
  els.captureBindCancel.addEventListener('click', () => { els.captureModal.hidden = true; });
  els.captureBindConfirm.addEventListener('click', bindCaptureWindow);
  els.btnHotkeySave.addEventListener('click', saveHotkey);
    els.fileInput.addEventListener('change', () => {
      const file = els.fileInput.files && els.fileInput.files[0];
      els.fileInput.value = '';
      if (!file) return;
      const reader = new FileReader();
      reader.onload = () => {
        try {
          const raw = JSON.parse(String(reader.result));
          state.map = normalizeMap(raw.state || raw.map || raw);
          state.map.currentConfirmed = !!state.map.currentConfirmed;
          state.revision += 1; state.map.revision = state.revision; fogPanel?.invalidate();
          state.result = null; state.selected = null;
          syncForm(); renderAll(); saveMap(); runPlan();
          toast('已导入 JSON（旧格式已迁移，请确认当前位置与难度）');
        } catch (err) { toast('JSON 解析失败：' + err.message, true); }
      };
      reader.readAsText(file, 'utf-8');
    });

    els.btnShot.addEventListener('click', () => els.shotInput.click());
    els.qwenInput.addEventListener('change', () => {
      const file = els.qwenInput.files && els.qwenInput.files[0];
      els.qwenInput.value = '';
      if (file) analyzeQwenFile(file);
    });
    els.qwenClose.addEventListener('click', closeQwen);
    els.qwenCancel.addEventListener('click', closeQwen);
    els.qwenApply.addEventListener('click', applyQwenCandidates);
    if (els.qwenTemplateMatch) els.qwenTemplateMatch.addEventListener('click', matchQwenTemplateManual);
    if (els.qwenTemplateClear) els.qwenTemplateClear.addEventListener('click', () => {
      resetQwenTemplateManual();
      toast('已清除手动模板预览；未改地图', false);
    });
    if (els.qwenTemplateNode) els.qwenTemplateNode.addEventListener('change', () => {
      const manual = state.qwenTemplateManual;
      if (!manual) return;
      manual.activeNodeId = els.qwenTemplateNode.value || null;
      manual.calibrationMode = false;
      renderQwenTemplateManual();
    });
    if (els.qwenAnchorList) els.qwenAnchorList.addEventListener('click', (evt) => {
      const btn = evt.target && evt.target.closest ? evt.target.closest('[data-anchor-del]') : null;
      if (!btn) return;
      const manual = state.qwenTemplateManual;
      if (!manual) return;
      const nodeId = btn.getAttribute('data-anchor-del');
      manual.pairs = (manual.pairs || []).filter((p) => p.templateId !== nodeId);
      manual.confirmed = false;
      manual.calibrated = qwenFitManualCalibration(manual);
      renderQwenTemplateManual();
      if (els.qwenTemplateHint) {
        els.qwenTemplateHint.textContent = `已删除锚点 ${nodeId}；请确认剩余锚点后重新点“确认使用此模板”。`;
      }
    });
    if (els.qwenTemplateSelect) els.qwenTemplateSelect.addEventListener('change', () => {
      const manual = state.qwenTemplateManual;
      if (!manual) return;
      const raw = els.qwenTemplateSelect.value;
      manual.pairs = [];
      manual.activeNodeId = null;
      manual.calibrationMode = false;
      manual.calibrated = null;
      manual.confirmed = false;
      manual.currentNodeId = null;
      if (raw === '') {
        manual.index = -1;
        manual.candidate = null;
        if (els.qwenTemplateNode) {
          els.qwenTemplateNode.innerHTML = '';
          els.qwenTemplateNode.hidden = true;
        }
        if (els.qwenTemplateCalibrate) els.qwenTemplateCalibrate.disabled = true;
        if (els.qwenTemplateConfirm) els.qwenTemplateConfirm.disabled = true;
        if (els.qwenTemplateCalibrateStatus) els.qwenTemplateCalibrateStatus.textContent = '';
        if (els.qwenTemplateOverlay) {
          els.qwenTemplateOverlay.innerHTML = '';
          els.qwenTemplateOverlay.hidden = true;
        }
        renderQwenAnchorList(manual);
        if (els.qwenTemplateHint) els.qwenTemplateHint.textContent = '请在下拉里明确选一个模板';
        return;
      }
      const idx = Number(raw);
      if (manual.list && manual.list[idx]) {
        manual.index = idx;
        manual.candidate = manual.list[idx];
        const seeded = seedAnchorsFromPairs(manual);
        renderQwenTemplateManual();
        if (els.qwenTemplateHint) {
          els.qwenTemplateHint.textContent = seeded >= 2
            ? `已选 ${manual.candidate.templateId}：按匹配结果预填 ${seeded} 个锚点（位置=识图坐标），`
              + '请预览核对；不对可删掉锚点后点“点原图中心标定”手工改。'
            : `已选 ${manual.candidate.templateId}：请逐个选择模板节点并点击原图真实中心（至少 2 个、且明显分开）。`;
        }
      }
    });
    if (els.qwenCurrentNode) els.qwenCurrentNode.addEventListener('change', () => {
      const manual = state.qwenTemplateManual;
      if (!manual) return;
      manual.currentNodeId = els.qwenCurrentNode.value || null;
    });
    if (els.qwenTemplateCalibrate) els.qwenTemplateCalibrate.addEventListener('click', () => {
      const manual = state.qwenTemplateManual;
      if (!manual || !manual.activeNodeId) return;
      manual.calibrationMode = true;
      if (els.qwenTemplateHint) {
        els.qwenTemplateHint.textContent = `请点击原图中 ${manual.activeNodeId} 的真实中心（只记录位置，不改地图）`;
      }
      qwenRefreshManualControls(manual);
    });
    if (els.qwenTemplateConfirm) els.qwenTemplateConfirm.addEventListener('click', () => {
      const manual = state.qwenTemplateManual;
      if (!manual || !manual.candidate) return;
      if (manual.pairs.length < 2) {
        if (els.qwenTemplateHint) els.qwenTemplateHint.textContent = '至少标定 2 个点后才能确认模板';
        return;
      }
      manual.calibrated = qwenFitManualCalibration(manual);
      const fit = manual.calibrated;
      if (!fit || !fit.ok) {
        if (els.qwenTemplateHint) {
          els.qwenTemplateHint.textContent = `无法确认：${(fit && fit.reason) || '锚点未完成'}`;
        }
        return;
      }
      manual.confirmed = true;
      if (els.qwenTemplateHint) {
        els.qwenTemplateHint.textContent = `已确认 ${manual.candidate.templateId} 的位置（类型/存在/完成态未确认）；应用时才写地图，可撤销。`;
      }
      renderQwenTemplateManual();
    });
    if (els.qwenPreview) els.qwenPreview.addEventListener('click', (evt) => {
      const manual = state.qwenTemplateManual;
      if (!manual || !manual.candidate || !manual.calibrationMode || !manual.activeNodeId) return;
      if (state.qwenSuppressClick) { state.qwenSuppressClick = false; return; }
      const hit = qwenClientToNatural(evt.clientX, evt.clientY);
      if (!hit) return;
      // 落在留白里的点击不算锚点
      if (!hit.inside) {
        if (els.qwenTemplateHint) {
          els.qwenTemplateHint.textContent = '点在图像之外的留白处，未记录；请点游戏画面里的节点中心。';
        }
        return;
      }
      const px = hit.px;
      const py = hit.py;
      manual.pairs = (manual.pairs || []).filter((p) => p.templateId !== manual.activeNodeId);
      manual.pairs.push({
        templateId: manual.activeNodeId,
        px: Math.round(px * 10) / 10,
        py: Math.round(py * 10) / 10,
      });
      manual.calibrationMode = false;
      manual.confirmed = false;
      manual.calibrated = qwenFitManualCalibration(manual);
      renderQwenTemplateManual();
    });
    if (els.qwenPreview) els.qwenPreview.addEventListener('load', () => {
      if (state.qwenTemplateManual) renderQwenTemplateManual();
    });

    // ---- 视图缩放 / 平移：只改显示，锚点仍是 natural 像素 ----
    if (els.qwenZoomIn) els.qwenZoomIn.addEventListener('click', () => qwenZoomAt(1.5));
    if (els.qwenZoomOut) els.qwenZoomOut.addEventListener('click', () => qwenZoomAt(1 / 1.5));
    if (els.qwenZoomReset) els.qwenZoomReset.addEventListener('click', () => qwenResetView());
    const qwenWrap = els.qwenPreview && els.qwenPreview.parentElement;
    if (qwenWrap) {
      qwenWrap.addEventListener('wheel', (evt) => {
        if (!state.qwenTemplateManual) return;
        evt.preventDefault();
        qwenZoomAt(evt.deltaY < 0 ? 1.2 : 1 / 1.2, evt.clientX, evt.clientY);
      }, { passive: false });
      // 拖动画面平移；不移动的点击仍然用于标定
      let pan = null;
      qwenWrap.addEventListener('pointerdown', (evt) => {
        if (evt.button !== 0) return;
        if (evt.target && evt.target.getAttribute && evt.target.getAttribute('data-anchor-drag')) return;
        if (!state.qwenTemplateManual) return;
        pan = { x: evt.clientX, y: evt.clientY, ox: qwenView().ox, oy: qwenView().oy, moved: false };
      });
      qwenWrap.addEventListener('pointermove', (evt) => {
        if (!pan) return;
        const dx = evt.clientX - pan.x;
        const dy = evt.clientY - pan.y;
        if (!pan.moved && Math.hypot(dx, dy) < 4) return;
        pan.moved = true;
        const v = qwenView();
        v.ox = pan.ox + dx;
        v.oy = pan.oy + dy;
        qwenApplyView();
      });
      const endPan = () => {
        if (pan && pan.moved) state.qwenSuppressClick = true;
        pan = null;
      };
      qwenWrap.addEventListener('pointerup', endPan);
      qwenWrap.addEventListener('pointercancel', endPan);
      qwenWrap.addEventListener('pointerleave', endPan);
    }

    // ---- 拖动锚点微调：改 natural 像素，并取消“已确认使用模板” ----
    // 边界：只能在原图内拖动，越界不写（保留最后一次合法位置，不存负坐标/超 W·H）。
    // 生命周期：pointerup / pointercancel / 关闭 / 重置都走同一个 cleanup，
    // 回调校验 manual 身份 + 模板序列 + pointerId + 帧，旧拖动不会改到重开后的同 ID 锚点。
    if (els.qwenTemplateOverlay) {
      let drag = null;
      const endDrag = (kind) => {
        if (!drag) return;
        const current = drag;
        drag = null;
        window.removeEventListener('pointermove', current.move);
        window.removeEventListener('pointerup', current.end);
        window.removeEventListener('pointercancel', current.cancelEnd);
        window.removeEventListener('blur', current.end);
        // 只有“正常拖动结束”才吞掉紧随其后的 click；取消/重置要清掉，否则会吃掉下一次标定点击
        if (kind !== 'up') state.qwenSuppressClick = false;
        if (current.moved && current.manual === state.qwenTemplateManual && els.qwenTemplateHint) {
          els.qwenTemplateHint.textContent = kind === 'cancel'
            ? `已取消拖动锚点 ${current.id}：位置保持最后一次合法值（${current.manual.pairs.find((p) => p.templateId === current.id)?.px}, ${current.manual.pairs.find((p) => p.templateId === current.id)?.py}）。`
            : `已拖动锚点 ${current.id}：位置按原图像素记录，模板确认已取消；请核对后重新点“确认使用此模板”。`;
        }
      };
      state.qwenDragCleanup = () => endDrag('reset');
      els.qwenTemplateOverlay.addEventListener('pointerdown', (evt) => {
        const id = evt.target && evt.target.getAttribute && evt.target.getAttribute('data-anchor-drag');
        if (!id) return;
        const manual = state.qwenTemplateManual;
        if (!manual || !manual.candidate) return;
        if (drag) endDrag('reset');
        evt.stopPropagation();
        evt.preventDefault();
        const frame = state.qwen && state.qwen.frame ? state.qwen.frame : null;
        const identity = {
          manual,
          seq: state.qwenTemplateManualSeq,
          templateId: manual.candidate.templateId,
          pointerId: evt.pointerId,
          frameKey: frame ? `${frame.W}x${frame.H}` : '',
          id,
          moved: false,
        };
        state.qwenSuppressClick = true;
        identity.move = (e2) => {
          if (!drag || drag !== identity) return;
          if (e2.pointerId != null && identity.pointerId != null && e2.pointerId !== identity.pointerId) return;
          // 身份过期（关闭/重置/换模板）：立刻结束，不再写任何状态
          if (state.qwenTemplateManual !== identity.manual
            || state.qwenTemplateManualSeq !== identity.seq) {
            endDrag('reset');
            return;
          }
          const hit = qwenClientToNatural(e2.clientX, e2.clientY);
          if (!hit) return;
          if (!hit.inside) return; // 越界不更新
          const g2 = qwenGeometry();
          const maxX = g2 ? g2.W : null;
          const maxY = g2 ? g2.H : null;
          const pair = (identity.manual.pairs || []).find((p) => p.templateId === identity.id);
          if (!pair) { endDrag('reset'); return; }
          // 贴边时 inside 允许 ±0.001，这里再夹一次，保证绝不写入负坐标或超过 W/H
          const nextPx = maxX == null ? hit.px : clamp(hit.px, 0, maxX);
          const nextPy = maxY == null ? hit.py : clamp(hit.py, 0, maxY);
          if (!identity.moved && Math.hypot(nextPx - pair.px, nextPy - pair.py) < 1) return;
          identity.moved = true;
          pair.px = Math.round(nextPx * 10) / 10;
          pair.py = Math.round(nextPy * 10) / 10;
          identity.manual.confirmed = false;
          identity.manual.calibrated = qwenFitManualCalibration(identity.manual);
          renderQwenTemplateManual();
        };
        identity.end = () => endDrag('up');
        identity.cancelEnd = () => endDrag('cancel');
        drag = identity;
        window.addEventListener('pointermove', identity.move);
        window.addEventListener('pointerup', identity.end);
        window.addEventListener('pointercancel', identity.cancelEnd);
        window.addEventListener('blur', identity.end);
      });
    }
    window.addEventListener('resize', scheduleQwenOverlayRefresh);
    // 侧栏/弹窗自身尺寸变化（不只是窗口 resize）也要重画；不支持 ResizeObserver 时退化为 resize 监听
    if (typeof ResizeObserver === 'function') {
      const wrap = els.qwenPreview && els.qwenPreview.parentElement;
      if (wrap) {
        try {
          new ResizeObserver(() => scheduleQwenOverlayRefresh()).observe(wrap);
        } catch (err) { /* 观察失败不影响主流程 */ }
      }
    }
    if (els.qwenList) els.qwenList.addEventListener('change', (evt) => {
      if (evt.target && evt.target.classList.contains('qwen-pick') && state.qwenTemplateManual) {
        resetQwenTemplateManual();
        toast('候选已变化，请重新匹配/预览模板', false);
      }
    });
    if (els.qwenMerge) {
      els.qwenMerge.addEventListener('click', () => {
        state.qwenImportAction = 'merge';
        applyQwenCandidates();
      });
    }
    if (els.qwenNewMap) {
      els.qwenNewMap.addEventListener('click', () => {
        // 不再用 window.confirm 拦一次；导入后可用“撤销上次导入”恢复
        state.qwenImportAction = 'new';
        applyQwenCandidates();
      });
    }
    els.qwenModal.addEventListener('click', (evt) => { if (evt.target === els.qwenModal) closeQwen(); });
    els.shotInput.addEventListener('change', () => {
      const file = els.shotInput.files && els.shotInput.files[0];
      els.shotInput.value = '';
      if (file) analyzeQwenFile(file);
    });
    els.shotClose.addEventListener('click', closeCandidates);
    els.candCancel.addEventListener('click', closeCandidates);
    els.candApply.addEventListener('click', applyCandidates);
    els.btnTemplate.addEventListener('click', openTemplateAssist);
    els.templateConfirm.addEventListener('click', confirmTemplate);
    els.templateNext.addEventListener('click', nextTemplate);
    els.templateCancel.addEventListener('click', closeTemplateAssist);
    els.templateClose.addEventListener('click', closeTemplateAssist);
  els.templateMore.addEventListener('click', () => openTemplateAssist(true, 20));
  [els.templateLayer, els.templateSection].forEach((el) => {
    if (el) el.addEventListener('change', () => openTemplateAssist(true));
  });
    els.shotModal.addEventListener('click', (evt) => { if (evt.target === els.shotModal) closeCandidates(); });
    els.btnUndoImport.addEventListener('click', undoImport);
    if (els.btnAutoEdges) els.btnAutoEdges.addEventListener('click', autoConnectCurrentMap);

    // Only the explicit online upload target accepts images. The map never uploads a drop.
    els.btnShot.addEventListener('dragover', e => {
      e.preventDefault();
      if (!els.btnShot.disabled) els.btnShot.classList.add('dropping');
    });
    els.btnShot.addEventListener('dragleave', () => els.btnShot.classList.remove('dropping'));
    els.btnShot.addEventListener('drop', e => {
      e.preventDefault();
      els.btnShot.classList.remove('dropping');
      analyzeQwenFile(e.dataTransfer?.files?.[0]);
    });
    window.addEventListener('dragover', (e) => e.preventDefault());
    window.addEventListener('drop', (e) => e.preventDefault());

    document.addEventListener('keydown', (e) => {
      const typing = ['INPUT', 'SELECT', 'TEXTAREA'].includes(document.activeElement && document.activeElement.tagName);
      if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') { e.preventDefault(); runPlan(); return; }
      if (typing) return;
      if (e.key === 'Escape') {
        if (!els.shotModal.hidden) { closeCandidates(); return; }
        state.linkFrom = null; select(null);
      } else if ((e.key === 'Delete' || e.key === 'Backspace') && state.selected && state.selected.kind === 'node') {
        removeNode(state.selected.id);
      }
    });
  }

  function currentSelNode() {
    return state.selected && state.selected.kind === 'node' ? nodeById(state.selected.id) : null;
  }
  function currentSelEdge() {
    if (!state.selected || state.selected.kind !== 'edge') return null;
    return state.map.edges.find((e) => e.from === state.selected.from && e.to === state.selected.to) || null;
  }

  // ------------------------------------------------------------------
  // 启动
  // ------------------------------------------------------------------
  // -- P2 一键捕获 -------------------------------------------------------
  const captureState = {
    busy: false, lastPendingId: null, selectedHwnd: null, status: null,
  };

  function captureErrorText(err) {
    const code = (err && err.code) || '';
    if (code === 'recognition-failed') {
      const d = (err && err.detail) || {};
      return `识别失败：只找到 ${d.nodes || 0} 节点/${d.edges || 0} 通路，请确认地图完整/缩放`;
    }
    const map = {
      'no-binding': '尚未绑定游戏窗口，请先点「选择窗口」',
      'window-not-found': '绑定的游戏窗口已关闭，请重新选择',
      'window-changed': '窗口句柄已变化，请重新绑定',
      'window-minimized': '游戏窗口已最小化，请恢复后重试',
      'occluded': '游戏不在前台；请切到游戏后按热键，或把游戏切到前台再点按钮',
      'foreground-failed': '无法自动把游戏切到前台（可能以管理员运行）；请在游戏内按热键',
      'black-frame': '捕获到黑屏（独占全屏/受保护内容），请用窗口化或无边框再试',
      'screen-not-map': '未识别到地图（可能不在路线图界面），请切到路线图后重试',
      'recognition-failed': '识别失败：只找到少量节点/通路，请确认地图完整/缩放',
      'uncertain': '无法确定画面是否为路线图，请重截或人工核对',
      'capture-busy': '正在捕获，请稍候',
      'capture-failed': '捕获失败',
      'analyze-failed': '捕获成功但识别失败',
      'hotkey-conflict': '热键已被其他程序占用，请换一个组合',
      'hotkey-invalid': '热键格式不支持（示例：Ctrl+Shift+F8）',
    };
    return map[code] || (err && err.message) || '捕获失败';
  }

  function renderCaptureStatus() {
    const st = captureState.status;
    if (!st) { els.captureStatus.textContent = '捕获：未连接'; return; }
    const bind = st.binding;
    const hk = st.hotkey || {};
    const parts = [];
    parts.push(bind ? `已绑定 ${bind.process || ''} ${bind.title || ''}`.trim() : '未绑定游戏窗口');
    parts.push(`热键 ${hk.combo || '—'}${hk.active ? '' : '（未生效）'}`);
    if (hk.error) parts.push(hk.error.message || hk.error.code);
    els.captureStatus.textContent = parts.join(' · ');
    els.captureStatus.classList.toggle('bad', !!(hk.error || !bind));
    if (document.activeElement !== els.hotkeyInput) els.hotkeyInput.value = hk.combo || 'Ctrl+Shift+F8';
  }

  async function refreshCaptureStatus() {
    try {
      const res = await fetch('/api/capture/status', { cache: 'no-store' });
      captureState.status = await res.json();
      renderCaptureStatus();
    } catch (err) {
      els.captureStatus.textContent = '捕获：服务不可用';
    }
  }

  async function captureGame() {
    if (captureState.busy) return;
    captureState.busy = true;
    els.btnCapture.disabled = true;
    const revision = state.revision;
    try {
      const res = await fetch('/api/capture', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ revision }),
      });
      const json = await res.json();
      if (json.revision !== undefined && json.revision !== revision) {
        setStatus('捕获结果已过期（地图在捕获期间被修改），已丢弃');
        return;
      }
      if (!json.ok) {
        const msg = captureErrorText(json.error);
        const shown = msg.startsWith('识别失败') ? msg : '捕获失败：' + msg;
        setStatus(shown);
        toast(shown, true);
        return;
      }
      const cap = json.capture || {};
      setStatus(`已捕获 ${cap.width}×${cap.height}（${json.source === 'hotkey' ? '热键' : '按钮'}，${cap.method}）`);
      openCandidates(json);
      refreshCaptureStatus();
    } catch (err) {
      toast('捕获请求失败：' + err.message, true);
    } finally {
      captureState.busy = false;
      els.btnCapture.disabled = false;
    }
  }

  async function pollCapturePending() {
    if (document.hidden || captureState.busy) return;
    try {
      const res = await fetch('/api/capture/pending', { cache: 'no-store' });
      const data = await res.json();
      const pending = data.pending;
      if (!pending || !pending.captureId || pending.captureId === captureState.lastPendingId) return;
      captureState.lastPendingId = pending.captureId;
      if (pending.timestamp && (Date.now() / 1000 - pending.timestamp) > 120) return;
      if (!pending.ok) {
        const msg = captureErrorText(pending.error);
        const shown = msg.startsWith('识别失败') ? msg : '热键捕获失败：' + msg;
        setStatus(shown);
        toast(shown, true);
        return;
      }
      const cap = pending.capture || {};
      setStatus(`热键已捕获 ${cap.width}×${cap.height}（${cap.method}）`);
      openCandidates(pending);
    } catch (err) { /* 轮询失败静默，不重复截图 */ }
  }

  async function openCaptureWindows() {
    captureState.selectedHwnd = null;
    els.captureWindowList.innerHTML = '<p class="hint">正在查找窗口…</p>';
    els.captureModalMsg.textContent = '';
    els.captureModal.hidden = false;
    try {
      const res = await fetch('/api/capture/windows', { cache: 'no-store' });
      const data = await res.json();
      const list = data.candidates || [];
      if (!list.length) {
        els.captureWindowList.innerHTML = '<p class="hint">未发现明日方舟官方客户端窗口。请先启动游戏，或检查进程名是否被自定义。</p>';
        return;
      }
      els.captureWindowList.innerHTML = list.map((w) => `
        <label class="cand-row">
          <input type="radio" name="capture-window" value="${w.hwnd}">
          <span class="mono">${esc(w.process || '')}</span>
          <span class="cand-type">${esc(w.title || '')}</span>
          <span class="cand-conf">${w.clientWidth}×${w.clientHeight}${w.minimized ? ' · 最小化' : ''}</span>
        </label>`).join('');
      els.captureWindowList.querySelectorAll('input[name=capture-window]').forEach((radio) => {
        radio.addEventListener('change', () => { captureState.selectedHwnd = Number(radio.value); });
      });
      const first = els.captureWindowList.querySelector('input[name=capture-window]');
      if (first) { first.checked = true; captureState.selectedHwnd = Number(first.value); }
    } catch (err) {
      els.captureWindowList.innerHTML = '<p class="hint">读取窗口列表失败。</p>';
    }
  }

  async function bindCaptureWindow() {
    if (!captureState.selectedHwnd) { els.captureModalMsg.textContent = '先选择一个窗口'; return; }
    try {
      const res = await fetch('/api/capture/bind', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ hwnd: captureState.selectedHwnd }),
      });
      const json = await res.json();
      if (!res.ok || json.error) {
        els.captureModalMsg.textContent = captureErrorText(json.error || {});
        return;
      }
      captureState.status = json;
      renderCaptureStatus();
      els.captureModal.hidden = true;
      toast('已绑定游戏窗口');
    } catch (err) {
      els.captureModalMsg.textContent = '绑定失败：' + err.message;
    }
  }

  async function saveHotkey() {
    const combo = els.hotkeyInput.value.trim();
    try {
      const res = await fetch('/api/capture/hotkey', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ combo }),
      });
      const json = await res.json();
      if (!res.ok || json.ok === false) {
        const err = json.error || {};
        setStatus('热键设置失败：' + captureErrorText(err));
        toast('热键设置失败：' + captureErrorText(err), true);
        return;
      }
      captureState.status = json.status;
      renderCaptureStatus();
      toast('热键已更新：' + (json.status.hotkey.combo || combo));
    } catch (err) {
      toast('热键设置失败：' + err.message, true);
    }
  }

  async function boot() {
    els.advanced.addEventListener('toggle', () => {
      if (!els.advanced.open) return;
      refreshCaptureStatus();
      refreshVisionStatus();
    });
    // Local capture hotkeys still work with the settings collapsed.
    setInterval(pollCapturePending, 2000);
    setStatus('加载配置…');
    try {
      const resp = await fetch('/api/data');
      DATA = await resp.json();
    } catch (err) {
      setStatus('配置加载失败');
      toast('无法读取 /api/data：' + err.message, true);
      return;
    }
    const brand = $('#brand-ver');
    if (brand?.dataset.service && brand.dataset.service !== DATA.serviceVersion) {
      brand.textContent = '服务版本不一致，请重启规划器';
      brand.style.color = '#ffd077';
      brand.title = '本机服务仍在使用其他版本，请重启后再查看路线收益与移动代价。';
    }
    (DATA.nodes.types || []).forEach((t) => TYPES.set(t.id, t));
    await window.ItemBook.load();
    buildForms();
    state.dataReady = true;
    state.map = loadMap() || sampleMap();
    state.revision = state.map.revision || 0;
    nextStep = window.bindNextStep({state, renderMap, setRoutePreview, nodeById, typeName, toast});
    journal = window.bindHistory(buildStatePayload,()=>state.result,()=>state.map.memoryRelics||[],()=>{touch();schedulePlan()},esc);
    fogPanel = window.bindFogPanel(state, typeName, select, saveMap);
    window.MapAtlas.bind(state, fogPanel, typeName, typeEntry, removeNode, () => {
      // Invalidate pending imports, but keep the fog hypotheses and open card.
      state.map.revision = ++state.revision;
      saveMap();
      renderMap();
      renderSelected();
      schedulePlan();
    });
    fogPanel.invalidate();
    syncForm();
    renderAll();
    bindEvents();
    if (window.bindRunPreview) {
      $('#mem-undo').onclick = undoImport;
      window.bindRunPreview(state, next => {
        const imported = normalizeMap(next);
        state.undoSnapshot = JSON.parse(JSON.stringify(state.map));
        state.map = imported;
        state.selected = null; state.linkFrom = null;
        els.btnUndoImport.hidden = false;
        $('#mem-undo').hidden = false;
        touch(); syncForm(); renderAll(); saveMap(); schedulePlan();
      }, (reviewTypes) => {
        state.map.currentConfirmed = true;
        if (reviewTypes) {
          for (const n of state.map.nodes) {
            if (n.source !== 'memory' || n.locked || n.manualType || n.confirmed || !n.revealed ||
                n.type.startsWith('unknown') || n.knowledgeReason === 'game-fog') continue;
            Object.assign(n, {confirmed:true, memoryReviewed:true, inferred:false,
              knowledgeReason:'confirmed', typeStatus:'confirmed'});
          }
        }
        for (const e of state.map.edges) {
          if (!e.unitCandidate || e.source !== 'memory' || e.observed || e.cells !== 1) continue;
          Object.assign(e, {cells:1, cellsKnown:true, cellsStatus:'confirmed', structureStatus:'confirmed',
            observed:true, confirmationSource:'user'});
        }
        touch(); syncForm(); renderAll(); saveMap(); schedulePlan();
      }, typeName, () => {
        const sample=sampleMap();
        return ['nodes','edges'].every(key=>JSON.stringify(state.map[key])===JSON.stringify(sample[key]));
      });
    }
    els.hint.textContent = DATA.meta && DATA.meta.disclaimer ? DATA.meta.disclaimer : els.hint.textContent;
    setStatus('就绪');
    runPlan({ silent: true });
  }

  boot();
})();
