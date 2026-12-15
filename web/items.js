/* Local item reference. All text is inserted as textContent, including imported data. */
(() => {
  'use strict';
  const $ = sel => document.querySelector(sel);
  const el = (tag, label, cls) => {
    const out = document.createElement(tag);
    if (label != null) out.textContent = label;
    if (cls) out.className = cls;
    return out;
  };
  const kinds = {relic:'藏品',move:'加工品',goods:'自然物',passive:'概念体'};
  const rarity = {NORMAL:'普通',RARE:'稀有',SUPER_RARE:'珍贵'};
  let catalog, map;
  const dialog = $('#item-book'), search = $('#item-search');
  function icon(info) {
    const badge = el('span', Array.from(info.name.trim())[0] || '·', 'item-initial');
    badge.setAttribute('aria-hidden', 'true');
    return badge;
  }
  function inventoryText(row) {
    if (row.kind === 'move') return '剩 ' + (row.remainingUses ?? '?') + ' 次' + (row.equipped ? ' · 已装载' : '');
    if (row.kind === 'relic') return '×' + (row.count ?? '?') + (row.layer ? ' · ' + row.layer + ' 层' : '') + (row.used ? ' · 已使用' : '');
    if (row.kind === 'goods' && Number.isInteger(row.value)) return '估价 ' + row.value;
    if (row.kind === 'passive') return '概念体';
    if (row.kind === 'unknown' && Number.isInteger(row.value)) return '读数 ' + row.value;
    return '';
  }
  function detail(row, fallback) {
    const item = catalog?.get(row.id);
    const out = el('div', null, 'inv-line');
    if (item) out.append(icon(item));
    const body = el('div');
    body.append(el('b', fallback || [item?.name || row.name || row.id, inventoryText(row)].filter(Boolean).join(' · ')));
    if (item) {
      const tag = row.used || row.count === 0 || row.remainingUses === 0 ? '已失效或用尽' : item.model;
      body.append(el('div', tag + ' · ' + item.effect, 'tiny muted'));
    }
    out.title = [row.id,row.key].filter(Boolean).join(' / ');
    out.append(body);
    return out;
  }
  function summary(box, m) {
    map = m;
    const ids = new Set([...(m.memoryRelicIds || []), ...(m.relicIds || [])]);
    const goods = m.memoryGoods;
    const notes = [];
    if (goods) {
      const count = goods.length, space = m.memoryLimit;
      notes.push('零件箱 ' + count + (Number.isInteger(space) ? ' / ' + space : ''));
      const natural = goods.filter(g=>g?.kind === 'goods');
      const priced = g => Number.isInteger(g?.value) && g.value >= 0 && g.value <= 999;
      const total = rows => rows.reduce((n,g)=>n+g.value,0);
      if (goods.length && goods.every(priced)) notes.push('总估价 ' + total(goods));
      if (goods.length && natural.every(priced)) notes.push('可售自然物 ' + total(natural) + ' 锭');
      if (ids.has('sad_red')) notes.push('悲伤的红 · 生命与攻击力 +' + count * 8 + '%');
      if (ids.has('empty_bed') && Number.isInteger(space)) notes.push('空床 · ' + (space-count >= 4 ? '部署费用 −6' : '空位不足 4 个'));
    }
    if (ids.has('hide_seek')) notes.push('迷藏 · 标记位置请在游戏内确认');
    if (ids.has('sun_pact')) notes.push('祭日之契 · 每件加工品最多使用一次');
    if (ids.has('satiate')) notes.push('果腹 · 每件加工品的末次移动免 AP');
    if (notes.length) box.append(el('div', notes.join(' / '), 'inv-benefits'));
  }
  function render() {
    const list = $('#item-cards'), tabs = $('#item-tabs');
    const owned = new Map();
    for (const row of [...(map?.memoryGoods || []), ...(map?.memoryRelics || [])]) {
      if (!row || !catalog.has(row.id)) continue;
      if (!owned.has(row.id)) owned.set(row.id, []);
      owned.get(row.id).push(row);
    }
    const query = search.value.trim().toLowerCase();
    const group = tabs.dataset.filter || 'all';
    const data = [...catalog.values()];
    tabs.replaceChildren();
    for (const [kind,label] of Object.entries({all:'全部',owned:'已导入',...kinds})) {
      const n = kind === 'all' ? data.length : kind === 'owned' ? owned.size : data.filter(r=>r.kind===kind).length;
      const button = el('button', label + ' ' + n, 'btn btn-small');
      button.dataset.kind = kind;
      button.setAttribute('aria-pressed', String(kind === group));
      button.onclick = () => {
        tabs.dataset.filter = kind;
        render();
        tabs.querySelector('[aria-pressed=true]').focus({preventScroll:true});
      };
      tabs.append(button);
    }
    const result = data.filter(r => (group === 'all' || (group === 'owned' ? owned.has(r.id) : r.kind === group)) &&
      (!query || [r.name, r.effect, r.id, r.order, r.model, kinds[r.kind]].join(' ').toLowerCase().includes(query)));
    result.sort((a,b)=>Number(owned.has(b.id))-Number(owned.has(a.id)) || (a.order ?? '999').localeCompare(b.order ?? '999'));
    $('#item-total').textContent = '找到 ' + result.length + ' 种';
    list.replaceChildren();
    if (!result.length) list.append(el('p', group === 'owned' && !owned.size ? '先读取当前局并应用库存，再查看已导入物品。' : '没有匹配项，试试名称或效果关键词。', 'muted'));
    const frag = document.createDocumentFragment();
    for (const info of result) {
      const card = el('article',null,'item-card');
      card.dataset.tier = info.rarity;
      card.title = info.id;
      const head = el('div',null,'item-head');
      const title = el('div');
      title.append(el('b',info.name),el('small',[kinds[info.kind],rarity[info.rarity],info.order && 'No.'+info.order].filter(Boolean).join(' · ')));
      head.append(icon(info), title);
      card.append(head,el('p',info.effect));
      const meta = el('div',null,'item-meta');
      meta.append(el('span',info.model, info.model === '仅展示' ? 'muted' : 'active-rule'));
      if (info.kind === 'move') meta.append(el('span','基础 ' + info.ap + ' AP · 初始 ' + info.initialUses + ' 次'));
      if (info.kind === 'goods') meta.append(el('span','基础估价 ' + info.sellPrice));
      card.append(meta);
      if (owned.has(info.id)) {
        const rows = owned.get(info.id);
        card.append(el('div', '已导入 · ' + rows.map(inventoryText).join(' / '), 'item-owned'));
      }
      frag.append(card);
    }
    list.append(frag);
    list.scrollTop = 0;
  }
  dialog.addEventListener('keydown', e => e.stopPropagation());
  $('#item-close').onclick = () => dialog.close();
  $('#item-open').onclick = () => {
    search.value = '';
    $('#item-tabs').dataset.filter = 'all';
    dialog.showModal();
    render();
    search.focus();
  };
  search.oninput = render;
  window.ItemBook = {detail, summary, inventoryText, async load() {
    try {
      const response = await fetch('/items.json?v=20261215b');
      if (!response.ok) throw Error('catalog');
      const data = await response.json();
      catalog = new Map(Object.entries(data.items).map(([id,info])=>[id,{...info,id}]));
      $('#item-open').disabled = false;
    } catch {
      $('#item-open').textContent = '图鉴加载失败';
    }
  }};
})();
