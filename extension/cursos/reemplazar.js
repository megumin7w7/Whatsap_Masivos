// Cambiar una palabra o una frase en los textos de muchos cursos, viendo antes cómo queda cada uno.
import { $, crear } from '../comun/dom.js';
import { cuantos } from '../comun/textos.js';
import { S, decir, cambiarVarios } from './estado.js';
import { permitirSalir, reabrir } from './editor.js';

let donde = [], cambios = [], fuera = new Set(); // fuera: los que la persona desmarcó
const ALFA = /[\p{L}\p{N}]/u;

/** Busca palabras completas, sin distinguir mayúsculas: "250" no toca "1250" y "enero" también encuentra "Enero". */
function patron(q) {
  const t = q.replace(/[.*+?^${}()|[\]\\]/g, '\\$&').replace(/\s+/g, '\\s+');
  return new RegExp(`${ALFA.test(q[0]) ? '(?<![\\p{L}\\p{N}])' : ''}${t}${ALFA.test(q.at(-1)) ? '(?![\\p{L}\\p{N}])' : ''}`, 'giu');
}
/** Conserva la mayúscula: si "Enero" pasa a "febrero", queda "Febrero". */
function segun(hallado, q, por) {
  if (q !== q.toLocaleLowerCase('es') || !por) return por;
  if (hallado.length > 1 && hallado === hallado.toLocaleUpperCase('es') && hallado !== hallado.toLocaleLowerCase('es')) return por.toLocaleUpperCase('es');
  return hallado[0] !== hallado[0].toLocaleLowerCase('es') ? por[0].toLocaleUpperCase('es') + por.slice(1) : por;
}
function buscar(q, por) {
  const re = patron(q), r = [];
  const mirar = (curso, titulo, clave, texto, poner) => {
    const hallados = [...texto.matchAll(re)];
    if (hallados.length) r.push({ id: `${curso.id} ${clave}`, curso, titulo, texto, hallados, nuevo: texto.replace(re, (m) => segun(m, q, por)), poner });
  };
  for (const c of donde) {
    for (const p of c.pasos) if (p.tipo === 'texto') mirar(c, p.titulo, p.id, p.texto, (x, t) => { x.pasos = x.pasos.map((y) => (y.id === p.id ? { ...y, texto: t } : y)); });
    for (const d of Object.keys(c.datos ?? {})) mirar(c, `Dato {${d}}`, d, c.datos[d], (x, t) => { x.datos = { ...x.datos, [d]: t }; });
  }
  return r;
}
function muestra({ texto, hallados: [m, ...mas] }, q, por) {
  const a = Math.max(0, m.index - 42), z = m.index + m[0].length, plana = (t) => t.replace(/\s+/g, ' ');
  return crear('p', { className: 'suave' }, `${a ? '…' : ''}${plana(texto.slice(a, m.index))}`, crear('del', { textContent: m[0] }), ...(por ? [' ', crear('ins', { textContent: segun(m[0], q, por) })] : []), `${plana(texto.slice(z, z + 42))}${texto.length > z + 42 ? '…' : ''}`, mas.length ? crear('b', { textContent: ` y ${mas.length} más` }) : '');
}
function pintar() {
  const q = $('r-buscar').value.trim(), por = $('r-por').value.trim();
  cambios = q ? buscar(q, por) : [];
  $('r-lista').replaceChildren(...cambios.map((c) => crear('li', {}, crear('label', { className: 'fila' },
    crear('input', { type: 'checkbox', checked: !fuera.has(c.id), onchange: (ev) => { ev.target.checked ? fuera.delete(c.id) : fuera.add(c.id); pintarBoton(); } }),
    crear('span', { className: 'crece' }, crear('span', { className: 'fila' }, crear('b', { textContent: c.curso.nombre }), crear('span', { className: 'chico suave', textContent: c.titulo })), muestra(c, q, por))))));
  const n = new Set(cambios.map((c) => c.curso.id)).size, en = donde.length < S.cursos.length ? `${cuantos(donde.length, 'curso elegido', 'cursos elegidos')}` : 'todos los cursos';
  $('r-estado').textContent = !q ? `Se busca en ${en}, en los textos y en los datos.` : cambios.length ? `Aparece en ${cuantos(n, 'curso', 'cursos')}.` : `No aparece en ${en}. Se buscan palabras completas.`;
  pintarBoton();
}
function pintarBoton() {
  const n = cambios.filter((c) => !fuera.has(c.id)).length, por = $('r-por').value.trim();
  $('r-cambiar').disabled = !n || por === $('r-buscar').value.trim();
  $('r-cambiar').textContent = !n ? 'Cambiar' : `${por ? 'Cambiar' : 'Quitar'} en ${cuantos(n, 'texto', 'textos')}`;
}
export async function abrirReemplazo(cursos = S.cursos) {
  if (!S.elegidos) { if (!(await permitirSalir())) return; await reabrir(); }
  if (!cursos.length) return decir('Agrega primero un curso.');
  donde = cursos;
  fuera = new Set();
  $('r-buscar').value = $('r-por').value = '';
  pintar();
  $('d-textos').showModal();
}
async function cambiar() {
  const listos = new Map();
  for (const c of cambios) if (!fuera.has(c.id)) { if (!listos.has(c.curso.id)) listos.set(c.curso.id, { ...c.curso }); c.poner(listos.get(c.curso.id), c.nuevo); }
  $('d-textos').close();
  try { await cambiarVarios([...listos.values()], `Se cambió en ${cuantos(listos.size, 'curso', 'cursos')}.`); } catch (e) { decir(e.message, 'mal'); }
}
export function iniciarReemplazo() {
  $('r-buscar').oninput = () => { fuera.clear(); pintar(); };
  $('r-por').oninput = pintar;
  $('r-cerrar').onclick = () => $('d-textos').close();
  $('d-textos').firstElementChild.onsubmit = (ev) => { ev.preventDefault(); if (!$('r-cambiar').disabled) cambiar(); };
}
