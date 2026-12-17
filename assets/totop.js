/* Botón flotante "volver arriba": aparece al bajar, a la derecha. */
(() => {
  if (document.getElementById('sis-top')) return;
  const css = document.createElement('style');
  css.textContent =
    '#sis-top{position:fixed;right:clamp(16px,2.4vw,32px);bottom:clamp(16px,2.4vw,32px);z-index:55;width:56px;height:56px;border:0;border-radius:50%;' +
    'background:#CF0A2C;color:#FBF6EA;display:flex;align-items:center;justify-content:center;cursor:pointer;' +
    'box-shadow:0 0 0 3px #FBF6EA,0 10px 24px rgba(119,5,35,.28);opacity:0;visibility:hidden;transform:translateY(14px) rotate(0);' +
    'transition:opacity .35s,visibility .35s,transform .45s cubic-bezier(.16,1,.3,1),background .3s}' +
    '#sis-top.on{opacity:1;visibility:visible;transform:translateY(0)}' +
    '#sis-top:hover{background:#770523;transform:translateY(-3px) rotate(-8deg)}' +
    '#sis-top:focus-visible{outline:2px solid #770523;outline-offset:4px}' +
    '#sis-top svg{width:22px;height:22px}' +
    '@media (prefers-reduced-motion:reduce){#sis-top{transition:none}}';
  document.head.appendChild(css);

  const b = document.createElement('button');
  b.id = 'sis-top';
  b.type = 'button';
  b.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 19V5M5 12l7-7 7 7"/></svg>';
  const label = () => (document.documentElement.lang || 'es').startsWith('en') ? 'Back to top' : 'Volver arriba';
  b.setAttribute('aria-label', label());
  b.title = label();
  document.body.appendChild(b);

  const reduce = window.matchMedia('(prefers-reduced-motion: reduce)');
  b.addEventListener('click', () => {
    window.scrollTo({ top: 0, behavior: reduce.matches ? 'auto' : 'smooth' });
  });

  let ticking = false;
  const check = () => {
    ticking = false;
    b.classList.toggle('on', window.scrollY > window.innerHeight * 0.6);
    const l = label();
    if (b.getAttribute('aria-label') !== l) { b.setAttribute('aria-label', l); b.title = l; }
  };
  window.addEventListener('scroll', () => { if (!ticking) { ticking = true; requestAnimationFrame(check); } }, { passive: true });
  check();
})();
