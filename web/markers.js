/* Occupancy and visible attachments are independent of type and fog hypotheses. */
window.NodeMarkers=(()=>{
  const names={roamer:'流窜“居民”',fruit:'藏果地'};
  const keys=Object.keys(names);
  function values(raw) {
    const out={};
    for (const key of keys) if(typeof raw?.[key]==='boolean') out[key]=raw[key];
    return Object.keys(out).length?out:null;
  }
  function normalize(n) {
    return {markerRead:values(n.markerRead),manualMarkers:values(n.manualMarkers)};
  }
  const hasManual=n=>keys.some(k=>typeof n.manualMarkers?.[k]==='boolean');
  const active=(n,key)=>(n.manualMarkers?.[key]??n.markerRead?.[key])===true;
  function sync(n,fresh) {
    n.markerRead=values(fresh.markerRead);
    // Once observation agrees, follow subsequent changes (including a moving resident).
    for(const key of keys) {
      if(typeof n.manualMarkers?.[key]==='boolean' && n.manualMarkers[key]===n.markerRead?.[key])
        delete n.manualMarkers[key];
    }
    n.manualMarkers=values(n.manualMarkers);
  }
  function toggle(n,key) {
    if(!keys.includes(key))return;
    const next={...n.manualMarkers};
    if(typeof next[key]==='boolean')delete next[key];
    else next[key]=n.markerRead?.[key]!==true;
    n.manualMarkers=values(next);
  }
  function summary(nodes) {
    if(!nodes.some(n=>n.markerRead))return '节点标记未读取，可在地图上手动补充';
    return keys.map(k=>{
      const missing=nodes.filter(n=>typeof n.markerRead?.[k]!=='boolean').length;
      const count=nodes.filter(n=>n.markerRead?.[k]===true).length;
      if(missing===nodes.length)return names[k]+' 未读取';
      if(!missing)return names[k]+' '+count;
      return names[k]+(count?' '+count:'')+'（'+missing+' 格待核）';
    }).join(' · ');
  }
  return {names,keys,normalize,active,hasManual,sync,toggle,summary};
})();
