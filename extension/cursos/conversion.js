// Convierte, uno tras otro, los videos que podrían fallar en algunos celulares. Mientras tanto se puede seguir trabajando.
import { cambiarArchivo } from '../comun/almacen.js';
import { convertirVideo, revisarArchivo, prepararArchivo, origenDe } from '../comun/archivos.js';
import { cuantos } from '../comun/textos.js';
import { $, crear } from '../comun/dom.js';
import { S, recargar, decir } from './estado.js';
import { cambiarEnEditor, motivoDe } from './editor.js';

let marcha = null;           // { control, n, de, nombre }
const fallidos = new Map();  // id de archivo -> nombre y motivo; no se reintentan solos
const caja = $('conversion');

export const convirtiendo = () => !!marcha;
function pendientes() {
  const r = new Map();
  for (const c of S.cursos) for (const p of c.pasos) {
    const a = S.archivos.get(p.archivoId);
    if (a?.convertible && !fallidos.has(a.id) && !S.tareas.has(p.id)) r.set(a.id, a); // un archivo compartido se convierte una vez
  }
  return [...r.values()];
}
export function pintarConversion() {
  const n = pendientes().length, firma = marcha ? `va ${marcha.n} ${marcha.de}` : `${n} ${fallidos.size}`;
  if (caja.dataset.firma === firma) return;
  caja.dataset.firma = firma;
  caja.hidden = !marcha && !n && !fallidos.size;
  if (marcha) {
    marcha.barra = crear('progress', { max: 1, value: 0, 'aria-label': 'Avance de la conversión' });
    return caja.replaceChildren(crear('p', {}, crear('b', { textContent: `Convirtiendo ${marcha.n} de ${marcha.de}` }), crear('span', { className: 'chico corta', textContent: marcha.nombre })), marcha.barra,
      crear('div', { className: 'fila' }, crear('span', { className: 'chico crece', textContent: 'Puedes seguir usando la extensión.' }), crear('button', { textContent: 'Detener', onclick: () => marcha.control.abort() })));
  }
  const partes = [];
  if (n) partes.push(crear('p', { textContent: `${cuantos(n, 'video podría', 'videos podrían')} no verse en algunos celulares.` }), crear('button', { textContent: n === 1 ? 'Convertirlo' : `Convertir los ${n}`, onclick: () => convertirTodos() }));
  if (fallidos.size) partes.push(crear('p', { textContent: 'No se pudieron convertir:' }), crear('ul', { className: 'avisos chico' }, ...[...fallidos.values()].map((t) => crear('li', { textContent: t }))), crear('button', { textContent: 'Entendido', onclick: () => { fallidos.clear(); caja.hidden = true; } }));
  caja.replaceChildren(...partes);
}
/** `aparte`: videos que pesan demasiado para guardarlos antes de convertirlos: { cursoId, pasoId, file, video }. */
export async function convertirTodos(aparte = []) {
  if (marcha) return;
  const lista = [...pendientes().map((a) => ({ id: a.id, nombre: a.nombre, file: new File([a.blob], a.nombre), video: a.video, origen: a.origen ?? origenDe({ name: a.nombre, size: a.tamano }), esEl: (p) => p.archivoId === a.id })),
    ...aparte.map((x) => ({ id: x.pasoId, nombre: x.file.name, file: x.file, video: x.video, origen: origenDe(x.file), esEl: (p, c) => c.id === x.cursoId && p.id === x.pasoId && !p.archivoId }))];
  if (!lista.length) return;
  marcha = { control: new AbortController(), n: 0, de: lista.length };
  let hechos = 0;
  for (const v of lista) {
    Object.assign(marcha, { n: marcha.n + 1, nombre: v.nombre });
    pintarConversion();
    try {
      const listo = await convertirVideo(v.file, v.video, S.ajustes.limiteVideoMB, (x) => { marcha.barra.value = x; }, marcha.control.signal);
      const nuevo = await prepararArchivo(listo, await revisarArchivo(listo, S.ajustes.limiteVideoMB), v.origen);
      cambiarEnEditor(v.esEl, nuevo, await cambiarArchivo(v.esEl, nuevo));
      hechos++;
      await recargar();
    } catch (e) {
      if (marcha.control.signal.aborted) break;
      fallidos.set(v.id, `${v.nombre}: ${motivoDe(e)}`);
    }
  }
  marcha = null;
  pintarConversion();
  if (hechos) decir(`${cuantos(hechos, 'video convertido y guardado', 'videos convertidos y guardados')}.`);
}
