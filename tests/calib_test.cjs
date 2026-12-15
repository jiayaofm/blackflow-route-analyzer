/** calib.js 纯函数行为测试（无依赖，node 直接跑）。 */
const assert = require('node:assert/strict');
const calib = require('../web/calib.js');

function anchors(list) {
  return list.map(([gx, gy, px, py]) => ({ gridX: gx, gridY: gy, px, py }));
}

const results = [];
function test(name, fn) {
  try {
    fn();
    results.push({ name, ok: true });
  } catch (err) {
    results.push({ name, ok: false, error: String(err && err.message || err) });
  }
}

// 1) 正常三点：等边 6.5 px/grid，应精确复原
test('valid three anchors recover uniform scale', () => {
  const fit = calib.fitUniform(anchors([
    [0, 0, 650, 290],
    [0, 24, 650, 446],
    [48, 24, 962, 446],
  ]));
  assert.equal(fit.ok, true);
  assert.ok(Math.abs(fit.scale - 6.5) < 1e-9, `scale=${fit.scale}`);
  assert.ok(Math.abs(fit.tx - 650) < 1e-6);
  assert.ok(Math.abs(fit.ty - 290) < 1e-6);
  assert.ok(fit.residualMaxPx < 1e-6);
  assert.ok(fit.anisotropy !== null && Math.abs(fit.anisotropy - 1) < 1e-6);
});

// 2) 只有 1 个锚点：必须拒绝
test('single anchor rejected', () => {
  const fit = calib.fitUniform(anchors([[0, 0, 650, 290]]));
  assert.equal(fit.ok, false);
  assert.match(fit.reason, /锚点不足/);
});

// 3) 两个锚点在同一点（间距 0）：退化，必须拒绝
test('coincident anchors rejected', () => {
  const fit = calib.fitUniform(anchors([
    [0, 0, 650, 290],
    [24, 0, 650, 290],
  ]));
  assert.equal(fit.ok, false);
  assert.match(fit.reason, /退化/);
});

// 4) 两个锚点间距小于阈值：退化，必须拒绝
test('too-close anchors rejected', () => {
  const fit = calib.fitUniform(anchors([
    [0, 0, 650, 290],
    [24, 0, 660, 292],
  ]));
  assert.equal(fit.ok, false);
  assert.match(fit.reason, /退化/);
});

// 5) 模板节点重合：退化
test('coincident template grid rejected', () => {
  const fit = calib.fitUniform(anchors([
    [0, 0, 650, 290],
    [0, 0, 900, 600],
  ]));
  assert.equal(fit.ok, false);
  assert.match(fit.reason, /重复|退化/);
});

// 6) 各向异性锚点：统一缩放模型下判为不一致，禁止应用
test('anisotropic anchors marked inconsistent under uniform model', () => {
  const fit = calib.fitUniform(anchors([
    [0, 0, 650, 290],
    [0, 24, 650, 398],
    [48, 24, 1034, 398],
  ]), { width: 1919, height: 1079, cellGrid: 24 });
  assert.equal(fit.ok, false);
  assert.equal(fit.inconsistent, true);
  assert.match(fit.reason, /不一致/);
  assert.ok(fit.residualMaxPx > 10, `max=${fit.residualMaxPx}`);
});

// 7) project 与 fit 一致
test('project matches fitted grid mapping', () => {
  const fit = calib.fitUniform(anchors([
    [0, 0, 650, 290],
    [0, 24, 650, 446],
    [48, 24, 962, 446],
  ]));
  const p = calib.project(fit, 96, 72);
  assert.ok(Math.abs(p.px - (650 + 96 * 6.5)) < 1e-6);
  assert.ok(Math.abs(p.py - (290 + 72 * 6.5)) < 1e-6);
});

// 8) 非法输入被过滤
test('non-finite anchors filtered', () => {
  const fit = calib.fitUniform([
    { gridX: 0, gridY: 0, px: 650, py: 290 },
    { gridX: Number.NaN, gridY: 0, px: 700, py: 300 },
  ]);
  assert.equal(fit.ok, false);
  assert.match(fit.reason, /锚点不足/);
});


// 9) 第三个独立点核对：残差被单独列出
test('third anchor residual exposed for holdout check', () => {
  const fit = calib.fitUniform(
    anchors([[0, 0, 650, 290], [0, 24, 650, 446], [48, 24, 962, 448]]),
    { width: 1919, height: 1079, cellGrid: 24 },
  );
  assert.equal(fit.ok, true);
  const hold = calib.holdoutResiduals(fit);
  assert.equal(hold.length, 1);
  assert.ok(hold[0].looResidualPx > 1 && hold[0].looResidualPx < 4, `r=${hold[0].looResidualPx}`);
});

// 10) 同一模板节点重复锚点：拒绝
test('duplicate template anchor rejected', () => {
  const fit = calib.fitUniform([
    { templateNodeId: 't1', gridX: 0, gridY: 0, px: 650, py: 290 },
    { templateNodeId: 't1', gridX: 0, gridY: 0, px: 900, py: 600 },
  ], { width: 1919, height: 1079, cellGrid: 24 });
  assert.equal(fit.ok, false);
  assert.match(fit.reason, /重复/);
});

// 11) 明显不一致（一个锚点偏一格）：禁止应用
test('inconsistent anchor forbids apply', () => {
  // 前两点正常，第三点明显偏离（偏 200px+）
  const fit = calib.fitUniform(
    anchors([[0, 0, 650, 290], [0, 24, 650, 446], [48, 24, 1300, 446]]),
    { width: 1919, height: 1079, cellGrid: 24 },
  );
  assert.equal(fit.ok, false);
  assert.equal(fit.inconsistent, true);
  assert.match(fit.reason, /不一致/);
});

// 13) P1 回归：两点方向/比例不符 → 必须拒绝（不能因为“两点无冗余”放行）
//     Codex 反例：grid(0,0)→(650,290)、grid(0,24)→(950,440)
test('two anchors with wrong direction rejected', () => {
  const fit = calib.fitUniform([
    { templateNodeId: 't1', gridX: 0, gridY: 0, px: 650, py: 290 },
    { templateNodeId: 't2', gridX: 0, gridY: 24, px: 950, py: 440 },
  ], { width: 1919, height: 1079, cellGrid: 24 });
  assert.equal(fit.ok, false);
  assert.equal(fit.inconsistent, true);
  assert.ok(fit.residualMaxPx > 140, `max=${fit.residualMaxPx}`);
  assert.ok(fit.tolerancePx > 0);
  assert.ok(fit.residualMaxPx > fit.tolerancePx);
  assert.match(fit.reason, /不一致/);
});

// 14) 正常两点仍必须可用（不能为了拒绝反例而要求第三点）
test('valid two anchors still accepted', () => {
  const fit = calib.fitUniform([
    { templateNodeId: 't1', gridX: 0, gridY: 0, px: 650, py: 290 },
    { templateNodeId: 't2', gridX: 0, gridY: 24, px: 650, py: 440 },
  ], { width: 1919, height: 1079, cellGrid: 24 });
  assert.equal(fit.ok, true);
  assert.equal(fit.inconsistent, false);
  assert.ok(Math.abs(fit.scale - 6.25) < 1e-9, `scale=${fit.scale}`);
  assert.ok(Math.abs(fit.tx - 650) < 1e-6);
  assert.ok(Math.abs(fit.ty - 290) < 1e-6);
  assert.ok(fit.residualMaxPx < 1e-6);
});

// 15) 反向拖动（原图位移与模板位移反号）：拒绝
test('two anchors reversed axis rejected', () => {
  const fit = calib.fitUniform([
    { templateNodeId: 't1', gridX: 0, gridY: 0, px: 650, py: 290 },
    { templateNodeId: 't2', gridX: 24, gridY: 0, px: 500, py: 290 },
  ], { width: 1919, height: 1079, cellGrid: 24 });
  assert.equal(fit.ok, false);
  assert.match(fit.reason, /不一致|比例为负/);
});

// 16) 三点正常仍通过，且留一核对仍保留
test('three anchors keep leave-one-out check', () => {
  const fit = calib.fitUniform([
    { templateNodeId: 't1', gridX: 0, gridY: 0, px: 650, py: 290 },
    { templateNodeId: 't2', gridX: 0, gridY: 24, px: 650, py: 440 },
    { templateNodeId: 't8', gridX: 48, gridY: 24, px: 958, py: 440 },
  ], { width: 1919, height: 1079, cellGrid: 24 });
  assert.equal(fit.ok, true);
  assert.equal(fit.looResiduals.length, 3);
  assert.ok(fit.looResiduals.every((r) => r.looResidualPx <= fit.tolerancePx));
});

// 12) 小图使用相对最小间距，不硬套 40px
test('min spread scales with frame size', () => {
  assert.equal(calib.minSpreadFor(1919, 1079), 24);   // 0.02*1079=21.6 → 取下限 24
  assert.equal(calib.minSpreadFor(400, 300), 24);     // 0.02*300=6 → 取下限 24
  assert.equal(calib.minSpreadFor(4000, 3000), 60);   // 0.02*3000=60
});

const failed = results.filter((r) => !r.ok);
console.log(JSON.stringify({ total: results.length, failed: failed.length, results }, null, 2));
process.exit(failed.length ? 1 : 0);
