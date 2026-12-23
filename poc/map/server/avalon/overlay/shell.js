/* Viewport shell. Mount after the existing page and profile controls initialize. */
(() => {
  const api = window.AvalonUI ||= {};
  api.shell = ({root, state}) => {
    const header = root.querySelector('header'), geo = root.querySelector('#geo');
    if (!header || !geo) throw Error('Avalon shell requires header and map');
    const menu = document.createElement('details');
    menu.className = 'avalon-more';
    const summary = document.createElement('summary');
    summary.textContent = 'More';
    menu.append(summary);
    const links = [...header.querySelectorAll(':scope > a')];
    const positions = links.map(a => [a, a.nextSibling]);
    links.forEach(a => menu.append(a));
    header.append(menu);
    root.classList.add('avalon-shell');
    const close = focus => { if (menu.open) { menu.open = false; if (focus) summary.focus(); } };
    const outside = e => { if (!menu.contains(e.target)) close(false); };
    const keyboard = e => { if (e.key === 'Escape' && menu.open) { e.preventDefault(); e.stopPropagation(); close(true); } };
    const legend = root.querySelector('#legend');
    const decorate = () => {
      if (!legend) return;
      const tags = legend.querySelector('.tags');
      if (!tags || tags.querySelector('.avalon-legend-details')) return;
      const entries = [...tags.children];
      const shaded = entries.find(el => el.querySelector('.ramp'));
      const others = entries.filter(el => el !== shaded);
      if (!others.length) return;
      const details = document.createElement('details');
      details.className = 'avalon-legend-details';
      const label = document.createElement('summary');
      label.textContent = shaded ? 'Other layers' : 'Layer details';
      details.append(label, ...others);
      tags.append(details);
    };
    const observer = new MutationObserver(decorate);
    if (legend) { decorate(); observer.observe(legend, {childList:true, subtree:true}); }
    const sync = () => {
      const focused = state.get().focus;
      header.inert = focused && root.dataset.avalonView === 'map';
      root.classList.toggle('avalon-shell-focus', header.inert);
      if (focused || root.dataset.avalonView !== 'map') close(false);
    };
    const viewObserver = new MutationObserver(sync);
    viewObserver.observe(root, {attributes:true, attributeFilter:['data-avalon-view']});
    const off = state.subscribe(sync);
    sync();
    root.addEventListener('pointerdown', outside);
    root.addEventListener('keydown', keyboard);
    return () => {
      off(); observer.disconnect(); viewObserver.disconnect();
      root.removeEventListener('pointerdown', outside); root.removeEventListener('keydown', keyboard);
      header.inert = false;
      positions.reverse().forEach(([a, next]) => header.insertBefore(a, next?.parentNode === header ? next : menu));
      menu.remove(); root.classList.remove('avalon-shell', 'avalon-shell-focus');
      const details = legend?.querySelector('.avalon-legend-details');
      if (details) { [...details.children].slice(1).forEach(el => details.before(el)); details.remove(); }
    };
  };
})();
