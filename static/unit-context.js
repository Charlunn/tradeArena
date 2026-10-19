/* One tab, one explicitly selected trading unit. Switching reloads the page so
   late responses cannot repaint a new unit, and no active unit is shared. */
(() => {
  let unit = new URLSearchParams(location.search).get('unit');
  const headers = () => unit ? {'X-Arena-Unit':unit} : {};
  function selectDefault(value) {
    if (!unit && value) {
      unit=value;
      const url=new URL(location.href);url.searchParams.set('unit',unit);
      history.replaceState(null,'',url);
    }
  }
  function mount(units, selected, anchor, blocked=()=>false) {
    selectDefault(selected);
    let wrap=document.getElementById('enterprise-unit-switch');
    if (!anchor || !Array.isArray(units) || units.length<2) {wrap?.remove();return;}
    if(!wrap){wrap=document.createElement('label');wrap.id='enterprise-unit-switch';wrap.style.cssText='display:inline-flex;gap:6px;align-items:center;margin:6px;max-width:100%;font-size:12px';wrap.append('交易单元 ');const picker=document.createElement('select');picker.setAttribute('aria-label','当前企业交易单元');picker.style.cssText='max-width:220px;padding:4px;color:#173759;background:white;border:1px solid #b8c9dc';wrap.append(picker);anchor.insertAdjacentElement('afterend',wrap);picker.addEventListener('change',()=>{if(blocked()){picker.value=unit;alert('当前操作或申报结果尚未核实，请先完成核查再切换交易单元');return;}const url=new URL(location.href);url.searchParams.set('unit',picker.value);location.assign(url);});}
    const picker=wrap.querySelector('select');picker.replaceChildren(...units.map(row=>{const option=document.createElement('option');option.value=row.id;option.textContent=`${row.category_name||row.archetype||''} · ${row.name}`;return option;}));picker.value=selected||unit;
    wrap.title='同企业各单元分别申报、计次与结算；企业合计不抵消单元偏差';
  }
  window.ArenaUnit={headers,selectDefault,mount,get:()=>unit,addTo:params=>{if(unit)params.set('unit',unit);return params;}};
})();
