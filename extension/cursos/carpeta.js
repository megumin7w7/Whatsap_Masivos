// Cargar una carpeta con cursos. Todo se revisa y se muestra antes de guardar; si un curso ya existe, solo cambia lo distinto.
import { guardarVarios, nuevoId } from '../comun/almacen.js';
import { agrupar, esTexto, leerTexto } from '../comun/carpeta.js';
import { revisarArchivo, prepararArchivo } from '../comun/archivos.js';
import { plano, pesoLegible, cuantos } from '../comun/textos.js';
import { icono } from '../comun/iconos.js';
import { $, crear, poner } from '../comun/dom.js';
import { S, recargar, decir } from './estado.js';
import { permitirSalir, reabrir } from './editor.js';
import { convertirTodos } from './conversion.js';

const TOPE = 3000, MB = 1024 * 1024;
const PLANTILLA = [['speech', 'Speech'], ['documento', 'Brochure'], ['video', 'Video'], ['cierre', 'Mensaje adicional']];
const dialogo = $('d-carpeta'), [titulo, detalle, cuerpo, pie] = dialogo.firstElementChild.children;
let turno = 0; // cambia al cerrar el diálogo, para que lo que seguía leyendo se detenga

export const elegirCarpeta = () => $('f-carpeta').click();

// ---- Leer lo que se soltó en la página ----
/** @returns {Promise<{ruta: string, file: File}[]>} */
export async function leerSoltado(entradas) {
  const salida = [], carpetas = entradas.filter((e) => e.isDirectory).length;
  const recorrer = async (e, ruta) => {
    if (salida.length > TOPE) return;
    if (e.isFile) return void salida.push({ ruta: ruta + e.name, file: await new Promise((ok, mal) => e.file(ok, mal)) });
    const lector = e.createReader();
    for (;;) {
      const tanda = await new Promise((ok, mal) => lector.readEntries(ok, mal)); // entrega de a 100
      if (!tanda.length) break;
      for (const x of tanda) await recorrer(x, `${ruta}${e.name}/`);
    }
  };
  // Si se arrastran varias carpetas juntas, cada una es un curso: se tratan como si estuvieran dentro de otra.
  for (const e of entradas) await recorrer(e, carpetas > 1 ? 'Cursos/' : '');
  return salida;
}

// ---- Revisar ----
export async function cargarCarpeta(archivos) {
  if (!(await permitirSalir())) return;
  await reabrir();
  if (archivos.length > TOPE) return decir(`Esa carpeta tiene más de ${TOPE} archivos. Elige la que solo contiene tus cursos.`, 'mal');
  const { cursos, ignorados } = agrupar(archivos);
  if (!cursos.length) return decir('No encontré brochures, videos ni textos en esa carpeta.', 'mal');
  const mio = ++turno, total = cursos.reduce((s, c) => s + c.piezas.length, 0), barra = crear('progress', { max: total, value: 0 });
  poner(titulo, 'Revisando la carpeta');
  poner(detalle, `${cuantos(cursos.length, 'curso', 'cursos')} y ${cuantos(total, 'archivo', 'archivos')}. Nada sale de tu PC.`);
  cuerpo.replaceChildren(barra);
  pie.replaceChildren(crear('button', { textContent: 'Cancelar', onclick: () => dialogo.close() }));
  if (!dialogo.open) dialogo.showModal();
  for (const c of cursos) {
    c.usar = true;
    for (const p of c.piezas) {
      await revisar(p);
      if (mio !== turno) return;
      barra.value++;
    }
    await comparar(c);
    if (mio !== turno) return;
  }
  mostrar(cursos, ignorados);
}
async function revisar(p) {
  if (!esTexto(p.papel)) {
    p.r = await revisarArchivo(p.file, S.ajustes.limiteVideoMB);
    if (p.r.nivel === 'error' && !p.r.convertible) p.error = p.r.mensajes[0];
    return;
  }
  try {
    p.texto = await leerTexto(p.file);
    p.error = !p.texto ? 'El archivo no tiene texto.' : p.texto.length > 20000 ? 'Es demasiado largo para un mensaje.' : '';
  } catch (e) { p.error = e.message; }
}
const mismo = (a, b) => plano(a) === plano(b);

/** Busca si el curso ya existe, qué paso le toca a cada archivo y si trae algo distinto. */
async function comparar(c) {
  c.actual = S.cursos.find((x) => mismo(x.nombre, c.nombre)) ?? null;
  const pasos = c.actual ? repartir(c.actual, c.piezas.filter((p) => !p.error)) : new Map();
  for (const p of c.piezas) {
    p.paso = pasos.get(p) ?? null;
    p.igual = !p.error && !!p.paso && (esTexto(p.papel) ? p.paso.texto === p.texto : await esElMismo(p.file, S.archivos.get(p.paso.archivoId)));
  }
}
function papelDeTexto(curso, p) {
  const textos = curso.pasos.filter((x) => x.tipo === 'texto');
  if (/adicional|cierre|final|despedida|seguimiento/.test(plano(p.titulo))) return 'cierre';
  return p === textos[0] ? 'speech' : p === textos.at(-1) ? 'cierre' : '';
}
function repartir(curso, piezas) {
  const libres = new Set(curso.pasos), r = new Map();
  // Primero los que se llaman igual; después, por lo que ya contiene cada paso.
  for (const cumple of [
    (x, p) => (p.tipo === 'texto') === esTexto(x.papel) && mismo(p.titulo, x.titulo),
    (x, p) => (p.tipo === 'texto' ? papelDeTexto(curso, p) : S.archivos.get(p.archivoId)?.clase) === x.papel,
  ]) for (const x of piezas) {
    const p = !r.has(x) && [...libres].find((y) => cumple(x, y));
    if (p) { libres.delete(p); r.set(x, p); }
  }
  return r;
}
async function esElMismo(file, a) {
  if (!a) return false;
  const o = a.origen;
  if (o && o.nombre === file.name && o.tamano === file.size && o.fecha === file.lastModified) return true;
  if (a.tamano !== file.size) return false;
  for (let i = 0; i < file.size; i += 4 * MB) {
    const [x, y] = await Promise.all([file, a.blob].map(async (b) => new Uint8Array(await b.slice(i, i + 4 * MB).arrayBuffer())));
    if (x.some((v, j) => v !== y[j])) return false;
  }
  return true;
}

// ---- Mostrar lo que se va a guardar ----
const sirven = (c) => c.piezas.filter((p) => !p.error && !p.igual);
const porConvertir = (cursos) => cursos.filter((c) => c.usar).flatMap(sirven).filter((p) => p.r?.convertible);
function mostrar(cursos, ignorados) {
  const convertir = crear('input', { type: 'checkbox', className: 'llave', checked: true }), guardar = crear('button', { className: 'principal' }), linea = crear('label', { className: 'chk' }, convertir, crear('span'));
  const resumen = () => {
    const usados = cursos.filter((c) => c.usar && sirven(c).length), nuevos = usados.filter((c) => !c.actual).length, viejos = usados.length - nuevos, videos = porConvertir(cursos).length;
    guardar.disabled = !usados.length || usados.some((c) => !c.nombre.trim());
    poner(guardar, !usados.length ? 'Nada que guardar' : [nuevos && `Agregar ${cuantos(nuevos, 'curso', 'cursos')}`, viejos && `${nuevos ? 'actualizar' : 'Actualizar'} ${cuantos(viejos, 'curso', 'cursos')}`].filter(Boolean).join(' y '));
    linea.hidden = !videos;
    poner(linea.lastChild, `Convertir ${cuantos(videos, 'video', 'videos')} para que se ${videos === 1 ? 'vea' : 'vean'} en todos los celulares`);
  };
  poner(titulo, `Encontré ${cuantos(cursos.length, 'curso', 'cursos')}`);
  poner(detalle, 'Revisa los nombres y quita la marca a lo que no quieras cargar. Todavía no se guardó nada.');
  cuerpo.replaceChildren(crear('ul', { className: 'hallados' }, ...cursos.map((c) => fila(c, resumen))),
    ...(ignorados.length ? [crear('details', { className: 'nota' }, crear('summary', { textContent: `${cuantos(ignorados.length, 'archivo no se usará', 'archivos no se usarán')}` }), crear('ul', { className: 'avisos' }, ...ignorados.slice(0, 60).map((x) => crear('li', { textContent: `${x.nombre}: ${x.motivo}` }))))] : []));
  pie.replaceChildren(guardar, crear('button', { textContent: 'Cancelar', onclick: () => dialogo.close() }), linea);
  guardar.onclick = () => guardarTodo(cursos, convertir.checked);
  resumen();
}
function fila(c, alCambiar) {
  const marca = crear('input', { type: 'checkbox', checked: c.usar, 'aria-label': `Cargar ${c.nombre}`, onchange: () => { c.usar = marca.checked; pintar(); alCambiar(); } });
  const nombre = crear('input', { type: 'text', value: c.nombre, maxLength: 80, 'aria-label': 'Nombre del curso', oninput: async () => { c.nombre = nombre.value; await comparar(c); pintar(); alCambiar(); } });
  const estado = crear('span', { className: 'chico etiqueta' }), piezas = crear('ul', { className: 'piezas' }), li = crear('li', {}, crear('div', { className: 'fila' }, marca, nombre, estado), piezas);
  const pintar = () => {
    const faltan = c.actual ? [] : PLANTILLA.filter(([papel]) => !c.piezas.some((p) => p.papel === papel)).map(([, t]) => t);
    li.classList.toggle('apagado', !c.usar);
    poner(estado, !c.actual ? 'Nuevo' : sirven(c).length ? 'Ya lo tienes: se actualiza' : 'Ya lo tienes, sin cambios');
    estado.classList.toggle('bien', !c.actual);
    piezas.replaceChildren(...c.piezas.map(pieza), ...(faltan.length ? [crear('li', { className: 'suave' }, `No trae ${faltan.join(', ').toLocaleLowerCase('es')}. Lo puedes agregar después.`)] : []));
  };
  pintar();
  return li;
}
function pieza(p) {
  const dibujo = p.error ? 'alerta' : esTexto(p.papel) ? 'texto' : { documento: 'archivo' }[p.papel] ?? p.papel, corto = p.texto?.replace(/\s+/g, ' ') ?? '';
  const nota = p.error || (p.igual ? 'igual al que tienes' : [p.paso ? (esTexto(p.papel) ? p.paso.texto.trim() && 'reemplaza al que tienes' : p.paso.archivoId && `reemplaza a ${S.archivos.get(p.paso.archivoId)?.nombre ?? 'el que tienes'}`) : '', p.r?.convertible && 'conviene convertirlo'].filter(Boolean).join(', '));
  return crear('li', { className: p.error ? 'mal' : p.igual ? 'suave' : '', title: esTexto(p.papel) ? p.texto ?? '' : p.r?.mensajes.join(' ') ?? '' }, icono(dibujo),
    crear('b', { textContent: p.titulo }), crear('span', { className: 'corta', textContent: esTexto(p.papel) && !p.error ? `“${corto.slice(0, 70)}${corto.length > 70 ? '…' : ''}”` : `${p.file.name}, ${pesoLegible(p.file.size)}` }), nota ? crear('span', { className: 'chico nota-pieza', textContent: nota }) : '');
}

// ---- Guardar ----
async function guardarTodo(cursos, convertir) {
  const lista = cursos.filter((c) => c.usar && sirven(c).length), repetido = lista.find((c, i) => lista.some((x, j) => j < i && mismo(x.nombre, c.nombre)));
  if (repetido) return decir(`Hay dos cursos llamados "${repetido.nombre}". Cambia uno de los nombres.`, 'mal');
  const barra = crear('progress', { max: lista.length, value: 0 }), aparte = [], nuevos = lista.filter((c) => !c.actual).length;
  cuerpo.replaceChildren(barra);
  pie.replaceChildren();
  let error = '';
  for (const c of lista) {
    poner(titulo, `Guardando ${c.nombre}`);
    poner(detalle, `${barra.value + 1} de ${lista.length}. No cierres esta pestaña.`);
    // Uno por uno: si algo falla a la mitad, los anteriores ya quedaron guardados.
    try { aparte.push(...(await guardarUno(c))); } catch (e) { error = `${c.nombre}: ${e.message}`; break; }
    barra.value++;
  }
  dialogo.close();
  await recargar();
  const hechos = barra.value, viejos = lista.length - nuevos;
  if (error) return decir(`Se guardaron ${hechos} de ${lista.length} cursos. ${error}`, 'mal');
  decir([nuevos && `Se agregaron ${cuantos(nuevos, 'curso', 'cursos')}.`, viejos && `Se ${viejos === 1 ? 'actualizó' : 'actualizaron'} ${cuantos(viejos, 'curso', 'cursos')}.`].filter(Boolean).join(' '));
  if (convertir) convertirTodos(aparte);
}
/** Devuelve los videos que pesan demasiado para guardarlos sin convertir. */
async function guardarUno(c) {
  const curso = c.actual ? structuredClone(c.actual) : { id: nuevoId(), nombre: c.nombre.trim(), categoria: c.categoria, activo: true, pasos: PLANTILLA.map(([papel, t]) => vacio(papel, t)) };
  const archivos = [], aparte = [], propios = c.actual ? new Map(c.piezas.map((p) => [p, curso.pasos.find((x) => x.id === p.paso?.id)])) : repartir(curso, sirven(c));
  for (const p of sirven(c)) {
    let paso = propios.get(p);
    if (!paso) agregar(curso, paso = vacio(p.papel, p.titulo), p.papel);
    if (esTexto(p.papel)) paso.texto = p.texto;
    else if (p.r.nivel === 'error') aparte.push({ cursoId: curso.id, pasoId: paso.id, file: p.file, video: p.r.video });
    else {
      const a = await prepararArchivo(p.file, p.r).catch((e) => { throw new Error(`${p.file.name}: ${e.message}`); });
      archivos.push(a);
      Object.assign(paso, { archivoId: a.id, como: p.r.como });
    }
  }
  await guardarVarios([curso], archivos);
  return aparte;
}
const vacio = (papel, t) => ({ id: nuevoId(), titulo: t, activo: true, ...(esTexto(papel) ? { tipo: 'texto', texto: '' } : { tipo: 'archivo', archivoId: null, como: 'auto' }) });
function agregar(curso, paso, papel) {
  // El mensaje adicional se queda al final.
  const ultimo = curso.pasos.at(-1), antes = papel !== 'cierre' && ultimo?.tipo === 'texto' && papelDeTexto(curso, ultimo) === 'cierre';
  if (papel === 'speech') curso.pasos.unshift(paso);
  else curso.pasos.splice(antes ? -1 : curso.pasos.length, 0, paso);
}

dialogo.addEventListener('close', () => { turno++; });
dialogo.addEventListener('cancel', (ev) => { if (!pie.firstChild) ev.preventDefault(); }); // mientras guarda no se cierra con Esc
$('f-carpeta').onchange = async () => {
  const lista = [...$('f-carpeta').files].map((file) => ({ ruta: file.webkitRelativePath, file }));
  $('f-carpeta').value = '';
  if (lista.length) await cargarCarpeta(lista);
};
