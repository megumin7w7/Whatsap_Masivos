// Lo mínimo para dibujar las pantallas sin volver a crear lo que no cambió.
import { icono } from './iconos.js';
import { plano } from './textos.js';

export const $ = (id) => document.getElementById(id);

/** Crea un elemento. Las propiedades con guion (aria-label, data-x) van como atributos; `icono` agrega un dibujo al inicio. */
export function crear(tag, props = {}, ...hijos) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (v === undefined || v === null) continue;
    if (k === 'icono') e.append(icono(v));
    else if (k.includes('-') || k === 'role') e.setAttribute(k, v);
    else if (k === 'textContent' && props.icono) e.append(v);
    else e[k] = v;
  }
  e.append(...hijos.filter((h) => h !== null && h !== undefined && h !== false));
  return e;
}
/** Botón que solo muestra un dibujo; `rotulo` es lo que lee el lector de pantalla y lo que aparece al pasar el mouse. */
export const botonIcono = (dibujo, rotulo, props = {}) => crear('button', { type: 'button', icono: dibujo, title: rotulo, 'aria-label': rotulo, ...props, className: `solo ${props.className ?? ''}`.trim() });

/**
 * Deja en `caja` un elemento por dato, en ese orden. Los que ya estaban se reutilizan: así no se pierden el foco, un clic
 * a medias ni las animaciones.
 */
export function listar(caja, datos, clave, nuevo, poner = () => {}) {
  const antes = new Map([...caja.children].map((e) => [e.dataset.clave, e]));
  let cursor = caja.firstElementChild;
  for (const d of datos) {
    const k = String(clave(d));
    let e = antes.get(k);
    if (!e) { e = nuevo(d); e.dataset.clave = k; }
    antes.delete(k);
    poner(e, d);
    if (e === cursor) cursor = cursor.nextElementSibling;
    else caja.insertBefore(e, cursor);
  }
  for (const e of antes.values()) e.remove();
}
/** Aplica `cambiar` y anima a los hijos de `caja` desde donde estaban hasta su nuevo sitio. */
export function conMovimiento(caja, cambiar) {
  const antes = new Map([...caja.children].map((e) => [e, e.getBoundingClientRect().top]));
  cambiar();
  if (matchMedia('(prefers-reduced-motion: reduce)').matches) return;
  for (const e of caja.children) {
    const d = antes.get(e) - e.getBoundingClientRect().top;
    if (d) e.animate([{ translate: `0 ${d}px` }, { translate: '0 0' }], { duration: 260, easing: 'cubic-bezier(.2,.8,.2,1)' });
  }
}
/**
 * Permite ordenar los hijos de `caja` arrastrando su asa (`.asa`). Al soltar llama a `alSoltar(claves)` con el orden nuevo.
 * Los botones de subir y bajar hacen lo mismo con el teclado.
 */
export function arrastrable(caja, alSoltar) {
  let llevado = null, inicio = '';
  const orden = () => [...caja.children].map((e) => e.dataset.clave);
  caja.addEventListener('pointerdown', (ev) => {
    const asa = ev.target.closest('.asa');
    if (!asa || ev.button) return;
    llevado = [...caja.children].find((e) => e.contains(asa));
    inicio = orden().join();
    llevado.classList.add('llevado');
    caja.setPointerCapture(ev.pointerId);
    ev.preventDefault();
  });
  caja.addEventListener('pointermove', (ev) => {
    if (!llevado) return;
    const otro = [...caja.children].find((e) => { const r = e.getBoundingClientRect(); return e !== llevado && ev.clientY > r.top && ev.clientY < r.bottom; });
    if (!otro) return;
    // Solo cambia de sitio al pasar la mitad del otro: si no, dos de distinto alto se intercambiarían sin parar.
    const r = otro.getBoundingClientRect(), baja = !!(llevado.compareDocumentPosition(otro) & Node.DOCUMENT_POSITION_FOLLOWING);
    if (baja ? ev.clientY > r.bottom - Math.min(r.height, llevado.offsetHeight) / 2 : ev.clientY < r.top + Math.min(r.height, llevado.offsetHeight) / 2) conMovimiento(caja, () => (baja ? otro.after(llevado) : otro.before(llevado)));
  });
  const soltar = () => {
    if (!llevado) return;
    llevado.classList.remove('llevado');
    llevado = null;
    if (orden().join() !== inicio) alSoltar(orden());
  };
  caja.addEventListener('pointerup', soltar);
  caja.addEventListener('pointercancel', soltar);
}
/** Cambia el texto solo si es otro. */
export const poner = (e, texto) => { if (e.textContent !== texto) e.textContent = texto; };

// ---- Fichas de color ----
const tono = (t) => { let h = 7; for (const c of plano(t)) h = (h * 31 + c.codePointAt(0)) % 360; return h; };
export function iniciales(nombre) {
  const p = (nombre ?? '').match(/[\p{L}\p{N}][\p{L}\p{N}+#]*/gu)?.filter((x) => !/^(de|del|la|el|los|las|y|en|para|con|a)$/i.test(x)) ?? [];
  if (!p.length || /^\d+$/.test(p[0])) return '';
  return p.length > 1 ? (p[0][0] + p[1][0]).toLocaleUpperCase('es') : p[0].slice(0, 2);
}
export function ponerFicha(e, nombre, dibujo = 'persona') {
  if (e.dataset.de === nombre) return e;
  e.dataset.de = nombre;
  e.style.setProperty('--tono', tono(nombre));
  const letras = iniciales(nombre);
  e.replaceChildren(letras || icono(dibujo));
  return e;
}
export const ficha = (nombre, dibujo) => ponerFicha(crear('span', { className: 'ficha', 'aria-hidden': 'true' }), nombre, dibujo);

// ---- Aviso breve ----
let reloj = 0;
export const callar = () => $('toast')?.classList.remove('ver');
export function avisar(texto, { tipo = '', accion = null, alHacer = null, ms = 4500 } = {}) {
  let caja = $('toast');
  if (!caja) document.body.append(caja = crear('div', { id: 'toast', role: 'status' }));
  clearTimeout(reloj);
  const nota = crear('span', { textContent: texto });
  caja.className = tipo;
  caja.replaceChildren(nota, ...(accion ? [crear('button', { type: 'button', textContent: accion, onclick: () => { callar(); alHacer(); } })] : []));
  void caja.offsetWidth; // vuelve a animar aunque ya hubiera uno
  caja.classList.add('ver');
  reloj = setTimeout(callar, accion ? Math.max(ms, 8000) : ms);
}
