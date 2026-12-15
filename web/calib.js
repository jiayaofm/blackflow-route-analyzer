/**
 * 人工锚点 → 模板 grid 的统一缩放 + 平移拟合（无旋转、无各向异性）。
 * 纯函数，便于 node 直接单测；不依赖 DOM。
 *
 * 契约：
 *   px = gridX * scale + tx
 *   py = gridY * scale + ty
 * 单位：scale = px/grid；tx/ty = natural 像素。
 *
 * 锚点必须来自用户在原图上的点击（templateNodeId → px,py），不得从 Qwen 坐标复制。
 */
(function (global) {
  'use strict';

  const MIN_ANCHORS = 2;
  // 原图锚点最小间距：max(24px, 2% 最短边)，避免小图/大图都硬套 40px
  const MIN_SPREAD_RATIO = 0.02;
  const MIN_SPREAD_FLOOR = 24;
  // 一致性：任一锚点重投影误差超过 0.35 个格距，视为明显不一致
  const INCONSISTENT_RATIO = 0.35;

  function minSpreadFor(width, height) {
    const shortEdge = Math.min(width || 0, height || 0);
    return Math.max(MIN_SPREAD_FLOOR, MIN_SPREAD_RATIO * shortEdge);
  }

  function pairSpread(pairs) {
    let max = 0;
    for (let i = 0; i < pairs.length; i += 1) {
      for (let j = i + 1; j < pairs.length; j += 1) {
        const d = Math.hypot(pairs[i].px - pairs[j].px, pairs[i].py - pairs[j].py);
        if (d > max) max = d;
      }
    }
    return max;
  }

  function gridSpread(pairs) {
    let max = 0;
    for (let i = 0; i < pairs.length; i += 1) {
      for (let j = i + 1; j < pairs.length; j += 1) {
        const d = Math.hypot(pairs[i].gridX - pairs[j].gridX, pairs[i].gridY - pairs[j].gridY);
        if (d > max) max = d;
      }
    }
    return max;
  }

  const empty = (reason, pairs) => ({
    ok: false, reason, scale: 0, tx: 0, ty: 0,
    residualMeanPx: null, residualMaxPx: null, pairs: pairs.length,
    anchorResiduals: [], inconsistent: false,
    anisotropy: null, diagScaleX: null, diagScaleY: null,
  });

  /**
   * @param {Array<{templateNodeId?:string,gridX:number,gridY:number,px:number,py:number}>} input
   * @param {{width:number,height:number,cellGrid?:number}} [frame]
   */
  function fitUniform(input, frame) {
    const pairs = (input || []).filter((p) => p
      && Number.isFinite(p.gridX) && Number.isFinite(p.gridY)
      && Number.isFinite(p.px) && Number.isFinite(p.py));
    if (pairs.length < MIN_ANCHORS) {
      return empty(`锚点不足：需要至少 ${MIN_ANCHORS} 个不同模板节点（当前 ${pairs.length}）`, pairs);
    }

    const width = frame && Number.isFinite(frame.width) ? frame.width : 0;
    const height = frame && Number.isFinite(frame.height) ? frame.height : 0;
    const minSpread = minSpreadFor(width, height);

    // 同一模板节点重复、或原图点重合都不算有效锚点
    const seenTemplate = new Set();
    for (const p of pairs) {
      const key = p.templateNodeId != null ? String(p.templateNodeId) : `${p.gridX},${p.gridY}`;
      if (seenTemplate.has(key)) return empty('锚点重复：同一模板节点只能有一个锚点', pairs);
      seenTemplate.add(key);
    }
    if (gridSpread(pairs) < 1e-6) return empty('锚点退化：模板节点重合', pairs);
    const spread = pairSpread(pairs);
    if (spread < minSpread) {
      return empty(`锚点退化：原图锚点间距 ${spread.toFixed(1)}px < ${minSpread.toFixed(1)}px`, pairs);
    }

    let sgx = 0, sgy = 0, spx = 0, spy = 0;
    pairs.forEach((p) => { sgx += p.gridX; sgy += p.gridY; spx += p.px; spy += p.py; });
    const n = pairs.length;
    const cgx = sgx / n, cgy = sgy / n, cpx = spx / n, cpy = spy / n;

    let num = 0, den = 0;
    pairs.forEach((p) => {
      const ax = p.gridX - cgx, ay = p.gridY - cgy;
      num += ax * (p.px - cpx) + ay * (p.py - cpy);
      den += ax * ax + ay * ay;
    });
    if (den <= 1e-9) return empty('锚点退化：模板节点跨度过小', pairs);
    const scale = num / den;
    if (!Number.isFinite(scale) || Math.abs(scale) < 1e-4) {
      return empty('拟合失败：比例异常', pairs);
    }
    if (scale <= 0) return empty('拟合失败：比例为负（锚点顺序或坐标异常）', pairs);

    const tx = cpx - scale * cgx;
    const ty = cpy - scale * cgy;

    const anchorResiduals = pairs.map((p) => ({
      templateNodeId: p.templateNodeId != null ? p.templateNodeId : null,
      gridX: p.gridX, gridY: p.gridY, px: p.px, py: p.py,
      residualPx: Math.hypot(p.px - (scale * p.gridX + tx), p.py - (scale * p.gridY + ty)),
    }));
    const residualMeanPx = anchorResiduals.reduce((a, r) => a + r.residualPx, 0) / n;
    const residualMaxPx = Math.max(...anchorResiduals.map((r) => r.residualPx));

    const base = {
      ok: true, reason: '', scale, tx, ty,
      residualMeanPx, residualMaxPx, pairs: n,
      anchorResiduals, inconsistent: false,
      anisotropy: null, diagScaleX: null, diagScaleY: null,
    };

    const cellGridEff = frame && Number.isFinite(frame.cellGrid) && frame.cellGrid > 0
      ? frame.cellGrid : 24;
    const cellPx = Math.abs(scale) * cellGridEff;
    const tolerancePx = Math.max(6, 0.5 * cellPx);

    // 一致性门控（n>=2 全部生效）：统一 scale+tx+ty 有 3 个参数，两点给出 4 个标量约束，
    // 所以“两点无冗余、无法检测不一致”不成立——违反同一 scale 的点对必须能拒绝。
    // 用拟合内重投影残差，而不是留一；留一仍只对 n>=3 有意义。
    const worstByResidual = anchorResiduals.reduce((a, b) => (b.residualPx > a.residualPx ? b : a));
    if (worstByResidual.residualPx > tolerancePx) {
      return {
        ...base,
        ok: false,
        inconsistent: true,
        tolerancePx,
        reason: `锚点不一致：${worstByResidual.templateNodeId || '某锚点'} 重投影误差 `
          + `${worstByResidual.residualPx.toFixed(1)}px > ${tolerancePx.toFixed(1)}px`
          + '（该点与其它锚点不是同一比例/方向；请重标，或再加一个锚点校验）',
      };
    }
    // 方向一致性：同一轴上模板位移与原图位移反号 → 直接拒绝（两点时最直观）
    if (n === 2) {
      const a = pairs[0];
      const b = pairs[1];
      const dgx = b.gridX - a.gridX;
      const dgy = b.gridY - a.gridY;
      const dpx = b.px - a.px;
      const dpy = b.py - a.py;
      const flipped = (Math.abs(dgx) > 1e-9 && Math.abs(dpx) > 1e-9 && Math.sign(dgx) !== Math.sign(dpx))
        || (Math.abs(dgy) > 1e-9 && Math.abs(dpy) > 1e-9 && Math.sign(dgy) !== Math.sign(dpy));
      if (flipped) {
        return {
          ...base,
          ok: false,
          inconsistent: true,
          tolerancePx,
          reason: '锚点不一致：模板位移方向与原图位移方向相反'
            + '（请检查两个锚点是否点到了对应节点）',
        };
      }
    }

    // 明显不一致检测：n>=3 时再做 leave-one-out，用其余锚点预测该点（独立于拟合内残差）。
    let looResiduals = [];
    let inconsistent = false;
    let worst = null;
    if (n >= 3) {
      for (let i = 0; i < n; i += 1) {
        const rest = pairs.filter((_, j) => j !== i);
        let rgx = 0, rgy = 0, rpx = 0, rpy = 0;
        rest.forEach((p) => { rgx += p.gridX; rgy += p.gridY; rpx += p.px; rpy += p.py; });
        const m = rest.length;
        const cgx2 = rgx / m, cgy2 = rgy / m, cpx2 = rpx / m, cpy2 = rpy / m;
        let num2 = 0, den2 = 0;
        rest.forEach((p) => {
          const ax = p.gridX - cgx2, ay = p.gridY - cgy2;
          num2 += ax * (p.px - cpx2) + ay * (p.py - cpy2);
          den2 += ax * ax + ay * ay;
        });
        if (den2 <= 1e-9) continue;
        const s2 = num2 / den2;
        if (!Number.isFinite(s2) || s2 <= 0) continue;
        const tx2 = cpx2 - s2 * cgx2;
        const ty2 = cpy2 - s2 * cgy2;
        const target = pairs[i];
        const r = Math.hypot(target.px - (s2 * target.gridX + tx2),
          target.py - (s2 * target.gridY + ty2));
        const entry = {
          templateNodeId: target.templateNodeId != null ? target.templateNodeId : null,
          px: target.px, py: target.py, looResidualPx: r,
        };
        looResiduals.push(entry);
        if (!worst || r > worst.looResidualPx) worst = entry;
      }
      if (worst && worst.looResidualPx > tolerancePx) inconsistent = true;
    }
    base.looResiduals = looResiduals;
    base.tolerancePx = tolerancePx;
    if (inconsistent) {
      return {
        ...base,
        ok: false,
        inconsistent: true,
        reason: `锚点不一致：${worst.templateNodeId || '某锚点'} 留一预测误差 `
          + `${worst.looResidualPx.toFixed(1)}px > ${tolerancePx.toFixed(1)}px（请删除该锚点重标）`,
      };
    }

    // 诊断用：x/y 独立比例（不应用）
    let varx = 0, vary = 0, covx = 0, covy = 0;
    pairs.forEach((p) => {
      const ax = p.gridX - cgx, ay = p.gridY - cgy;
      varx += ax * ax; vary += ay * ay;
      covx += ax * (p.px - cpx);
      covy += ay * (p.py - cpy);
    });
    const diagScaleX = varx > 1e-6 ? covx / varx : null;
    const diagScaleY = vary > 1e-6 ? covy / vary : null;
    base.diagScaleX = diagScaleX;
    base.diagScaleY = diagScaleY;
    base.anisotropy = (diagScaleX && diagScaleY && diagScaleX > 0 && diagScaleY > 0)
      ? Math.max(diagScaleX, diagScaleY) / Math.min(diagScaleX, diagScaleY)
      : null;
    return base;
  }

  function project(fit, gridX, gridY) {
    return { px: fit.scale * gridX + fit.tx, py: fit.scale * gridY + fit.ty };
  }

  /**
   * 第三点及以后的核对残差（leave-one-out）：用其余锚点预测该点，
   * 是真正的独立核对，不是拟合内残差。
   */
  function holdoutResiduals(fit) {
    if (!fit || !fit.looResiduals || fit.looResiduals.length < 3) return [];
    return fit.looResiduals.slice(2);
  }

  const api = {
    fitUniform, project, holdoutResiduals,
    minSpreadFor, MIN_ANCHORS, MIN_SPREAD_RATIO, MIN_SPREAD_FLOOR, INCONSISTENT_RATIO,
  };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  global.BlackflowCalib = api;
}(typeof window !== 'undefined' ? window : globalThis));
