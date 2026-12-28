// La lista de cursos: buscar, filtrar por categoría, ordenar y elegir varios para cambiarlos a la vez.
import { reordenar, eliminarCursos } from '../comun/almacen.js';
import { $, crear, botonIcono, listar, poner, ponerFicha, ficha, conMovimiento, arrastrable } from '../comun/dom.js';
import { plano, cuantos } from '../comun/textos.js';
import { porCompletar } from '../comun/pasos.js';
import { icono } from '../comun/iconos.js';
import { S, cursoDe, categorias, recargar, preguntar, decir, cambiarVarios } from './estado.js';
import { abrir, reabrir, nuevo, permitirSalir, pintarEditor, restaurar } from './editor.js';
import { guardarCopia, elegirCopia } from './copias.js';
import { elegirCarpeta } from './carpeta.js';
import { abrirReemplazo } from './reemplazar.js';

let categoria = '', ultimo = null; // ultimo: el último curso marcado, para marcar un tramo con Mayús

function vistos() {
  const partes = plano($('buscar').value).split(/\s+/).filter(Boolean);
  return S.cursos.filter((c) => {
    const donde = plano([c.nombre, c.categoria, ...(c.claves ?? [])].join(' '));
    return (!categoria || c.categoria === categoria) && partes.every((p) => donde.includes(p));
  });
}

export function pintarLista() {
  const cats = categorias();
  if (!cats.includes(categoria)) categoria = '';
  $('categorias').hidden = !cats.length;
  listar($('categorias'), ['', ...cats], (c) => c, (c) => crear('button', { className: 'chip', textContent: c || 'Todos', onclick: () => { categoria = c; pintarLista(); } }), (e, c) => e.setAttribute('aria-pressed', c === categoria));
  $('buscar').parentElement.hidden = S.cursos.length < 6;

  const lista = vistos(), ordenable = !S.elegidos && !categoria && !$('buscar').value.trim();
  $('lista').classList.toggle('ordenable', ordenable);
  $('lista').classList.toggle('eligiendo', !!S.elegidos);
  listar($('lista'), lista, (c) => c.id, nuevaFila, ponerFila);
  const n = S.elegidos?.size ?? 0;
  poner($('cuenta').firstChild, S.elegidos ? cuantos(n, 'elegido', 'elegidos') : lista.length < S.cursos.length ? `${lista.length} de ${cuantos(S.cursos.length, 'curso', 'cursos')}` : cuantos(lista.length, 'curso', 'cursos'));
  $('cuenta').hidden = S.cursos.length < 2;
  poner($('elegir'), S.elegidos ? 'Terminar' : 'Elegir varios');
  $('todos').hidden = !S.elegidos;
  poner($('todos'), lista.length && lista.every((c) => S.elegidos?.has(c.id)) ? 'Ninguno' : 'Todos');
  pintarVacio();
  if (S.elegidos) pintarVarios();
}
function nuevaFila(c) {
  const boton = crear('button', { className: 'c' }, crear('span', { className: 'crece' }, crear('span', { className: 'corta nombre' }), crear('span', { className: 'chico suave corta' })), ficha('', 'curso'), crear('span', { className: 'marca', 'aria-hidden': 'true' }, icono('visto')));
  const mover = (d) => async () => {
    const ids = S.cursos.map((x) => x.id), i = ids.indexOf(c.id);
    [ids[i], ids[i + d]] = [ids[i + d], ids[i]];
    await ordenar(ids);
  };
  return crear('li', {}, crear('span', { className: 'asa', title: 'Arrastra para cambiar el orden', icono: 'mover' }), boton, botonIcono('arriba', 'Subir', { onclick: mover(-1) }), botonIcono('abajo', 'Bajar', { onclick: mover(1) }));
}
function ponerFila(li, c) {
  const [, boton, subir, bajar] = li.children, [centro, f] = boton.children, i = S.cursos.indexOf(c), falta = porCompletar(c, S.ajustes);
  poner(centro.firstChild, c.nombre);
  poner(centro.lastChild, !c.activo ? 'Oculto en el panel' : falta || 'Completo');
  centro.lastChild.classList.toggle('ojo', c.activo && !!falta);
  ponerFicha(f, c.nombre, 'curso');
  li.classList.toggle('oculto', !c.activo);
  if (S.elegidos) { boton.setAttribute('aria-pressed', S.elegidos.has(c.id)); boton.removeAttribute('aria-current'); }
  else { boton.setAttribute('aria-current', String(c.id === S.borrador?.id)); boton.removeAttribute('aria-pressed'); }
  subir.disabled = !i;
  bajar.disabled = i === S.cursos.length - 1;
  for (const [b, r] of [[subir, 'Subir'], [bajar, 'Bajar']]) { b.title = `${r} ${c.nombre}`; b.setAttribute('aria-label', b.title); }
}
async function ordenar(ids) {
  await reordenar(ids);
  const antes = S.cursos;
  S.cursos = ids.map(cursoDe).filter(Boolean);
  if (S.cursos.length !== antes.length) S.cursos = antes;
  conMovimiento($('lista'), pintarLista);
  await recargar();
}

// ---- Cuando no hay un curso abierto ----
function pintarVacio() {
  const caja = $('vacio');
  if (caja.hidden) return;
  if (!S.cursos.length) {
    if (caja.dataset.firma === 'nada') return;
    caja.dataset.firma = 'nada';
    const ejemplo = [['Excel Avanzado', 'speech.txt, brochure.pdf, video.mp4'], ['Python', 'speech.docx, brochure.pdf, mensaje adicional.txt']];
    return caja.replaceChildren(crear('h2', { textContent: 'Agrega tu primer curso' }),
      crear('p', { className: 'suave', textContent: 'Cada curso guarda su speech, brochure, video y mensaje adicional. Se cargan una sola vez.' }),
      crear('div', { className: 'zona grande' }, icono('carpeta'), crear('div', { className: 'crece' }, crear('b', { textContent: 'Carga todos de una vez' }), crear('p', { className: 'suave', textContent: 'Arrastra aquí la carpeta donde los tienes, con una carpeta por curso.' }),
        crear('ul', { className: 'arbol' }, ...ejemplo.map(([n, d]) => crear('li', {}, icono('carpeta'), crear('b', { textContent: n }), crear('span', { className: 'suave', textContent: d }))))),
        crear('button', { className: 'principal', textContent: 'Elegir carpeta', onclick: elegirCarpeta })),
      crear('div', { className: 'fila' }, crear('button', { icono: 'mas', textContent: 'Agregar uno a mano', onclick: nuevo }), crear('button', { icono: 'subir', textContent: 'Traer un respaldo de otra PC', onclick: elegirCopia })));
  }
  const pendientes = S.cursos.map((c) => [c, porCompletar(c, S.ajustes)]).filter(([c, falta]) => c.activo && falta), firma = JSON.stringify(pendientes.map(([c, f]) => [c.id, c.nombre, f]));
  if (caja.dataset.firma === firma) return;
  caja.dataset.firma = firma;
  caja.replaceChildren(crear('h2', { textContent: 'Elige un curso para editarlo' }),
    crear('p', { className: 'suave', textContent: 'O arrastra aquí una carpeta para agregar varios o actualizar los que cambiaron.' }),
    ...(pendientes.length ? [crear('div', { className: 'tarjeta' }, crear('h3', { textContent: `Por completar: ${cuantos(pendientes.length, 'curso', 'cursos')}` }), crear('ul', { className: 'pendientes' }, ...pendientes.map(([c, falta]) => crear('li', {}, crear('button', { className: 'enlace', textContent: c.nombre, onclick: () => abrir(c.id) }), crear('span', { className: 'chico ojo', textContent: falta })))))]
      : [crear('p', { className: 'nota bien', textContent: 'Todos los cursos que muestras en el panel están completos.' })]));
}

// ---- Varios cursos a la vez ----
export async function elegirVarios(si) {
  if (si && !(await permitirSalir())) return;
  await reabrir();
  S.elegidos = si ? new Set() : null;
  ultimo = null;
  pintarEditor();
  pintarLista();
}
function marcar(id, tramo) {
  const ids = vistos().map((c) => c.id), poner = !S.elegidos.has(id), desde = ids.indexOf(ultimo), hasta = ids.indexOf(id);
  for (const x of tramo && desde >= 0 ? ids.slice(Math.min(desde, hasta), Math.max(desde, hasta) + 1) : [id]) poner ? S.elegidos.add(x) : S.elegidos.delete(x);
  ultimo = id;
  pintarLista();
}
const elegidos = () => S.cursos.filter((c) => S.elegidos?.has(c.id));
function pintarVarios() {
  const lista = elegidos(), n = lista.length, caja = $('varios'), son = cuantos(n, 'curso', 'cursos');
  if (!caja.firstChild) {
    const cat = crear('input', { type: 'text', id: 'v-categoria', maxLength: 40, placeholder: 'Ejemplo: Ofimática', 'aria-label': 'Categoría' });
    cat.setAttribute('list', 'l-categorias');
    const accion = (dibujo, titulo, detalle, fn, mas = {}) => crear('li', { className: 'fila' }, icono(dibujo), crear('div', { className: 'crece' }, crear('b', { textContent: titulo }), crear('p', { className: 'chico suave', textContent: detalle })), ...(mas.antes ? [mas.antes] : []), crear('button', { textContent: mas.rotulo, className: mas.clase ?? '', onclick: fn }));
    caja.append(crear('h2'), crear('p', { className: 'suave' }), crear('ul', { className: 'acciones' },
      accion('ver', 'Mostrar en el panel', 'Aparecen en la lista para enviarlos.', () => ponerActivo(true), { rotulo: 'Mostrar' }),
      accion('ocultar', 'Ocultar del panel', 'Siguen guardados, pero no aparecen para enviar.', () => ponerActivo(false), { rotulo: 'Ocultar' }),
      accion('etiqueta', 'Categoría', 'Déjala vacía para quitarla.', () => ponerCategoria(cat), { rotulo: 'Poner', antes: cat }),
      accion('reemplazar', 'Cambiar un texto', 'Por ejemplo, la fecha de inicio en todos.', () => abrirReemplazo(elegidos()), { rotulo: 'Cambiar' }),
      accion('guardar', 'Guardar en un ZIP', 'Para pasárselos a otra persona. Se abren con "Cargar respaldo".', () => guardarCopia(elegidos().map((c) => c.id)), { rotulo: 'Guardar' }),
      accion('borrar', 'Eliminar', 'Se borran sus textos y archivos de este Chrome.', eliminarElegidos, { rotulo: 'Eliminar', clase: 'peligro' })));
  }
  poner(caja.children[0], n ? `${son} ${n === 1 ? 'elegido' : 'elegidos'}` : 'Elige cursos en la lista');
  poner(caja.children[1], n ? `${lista.slice(0, 5).map((c) => c.nombre).join(', ')}${n > 5 ? ` y ${n - 5} más` : ''}` : 'Con Mayús marcas desde el último hasta el que toques.');
  for (const e of caja.querySelectorAll('button, input')) e.disabled = !n;
}
async function ponerActivo(activo) {
  const lista = elegidos();
  await cambiarVarios(lista.map((c) => ({ ...c, activo })), `${cuantos(lista.length, 'curso', 'cursos')} ${activo ? 'a la vista' : 'fuera'} en el panel.`);
}
async function ponerCategoria(campo) {
  const lista = elegidos(), escrita = campo.value.trim(), cat = categorias().find((c) => plano(c) === plano(escrita)) ?? escrita;
  await cambiarVarios(lista.map((c) => ({ ...c, categoria: cat })), cat ? `${cuantos(lista.length, 'curso', 'cursos')} en "${cat}".` : 'Se quitó la categoría.');
  campo.value = '';
}
async function eliminarElegidos() {
  const lista = elegidos(), n = lista.length;
  if ((await preguntar(`¿Eliminar ${cuantos(n, 'curso', 'cursos')}?`, `Se borran los textos y archivos de ${lista.slice(0, 6).map((c) => c.nombre).join(', ')}${n > 6 ? ` y ${n - 6} más` : ''}.`, [['no', 'Conservar', 'principal'], ['si', `Eliminar ${cuantos(n, 'curso', 'cursos')}`, 'peligro']])) !== 'si') return;
  const quitado = await eliminarCursos(lista.map((c) => c.id));
  await recargar();
  await elegirVarios(false);
  decir(`Se ${n === 1 ? 'eliminó 1 curso' : `eliminaron ${n} cursos`}.`, '', { accion: 'Deshacer', alHacer: () => restaurar(quitado) });
}

export function iniciarLista() {
  $('nuevo').onclick = nuevo;
  $('buscar').oninput = pintarLista;
  $('elegir').onclick = () => elegirVarios(!S.elegidos);
  $('todos').onclick = () => { const ids = vistos().map((c) => c.id), todos = ids.every((id) => S.elegidos.has(id)); for (const id of ids) todos ? S.elegidos.delete(id) : S.elegidos.add(id); pintarLista(); };
  $('lista').addEventListener('click', (ev) => {
    const id = ev.target.closest('.c')?.parentElement.dataset.clave;
    if (id) S.elegidos ? marcar(id, ev.shiftKey) : abrir(id);
  });
  arrastrable($('lista'), ordenar);
}
