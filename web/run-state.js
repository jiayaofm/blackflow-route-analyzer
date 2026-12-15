// 分队强化由当前分队的完整道具 ID 决定。藏品获得层数不表示强化等级。
(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const bands = new Map(), squads = new Map();
  const validGrade = n => Number.isInteger(n) && n >= 0 && n <= 16;
  const tierName = level => ['未强化','强化 Ⅰ','强化 Ⅱ'][level] || '强化待核';
  function init(list) {
    for (const s of list) {
      squads.set(s.id, s);
      s.bandLevels?.forEach((key, level) => bands.set(key, {key, squad:s, level}));
    }
    $('squad').prepend(new Option('待选择分队', ''));
    for (let n=16; n>=0; n--) $('difficulty').add(new Option('N'+n, String(n)));
  }
  function read(rows) {
    const ids = new Set((rows || []).filter(r => r?.kind === 'band' && !r.used &&
      (r.count ?? 1) > 0).map(r => r.id));
    return ids.size === 1 ? bands.get([...ids][0]) : undefined;
  }
  function applyBand(m, band) {
    m.squadId = band?.squad.id || '';
    m.civilization.tier = m.squadId === 'civilization' ? band.level : 'unknown';
  }
  function restore(m, src) {
    const prior = src.profile;
    // 兼容旧存档，保留玩家已经明确修改过的分队和档位。
    const legacy = !prior && m.memorySession;
    const band = legacy ? read(m.memoryRelics) : bands.get(prior?.band);
    const grade = legacy ? m.difficulty : prior?.grade;
    m.profile = {
      grade:validGrade(grade) ? grade : null, band:band?.key || null,
      manualLevel:prior?.manualSquad && squads.get(m.squadId)?.bandLevels?.[prior.manualLevel]
        ? prior.manualLevel : 'unknown',
      manualGrade:prior?.manualGrade === true,
      manualSquad:legacy ? (!!src.squadId && src.squadId !== 'civilization' ||
        m.civilization.tier !== 'unknown') : prior?.manualSquad === true
    };
    if (!m.profile.manualSquad && (band || legacy)) applyBand(m, band);
    if (!m.profile.manualGrade && m.profile.grade !== null) m.difficulty = grade;
    if (m.squadId !== 'civilization') m.civilization.tier = 'unknown';
  }
  function sync(next, old, snap, useMap, useRelics) {
    if (!useMap && !useRelics) return;
    const same = !!snap.session && snap.session === old.memorySession;
    const prior = old.profile || {};
    const band = read(snap.relics);
    next.profile = {
      grade:useMap ? snap.map.difficulty : prior.grade ?? null,
      band:band?.key || null,
      manualLevel:same ? prior.manualLevel : 'unknown',
      manualGrade:(!useMap || same) && !!prior.manualGrade,
      manualSquad:same && !!prior.manualSquad
    };
    if (useMap) next.difficulty = next.profile.manualGrade ? old.difficulty : snap.map.difficulty;
    if (!next.profile.manualSquad) applyBand(next, band);
    if (useMap && !same && old.memorySession) next.relicIds = [];
  }
  function reset(m) {
    const p = m.profile;
    if (validGrade(p.grade)) {
      m.difficulty = p.grade;
      p.manualGrade = false;
    }
    if (p.band || m.memorySession) {
      applyBand(m, bands.get(p.band));
      p.manualSquad = false;
      p.manualLevel = 'unknown';
    }
  }
  const immune = m => m.squadId === 'civilization' && m.civilization?.tier >= 1;
  function benefit(m) {
    if (m.squadId !== 'civilization') return '';
    const effect = squads.get(m.squadId)?.effects?.idealSourceDestroyed;
    if (!effect) return '';
    const tier = m.civilization.tier;
    return '清除理想源 +' + effect.apRefund + ' AP · 随机藏品 ' +
      effect.collectiblesByTier[tier] + ' 件' + (tier === 'unknown' ? '（暂估）' : '');
  }
  function render(m) {
    const p = m.profile || {}, band = bands.get(p.band), s = squads.get(m.squadId);
    const manual = p.manualGrade || p.manualSquad;
    const level = m.squadId === 'civilization' ? m.civilization.tier :
      p.manualSquad ? p.manualLevel : band?.level;
    $('run-grade').textContent = 'N'+m.difficulty;
    $('run-squad').textContent = s?.name || '分队待补';
    $('run-tier').hidden = !s || s.bandLevels?.length <= 1;
    $('run-tier').textContent = tierName(level);
    $('run-effect').textContent = benefit(m) || (s?.modeled === false ? '分队专属效果暂未计分' :
      !s ? '点校正选择分队，当前不计分队效果' : '');
    $('run-source').textContent = manual ? '手动校正' : !s ? '待核对' :
      band && validGrade(p.grade) ? '自动读取' : band ? '分队已读取' : '手动配置';
    $('run-source').classList.toggle('synced', !!band && !manual);
    $('tier-field').hidden = $('run-tier').hidden;
    for (const option of $('civ-tier').options) {
      option.hidden = option.value !== 'unknown' && !s?.bandLevels?.[option.value];
    }
    $('civ-tier').value = String(level ?? 'unknown');
    $('reset-run').hidden = !(p.manualGrade && validGrade(p.grade) ||
      p.manualSquad && (p.band || m.memorySession));
    $('plan-brief').textContent = $('risk-mode').selectedOptions[0]?.textContent + ' · ' +
      $('hunt-mode').selectedOptions[0]?.textContent;
  }
  window.RunState = {init, read, validGrade, tierName, restore, sync, reset, render, immune, benefit};
})();
