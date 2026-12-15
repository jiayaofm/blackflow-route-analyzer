/* 候选导入的纯合并逻辑（无 DOM）。
 * 关键点：先生成唯一的最终节点 ID，再重建 edges / current，避免 preserve 旧 id 时冲突。
 * 浏览器挂在 window.BlackflowMerge；Node 通过 module.exports 供回归测试使用。
 */
(function (root, factory) {
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  root.BlackflowMerge = api;
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  'use strict';

  function uniqueId(base, used) {
    let n = 2;
    let id = base + '_' + n;
    while (used.has(id)) { n += 1; id = base + '_' + n; }
    return id;
  }

  function liteNode(raw) {
    return {
      id: String(raw.id),
      ...(raw.manualMarkers ? {manualMarkers:{...raw.manualMarkers}} : {}),
      x: Number(raw.x),
      y: Number(raw.y),
      type: String(raw.type || 'unknown'),
      revealed: raw.revealed !== false,
      unknownKind: raw.unknownKind === 'combat' || raw.unknownKind === 'event' ? raw.unknownKind : null,
      completed: !!raw.completed,
      repeatable: !!raw.repeatable,
      idealSource: !!raw.idealSource,
      confirmed: raw.confirmed === true || !!raw.locked
        || (raw.confirmed == null && raw.source === 'manual'),
      locked: !!raw.locked,
      reviewed: !!raw.reviewed,
      source: raw.source || 'manual',
      similarity: raw.similarity == null ? 1 : Number(raw.similarity),
      inferred: !!raw.inferred,
      smallCircleGrid: !!raw.smallCircleGrid,
      status: raw.status || 'auto',
      knowledgeReason: raw.knowledgeReason || null,
      existsConfirmed: raw.existsConfirmed == null ? null : !!raw.existsConfirmed,
      typeStatus: raw.typeStatus || (String(raw.type || 'unknown') === 'unknown' ? 'unknown'
        : (raw.confirmed === true || !!raw.locked ? 'confirmed' : (raw.reviewed ? 'reviewed' : 'unknown'))),
      completionStatus: raw.completionStatus || null,
      observedId: raw.observedId || null,
      templateId: raw.templateId || null,
      pendingResolution: !!raw.pendingResolution,
      qwenLabel: raw.qwenLabel || null,
      qwenModelType: raw.qwenModelType || null,
      qwenCanonicalType: raw.qwenCanonicalType || null,
      qwenFrameId: raw.qwenFrameId || null,
      fogCandidate: !!raw.fogCandidate,
    };
  }


  function reconcileTemplate(candidate, res, frameId, currentScreenshotId) {
    const obsNodes = res.nodes || [];
    const pairs = candidate.pairs || [];
    const pairByTpl = new Map(pairs.map((p) => [p.template, p]));
    const pairByObs = new Map(pairs.map((p) => [p.obs, p]));
    const obsToTpl = new Map();
    const nodes = [];
    (candidate.nodes || []).forEach((tn, ti) => {
      const pair = pairByTpl.get(ti);
      const on = pair ? obsNodes[pair.obs] : null;
      if (on) {
        nodes.push({
          ...on, id: tn.id, x: on.x, y: on.y,
          source: on.source || 'screenshot', confirmed: false,
          inferred: !!on.inferred, smallCircleGrid: !!on.smallCircleGrid,
          status: on.status || 'auto', observedId: on.id,
          templateId: candidate.templateId,
        });
        obsToTpl.set(on.id, tn.id);
      } else {
        nodes.push({
          id: tn.id, x: tn.x, y: tn.y, type: 'unknown', revealed: false,
          confirmed: false, source: 'template', inferred: true,
          status: 'template-inferred', knowledgeReason: 'template-inferred',
          existsConfirmed: false, typeStatus: 'unknown', completionStatus: 'unknown',
          templateId: candidate.templateId,
        });
      }
    });
    const pendingNodes = [];
    obsNodes.forEach((on, oi) => {
      if (pairByObs.has(oi)) return;
      pendingNodes.push({ ...on, id: on.id, pendingResolution: true });
    });
    const edges = (candidate.edges || []).map(([a, b]) => ({
      from: a, to: b, cells: 1, observed: false, source: 'template',
      structureStatus: 'needs-review', cellsStatus: 'inferred',
      frameId, templateId: candidate.templateId, templateVersion: candidate.section || null,
      confirmationSource: null,
    }));
    return {
      nodes, edges, pendingNodes, pendingEdges: [], pairs,
      obsToTpl,
      currentId: currentScreenshotId ? (obsToTpl.get(currentScreenshotId) || null) : null,
      frameId,
    };
  }

  function matchNodes(oldNodes, newNodes, tol) {
    const limit = tol == null ? 0.02 : tol;
    const pairs = [];
    const used = new Set();
    let maxDist = 0;
    newNodes.forEach((n, ni) => {
      let best = -1;
      let bestDist = limit;
      oldNodes.forEach((o, oi) => {
        if (used.has(oi)) return;
        const d = Math.hypot(o.x - n.x, o.y - n.y);
        if (d <= bestDist) { best = oi; bestDist = d; }
      });
      if (best >= 0) {
        pairs.push({ newIndex: ni, oldIndex: best, dist: bestDist });
        used.add(best);
        maxDist = Math.max(maxDist, bestDist);
      }
    });
    const reliable = oldNodes.length > 0 && pairs.length === newNodes.length
      && pairs.length === oldNodes.length && maxDist <= limit;
    return { pairs, reliable, maxDist, unmatchedOld: oldNodes.map((_, i) => i).filter((i) => !used.has(i)) };
  }

  function isManual(oldNode) {
    return !!oldNode && (!!oldNode.locked
      || (!!oldNode.confirmed && (oldNode.source || 'manual') === 'manual'));
  }

  /**
   * @returns {{nodes:Array, edges:Array, current:?string, idMap:Map, oldToFinal:Map,
   *            renamed:Array, match:Object, duplicateRawIds:Array}}
   */
  function mergeCandidates(opts) {
    const oldNodes = (opts.oldNodes || []).map(liteNode);
    const oldEdges = (opts.oldEdges || []).map((e) => {
      const observed = e.observed !== false;
      return {
        from: String(e.from), to: String(e.to),
        cells: Math.max(1, Math.min(9, Number(e.cells) || 1)),
        observed,
        source: e.source || (observed ? 'manual' : 'screenshot'),
        structureStatus: e.structureStatus || (observed ? 'confirmed' : 'needs-review'),
        cellsStatus: e.cellsStatus || (observed ? 'confirmed' : 'needs-review'),
        frameId: e.frameId || null,
        templateId: e.templateId || null,
        templateVersion: e.templateVersion || null,
        confirmationSource: e.confirmationSource || null,
      };
    });
    const rawNodes = (opts.rawNodes || []).map(liteNode);
    const rawEdges = opts.rawEdges || [];
    const preserve = !!opts.preserve;
    const keepUnmatchedOld = !!opts.keepUnmatchedOld;
    const match = opts.match || matchNodes(oldNodes, rawNodes, opts.tol);

    const duplicateRawIds = [];
    const seenRaw = new Set();
    rawNodes.forEach((n) => {
      if (seenRaw.has(n.id)) duplicateRawIds.push(n.id);
      seenRaw.add(n.id);
    });

    // 第一遍：人工保留旧 id（旧 id 在旧图内唯一）
    const finalIds = new Array(rawNodes.length).fill(null);
    const manualOld = new Map(); // raw index -> old node
    const used = new Set();
    const pairByNew = new Map(match.pairs.map((p) => [p.newIndex, p]));
    rawNodes.forEach((n, idx) => {
      const pair = pairByNew.get(idx);
      const oldNode = pair ? oldNodes[pair.oldIndex] : null;
      if (preserve && isManual(oldNode)) {
        manualOld.set(idx, oldNode);
        let id = String(oldNode.id);
        if (used.has(id)) id = uniqueId(id, used);
        finalIds[idx] = id;
        used.add(id);
      }
    });

    // 第二遍：其余节点分配唯一 id（原始 id 冲突则加后缀）
    rawNodes.forEach((n, idx) => {
      if (finalIds[idx]) return;
      let id = n.id;
      if (used.has(id)) id = uniqueId(id, used);
      finalIds[idx] = id;
      used.add(id);
    });

    const idMap = new Map(); // 原始识别 id -> 最终 id
    rawNodes.forEach((n, idx) => {
      if (!idMap.has(n.id)) idMap.set(n.id, finalIds[idx]);
    });
    const oldToFinal = new Map(); // 旧 id -> 最终 id
    match.pairs.forEach((p) => {
      oldToFinal.set(String(oldNodes[p.oldIndex].id), finalIds[p.newIndex]);
    });
    const finalToOld = new Map();
    oldToFinal.forEach((finalId, oldId) => finalToOld.set(finalId, oldId));

    const nodes = rawNodes.map((n, idx) => {
      const oldNode = manualOld.get(idx);
      if (oldNode) {
        const merged = liteNode({
          ...n, ...oldNode,
          id: finalIds[idx],
          x: n.x, y: n.y,
          source: oldNode.source || 'manual',
          confirmed: true,
          locked: !!oldNode.locked,
        });
        return merged;
      }
      const matched=pairByNew.get(idx);
      const manualMarkers=preserve && matched ? oldNodes[matched.oldIndex]?.manualMarkers : null;
      return liteNode({ ...n, id: finalIds[idx], manualMarkers });
    });

    const edgeKey = (a, b) => (a < b ? a + '|' + b : b + '|' + a);
    const unmatchedOldToFinal = new Map();
    if (keepUnmatchedOld) {
      oldNodes.forEach((old) => {
        const oldId = String(old.id);
        if (oldToFinal.has(oldId)) return;
        let id = oldId;
        if (used.has(id)) id = uniqueId(id, used);
        used.add(id);
        unmatchedOldToFinal.set(oldId, id);
        nodes.push(liteNode({ ...old, id }));
      });
    }
    const oldEdgeByOld = new Map(oldEdges.map((e) => [edgeKey(e.from, e.to), e]));
    const edges = [];
    const seenEdge = new Set();
    const pushEdge = (from, to, meta) => {
      if (!from || !to || from === to) return;
      const key = from < to ? from + '|' + to : to + '|' + from;
      if (seenEdge.has(key)) return;
      seenEdge.add(key);
      const src = meta || {};
      const observed = src.observed !== false;
      edges.push({
        from, to,
        cells: Math.max(1, Math.min(9, Number(src.cells) || 1)),
        observed,
        source: src.source || (observed ? 'manual' : 'screenshot'),
        structureStatus: src.structureStatus || (observed ? 'confirmed' : 'needs-review'),
        cellsStatus: src.cellsStatus || (observed ? 'confirmed' : 'needs-review'),
        frameId: src.frameId || null,
        templateId: src.templateId || null,
        templateVersion: src.templateVersion || null,
        confirmationSource: src.confirmationSource || null,
      });
    };

    // 新识别的边：端点换最终 id；能对上旧边时保留完整元数据
    rawEdges.forEach((pair) => {
      let raw;
      if (Array.isArray(pair)) {
        if (pair.length < 2) return;
        raw = { from: pair[0], to: pair[1], cells: pair[2], observed: pair[3] !== false };
      } else if (pair && typeof pair === 'object') {
        raw = pair;
      } else {
        return;
      }
      const from = idMap.get(String(raw.from));
      const to = idMap.get(String(raw.to));
      if (!from || !to) return;
      let meta = { ...raw };
      const oldFrom = finalToOld.get(from);
      const oldTo = finalToOld.get(to);
      if (preserve && oldFrom && oldTo) {
        const oldEdge = oldEdgeByOld.get(edgeKey(oldFrom, oldTo));
        if (oldEdge) meta = { ...meta, ...oldEdge, from, to };
      }
      pushEdge(from, to, meta);
    });

    // 识别漏掉、但两端都能映射的旧边必须保留
    if (preserve) {
      oldEdges.forEach((edge) => {
        const from = oldToFinal.get(edge.from);
        const to = oldToFinal.get(edge.to);
        if (!from || !to) return;
        pushEdge(from, to, edge);
      });
    }
    if (keepUnmatchedOld) {
      const finalIds = new Set(nodes.map((n) => String(n.id)));
      oldEdges.forEach((edge) => {
        const from = oldToFinal.get(edge.from) || unmatchedOldToFinal.get(edge.from);
        const to = oldToFinal.get(edge.to) || unmatchedOldToFinal.get(edge.to);
        if (!from || !to || !finalIds.has(String(from)) || !finalIds.has(String(to))) return;
        pushEdge(from, to, edge);
      });
      unmatchedOldToFinal.forEach((finalId, oldId) => {
        oldToFinal.set(oldId, finalId);
        finalToOld.set(finalId, oldId);
      });
    }

    let current = null;
    if (opts.currentOldId != null && oldToFinal.has(String(opts.currentOldId))) {
      current = oldToFinal.get(String(opts.currentOldId));
    } else if (opts.currentNewId && idMap.has(String(opts.currentNewId))) {
      current = idMap.get(String(opts.currentNewId));
    }

    const renamed = nodes.slice(0, rawNodes.length)
      .map((n, idx) => (rawNodes[idx] && String(n.id) !== String(rawNodes[idx].id)
        ? n.id : null))
      .filter(Boolean);

    return { nodes, edges, current, idMap, oldToFinal, renamed, match, duplicateRawIds };
  }

  function qwenStillValid(pending, currentToken, revision) {
    if (!pending) return false;
    return Number(pending.token) === Number(currentToken)
      && Number(pending.openedRevision) === Number(revision);
  }

  function unresolvedPending(rec, dispositions) {
    const pending = (rec && rec.pendingNodes) || [];
    return pending.filter((n) => !(dispositions && dispositions[n.id] === 'false-positive'));
  }

  return { matchNodes, mergeCandidates, reconcileTemplate, uniqueId, isManual,
    unresolvedPending, qwenStillValid };
});
