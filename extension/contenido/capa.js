// Lo que se ve sobre WhatsApp Web mientras se envía: el avance y el botón Detener. También evita que un clic
// cambie de chat a mitad del envío.
globalThis.ECW_CAPA = (() => {
  const ESTILO = `
    :host{position:fixed!important;inset:0;z-index:2147483646;cursor:progress;background:rgba(11,32,26,.16);animation:velo .2s ease-out}
    :host(.sale){pointer-events:none!important;opacity:0;transition:opacity .18s}
    .b{position:absolute;top:14px;left:50%;translate:-50% 0;display:flex;gap:14px;align-items:center;box-sizing:border-box;min-width:min(380px,92vw);max-width:92vw;padding:11px 12px 13px 14px;border-radius:16px;overflow:hidden;background:#0c3b30;color:#fff;font:14px/1.35 system-ui,"Segoe UI",sans-serif;box-shadow:0 10px 34px rgba(4,24,18,.42),inset 0 0 0 1px rgba(255,255,255,.09);cursor:default;animation:baja .32s cubic-bezier(.2,1.1,.3,1)}
    .t{flex:1;min-width:0}.t b{display:block;font-weight:650;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
    .t span{display:block;color:#b9d8cd;font-size:12.5px}
    svg{flex:none;width:34px;height:34px;rotate:-90deg}circle{fill:none;stroke-width:3.4;stroke:rgba(255,255,255,.17)}
    circle+circle{stroke:#ffc94d;stroke-linecap:round;stroke-dasharray:100;stroke-dashoffset:calc(100 - 100*var(--a,0));transition:stroke-dashoffset .5s ease}
    .g{animation:gira 1.1s linear infinite}
    i{position:absolute;left:0;bottom:0;height:3px;width:100%;transform-origin:left;background:#ffc94d;scale:0 1}
    i.va{animation:cuenta var(--ms) linear forwards}
    button{flex:none;font:600 14px system-ui,"Segoe UI",sans-serif;border:0;border-radius:10px;padding:9px 15px;background:#ffc94d;color:#2b2000;cursor:pointer;transition:filter .15s,scale .1s}
    button:hover{filter:brightness(1.07)}button:active{scale:.96}button:focus-visible{outline:3px solid #fff}
    @keyframes velo{from{opacity:0}}@keyframes baja{from{opacity:0;translate:-50% -22px}}@keyframes gira{to{rotate:270deg}}@keyframes cuenta{from{scale:1 1}to{scale:0 1}}
    @media(prefers-reduced-motion:reduce){:host,.b,.g{animation:none}circle+circle{transition:none}}`;
  let capa = null, partes = null;

  function crear(alDetener) {
    capa = document.createElement('div');
    capa.id = 'ecw-capa';
    const raiz = capa.attachShadow({ mode: 'closed' });
    raiz.innerHTML = `<style>${ESTILO}</style><div class="b" role="status">
      <svg viewBox="0 0 36 36" aria-hidden="true"><circle cx="18" cy="18" r="15.9"/><circle cx="18" cy="18" r="15.9" pathLength="100"/></svg>
      <div class="t"><b></b><span></span></div><button type="button">Detener</button><i></i></div>`;
    partes = Object.fromEntries(['svg', 'b', 'span', 'i'].map((s) => [s, raiz.querySelector(s === 'b' ? '.t b' : s)]));
    raiz.querySelector('button').addEventListener('click', alDetener);
    document.documentElement.append(capa);
  }

  return {
    /** avance: de 0 a 1, o null si no se sabe. cuenta: milisegundos que faltan para seguir. */
    pintar({ titulo, detalle = '', avance = null, cuenta = 0 }, alDetener) {
      if (!capa) crear(alDetener);
      if (partes.b.textContent !== titulo) partes.b.textContent = titulo;
      if (partes.span.textContent !== detalle) partes.span.textContent = detalle;
      partes.svg.style.setProperty('--a', avance ?? 0.25);
      partes.svg.classList.toggle('g', avance === null);
      partes.i.classList.toggle('va', cuenta > 0);
      partes.i.style.setProperty('--ms', `${cuenta}ms`);
    },
    quitar() {
      const vieja = capa;
      capa = partes = null;
      if (!vieja) return;
      vieja.removeAttribute('id');
      vieja.classList.add('sale'); // ya no recibe clics; solo se desvanece
      setTimeout(() => vieja.remove(), 200);
    },
  };
})();
