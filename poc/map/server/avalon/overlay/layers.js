(function () {
  const api = window.AvalonUI = window.AvalonUI || {};
  api.layers = function ({root, state}) {
    const aside = root.querySelector('main > aside'), background = root.querySelector('#background');
    if (!aside || !background) throw new Error('Layers requires the existing aside and background');
    const anchors = [aside, background].map(node => {const mark = document.createComment('layers origin'); node.before(mark); return mark;});
    const host = document.createElement('section');
    host.className = 'avalon-layers';
    host.innerHTML = '<button class="avalon-layers-toggle" aria-controls="avalon-layers-panel" aria-expanded="false">Layers</button><div id="avalon-layers-panel" role="region" aria-label="Weather layers"><div class="avalon-layers-actions"><button type="button" class="avalon-layers-pin">Pin layers</button><button type="button" class="avalon-layers-close" aria-label="Close layers">Close</button></div></div>';
    root.append(host);
    const toggle = host.querySelector('.avalon-layers-toggle'), panel = host.querySelector('#avalon-layers-panel');
    const pin = host.querySelector('.avalon-layers-pin'), close = host.querySelector('.avalon-layers-close');
    panel.append(background, aside);
    let openTimer, closeTimer, wasOpen = false, disposed = false;
    const fine = matchMedia('(hover: hover) and (pointer: fine)');
    const map = () => root.dataset.avalonView === 'map';
    const cancel = () => {clearTimeout(openTimer); clearTimeout(closeTimer);};
    const hide = () => {cancel(); state.patch({drawer:'closed', pinned:false});};
    function render() {
      const s = state.get(), opened = map() && !s.focus && (s.pinned || s.drawer !== 'closed');
      host.hidden = !map() || s.focus;
      host.dataset.open = String(opened);
      panel.inert = !opened;
      panel.setAttribute('aria-hidden', String(!opened));
      toggle.setAttribute('aria-expanded', String(opened));
      pin.textContent = s.pinned ? 'Unpin layers' : 'Pin layers';
      pin.setAttribute('aria-pressed', String(s.pinned));
      if (wasOpen && !opened && panel.contains(document.activeElement) && !host.hidden) toggle.focus();
      wasOpen = opened;
    }
    const count = () => {
      const checked = aside.querySelectorAll('input[type="checkbox"]:checked');
      // The existing layer heading carries the enabled-layer count independently of render settings.
      const label = aside.querySelector('.row small')?.textContent;
      toggle.textContent = 'Layers (' + (label?.match(/\d+/)?.[0] ?? checked.length) + ')';
    };
    toggle.onclick = () => {cancel(); const s=state.get(); if(s.drawer==='open'||s.pinned) hide(); else state.patch({drawer:'open'});};
    pin.onclick = () => {cancel(); state.patch({pinned:!state.get().pinned,drawer:'open'});};
    close.onclick = hide;
    host.onpointerenter = e => {
      clearTimeout(closeTimer);
      if(fine.matches && e.pointerType==='mouse' && state.get().drawer==='closed')
        openTimer=setTimeout(()=>state.patch({drawer:'preview'}),250);
    };
    host.onpointerleave = () => {
      clearTimeout(openTimer);
      closeTimer=setTimeout(()=>{if(state.get().drawer==='preview'&&!state.get().pinned&&!host.contains(document.activeElement)) state.patch({drawer:'closed'});},300);
    };
    const focusOut = () => {setTimeout(()=>{if(!disposed&&state.get().drawer==='preview'&&!host.contains(document.activeElement)) state.patch({drawer:'closed'});},0);};
    host.addEventListener('focusout',focusOut);
    const outside = e => {if(!host.contains(e.target)&&!state.get().pinned&&state.get().drawer!=='closed') state.patch({drawer:'closed'});};
    document.addEventListener('pointerdown',outside);
    // Keep gestures within the drawer from reaching map gesture handlers.
    const stop = e => e.stopPropagation();
    for(const type of ['pointerdown','wheel','touchstart','touchmove']) panel.addEventListener(type,stop);
    const observer = new MutationObserver(count);
    observer.observe(aside,{subtree:true,childList:true,characterData:true,attributes:true});
    aside.addEventListener('change',count);
    const viewObserver = new MutationObserver(render);
    viewObserver.observe(root,{attributes:true,attributeFilter:['data-avalon-view']});
    const unsubscribe=state.subscribe(render);
    count();render();
    return () => {
      disposed=true;cancel();unsubscribe();observer.disconnect();viewObserver.disconnect();
      document.removeEventListener('pointerdown',outside);aside.removeEventListener('change',count);
      [aside,background].forEach((node,i)=>{anchors[i].replaceWith(node);});
      host.removeEventListener('focusout',focusOut);host.remove();
    };
  };
})();
