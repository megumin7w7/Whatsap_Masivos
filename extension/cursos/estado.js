// Lo que comparten las partes de la pantalla de cursos.
import * as A from '../comun/almacen.js';
import { $, crear, avisar, callar } from '../comun/dom.js';

export const S = {
  cursos: [], archivos: new Map(), ajustes: A.AJUSTES_BASE,
  borrador: null,    // copia editable del curso abierto
  base: null,        // fecha de la versión guardada de la que partió
  nuevos: new Map(), // archivos cargados y todavía no guardados
  sucio: false,
  tareas: new Map(), // conversiones del curso abierto: id de paso -> { control, avance }
  elegidos: null,    // Set con los cursos marcados mientras se eligen varios
};
export const archivoDe = (id) => S.nuevos.get(id) ?? S.archivos.get(id);
export const cursoDe = (id) => S.cursos.find((c) => c.id === id);
export const categorias = () => [...new Set(S.cursos.map((c) => c.categoria).filter(Boolean))].sort((a, b) => a.localeCompare(b, 'es'));

const pintores = [];
/** `fn` se llama cada vez que cambian los datos guardados. */
export const alRecargar = (fn) => pintores.push(fn);
export async function recargar() {
  [S.cursos, S.archivos, S.ajustes] = await Promise.all([A.listarCursos(), A.listarArchivos(), A.leerAjustes()]);
  for (const id of S.elegidos ?? []) if (!cursoDe(id)) S.elegidos.delete(id);
  for (const f of pintores) f();
}

export function decir(texto, tipo = '', mas = {}) {
  if (texto) avisar(texto, { tipo, ms: tipo === 'mal' ? 9000 : 4500, ...mas });
  else callar();
}
export function preguntar(titulo, texto, opciones) {
  const d = $('d-pregunta');
  d.querySelector('h2').textContent = titulo;
  d.querySelector('p').textContent = texto;
  $('d-botones').replaceChildren(...opciones.map(([value, textContent, className = '']) => crear('button', { value, textContent, className })));
  return abrirDialogo(d);
}
/** Muestra el diálogo y espera a que se cierre. Devuelve el valor del botón elegido, o '' si se cerró con Esc. */
export function abrirDialogo(d) {
  d.returnValue = '';
  d.showModal();
  return new Promise((r) => d.addEventListener('close', () => r(d.returnValue), { once: true }));
}
/** Guarda cambios en varios cursos a la vez y ofrece deshacerlos. */
export async function cambiarVarios(cambiados, mensaje) {
  const previos = cambiados.map((c) => cursoDe(c.id));
  await A.guardarVarios(cambiados);
  await recargar();
  decir(mensaje, '', { accion: 'Deshacer', alHacer: async () => { await A.guardarVarios(previos); await recargar(); decir('Los cursos quedaron como estaban.'); } });
}
