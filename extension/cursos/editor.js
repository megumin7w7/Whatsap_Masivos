// El curso abierto: sus datos, sus pasos y cómo se verá en el chat del cliente.
import * as A from '../comun/almacen.js';
import { revisarArchivo, convertirVideo, prepararArchivo, origenDe, ACEPTADOS } from '../comun/archivos.js';
import { VARIABLES, variablesDesconocidas, esNombreDeDato, claveDe, plano, completar, pesoLegible, duracionLegible } from '../comun/textos.js';
import { valoresDe, datosQueFaltan } from '../comun/pasos.js';
import { formatear } from '../comun/formato.js';
import { icono, ICONO_DE } from '../comun/iconos.js';
import { $, crear, botonIcono, listar, poner, conMovimiento, arrastrable } from '../comun/dom.js';
import { S, archivoDe, cursoDe, categorias, recargar, decir, preguntar } from './estado.js';
import { pedirDato, crearDato } from './datos.js';
import { pintarLista } from './lista.js';

const urls = new Map();   // vistas previas: id de archivo -> URL
const medios = new Set(); // videos y audios dibujados
const avisos = new Map(); // id de paso -> { error } o { pendiente: { file, r } }
const pasoTexto = (titulo) => ({ id: A.nuevoId(), tipo: 'texto', titulo, texto: '', activo: true });
const pasoArchivo = (titulo) => ({ id: A.nuevoId(), tipo: 'archivo', titulo, archivoId: null, como: 'auto', activo: true });
const pasoDe = (caja) => S.borrador.pasos.find((p) => p.id === caja.dataset.clave);

// ---- Abrir y cerrar ----
export async function permitirSalir() {
  if (!S.sucio && !S.tareas.size) return true;
  return (await preguntar('Tienes cambios sin guardar', 'Si sales ahora, se pierden.', [['quedarme', 'Seguir editando', 'principal'], ['perder', 'Descartar cambios', 'peligro']])) === 'perder';
}
function soltar() {
  for (const t of S.tareas.values()) t.control.abort();
  S.tareas.clear();
  S.nuevos.clear();
  avisos.clear();
  S.sucio = false;
}
export async function abrir(id, sinPreguntar = false) {
  if (id === S.borrador?.id && !sinPreguntar) return;
  if (!sinPreguntar && !(await permitirSalir())) return;
  soltar();
  const c = cursoDe(id), otro = c?.id !== S.borrador?.id;
  S.borrador = c ? structuredClone(c) : null;
  S.base = c?.modificado ?? null;
  pintarEditor(otro);
  pintarLista();
}
/** Vuelve a la versión guardada del curso abierto, sin preguntar. */
export const reabrir = () => abrir(S.base === null ? null : S.borrador?.id, true);
/** Si el curso abierto cambió por otro lado y aquí no hay nada a medio editar, muestra la versión nueva. */
export function sincronizar() {
  if (S.borrador && S.base !== null && !S.sucio && !S.tareas.size && cursoDe(S.borrador.id)?.modificado !== S.base) abrir(S.borrador.id, true);
}
export async function nuevo() {
  if (!(await permitirSalir())) return;
  soltar();
  decir('');
  S.elegidos = null;
  S.borrador = { id: A.nuevoId(), nombre: '', activo: true, pasos: [pasoTexto('Speech'), pasoArchivo('Brochure'), pasoArchivo('Video'), pasoTexto('Mensaje adicional')] };
  S.base = null;
  marcar();
  pintarEditor(true);
  pintarLista();
  $('nombre').focus();
}

// ---- Dibujar ----
function marcar() {
  S.sucio = true;
  pintarSucio();
  pintarPrevia();
}
function pintarSucio() {
  poner($('sucio'), S.tareas.size ? 'Espera a que termine la conversión.' : S.sucio ? 'Hay cambios sin guardar.' : 'Todo guardado.');
  $('guardar').disabled = !S.sucio || S.tareas.size > 0;
  $('descartar').disabled = !S.sucio;
  $('barra').classList.toggle('pendiente', S.sucio);
}
export function pintarEditor(otro = false) {
  const b = S.borrador, varios = !!S.elegidos;
  $('editor').hidden = $('previa').hidden = !b || varios;
  $('vacio').hidden = !!b || varios;
  $('varios').hidden = !varios;
  if (otro || !b) { $('pasos').replaceChildren(); $('previa').children[1].replaceChildren(); }
  if (!b) return soltarUrls();
  if (otro) for (const e of [$('editor'), $('previa')]) { e.classList.remove('entra'); void e.offsetWidth; e.classList.add('entra'); }
  $('nombre').value = b.nombre;
  $('activo').checked = b.activo;
  $('categoria').value = b.categoria ?? '';
  $('claves').value = (b.claves ?? []).join(', ');
  $('l-categorias').replaceChildren(...categorias().map((c) => crear('option', { value: c })));
  $('duplicar').disabled = $('eliminar').disabled = S.base === null;
  pintarDatos();
  pintarPasos();
  pintarSucio();
  pintarPrevia();
}
/** Los datos propios ({precio}, {inicio}…) de este curso. */
export function pintarDatos() {
  if (!S.borrador) return;
  const caja = $('datos'), datos = S.ajustes.datos;
  if (!caja.firstChild) caja.append(crear('p', { className: 'chico suave' }), crear('div', { className: 'campos' }), crear('button', { type: 'button', className: 'enlace', icono: 'mas', textContent: 'Agregar dato', onclick: agregarDato }));
  poner(caja.firstChild, datos.length ? 'Datos de este curso. En los textos se escriben entre llaves.' : '¿El precio o la fecha cambian seguido? Agrégalos como datos, escribe {precio} en el texto y cámbialos en un solo lugar.');
  listar(caja.children[1], datos, claveDe, (d) => {
    const campo = crear('input', { type: 'text', maxLength: 200, autocomplete: 'off', oninput: () => { S.borrador.datos = { ...S.borrador.datos, [claveDe(d)]: campo.value }; marcar(); pintarPasos(); } });
    return crear('label', {}, `{${d}}`, campo);
  }, (e, d) => { const v = S.borrador.datos?.[claveDe(d)] ?? '', campo = e.lastChild; if (campo.value !== v) campo.value = v; });
}
async function agregarDato() {
  const d = await pedirDato();
  if (d) enfocarDato(d);
}
const enfocarDato = (d) => { const e = $('datos').querySelector(`[data-clave="${CSS.escape(claveDe(d))}"] input`); e?.focus(); e?.scrollIntoView({ block: 'center', behavior: 'smooth' }); };

export function pintarPasos() {
  if (S.borrador) listar($('pasos'), S.borrador.pasos, (p) => p.id, nuevaTarjeta, ponerTarjeta);
}
function nuevaTarjeta(p) {
  const titulo = crear('input', { type: 'text', className: 'titulo', maxLength: 40, 'aria-label': 'Título del paso' }), tipo = crear('span', { className: 'tipo', 'aria-hidden': 'true' });
  const subir = botonIcono('arriba', 'Subir'), bajar = botonIcono('abajo', 'Bajar'), quitar = botonIcono('borrar', 'Quitar', { className: 'peligro' });
  const caja = crear('div', { className: 'paso' }, crear('div', { className: 'fila' }, crear('span', { className: 'asa', title: 'Arrastra para cambiar el orden', icono: 'mover' }), tipo, titulo, subir, bajar, quitar), crear('div', { className: 'det' }));
  titulo.oninput = () => { pasoDe(caja).titulo = titulo.value; marcar(); };
  const mover = (d) => conMovimiento($('pasos'), () => {
    const { pasos } = S.borrador, i = pasos.indexOf(pasoDe(caja));
    [pasos[i], pasos[i + d]] = [pasos[i + d], pasos[i]];
    marcar();
    pintarPasos();
  });
  subir.onclick = () => mover(-1);
  bajar.onclick = () => mover(1);
  quitar.onclick = () => quitarPaso(pasoDe(caja));
  if (p.tipo === 'texto') cuerpoTexto(caja);
  return caja;
}
function ponerTarjeta(caja, p) {
  const [, tipo, titulo, subir, bajar, quitar] = caja.firstChild.children, i = S.borrador.pasos.indexOf(p), clase = p.tipo === 'texto' ? 'texto' : ICONO_DE[archivoDe(p.archivoId)?.clase] ?? 'archivo';
  if (titulo.value !== p.titulo) titulo.value = p.titulo;
  if (tipo.dataset.de !== clase) { tipo.dataset.de = clase; tipo.replaceChildren(icono(clase)); }
  subir.disabled = !i;
  bajar.disabled = i === S.borrador.pasos.length - 1;
  for (const [b, r] of [[subir, 'Subir'], [bajar, 'Bajar'], [quitar, 'Quitar']]) b.setAttribute('aria-label', `${r} ${p.titulo}`);
  p.tipo === 'texto' ? ponerTexto(caja, p) : ponerArchivo(caja, p);
}
async function quitarPaso(p) {
  const lleno = p.tipo === 'texto' ? p.texto.trim() : p.archivoId;
  if (lleno && (await preguntar(`¿Quitar "${p.titulo}"?`, 'Se borra al guardar el curso.', [['no', 'Conservar', 'principal'], ['si', 'Quitar', 'peligro']])) !== 'si') return;
  S.tareas.get(p.id)?.control.abort();
  S.tareas.delete(p.id);
  conMovimiento($('pasos'), () => { S.borrador.pasos.splice(S.borrador.pasos.indexOf(p), 1); marcar(); pintarPasos(); });
}

// ---- Textos ----
const insertar = (area, texto) => { area.focus(); document.execCommand('insertText', false, texto); }; // así Ctrl+Z también lo deshace
/** Pone o quita *negrita*, _cursiva_ o ~tachado~ en lo seleccionado. WhatsApp no la pasa de un renglón a otro: va en cada uno. */
function envolver(area, marca) {
  let { selectionStart: a, selectionEnd: b, value: v } = area;
  while (a < b && /\s/.test(v[a])) a++;
  while (b > a && /\s/.test(v[b - 1])) b--;
  const lineas = v.slice(a, b).split('\n'), llenas = lineas.filter((l) => l.trim()), puesta = llenas.length && llenas.every((l) => l.length > 2 && l.startsWith(marca) && l.endsWith(marca));
  const nuevo = lineas.map((l) => (!l.trim() && lineas.length > 1 ? l : puesta ? l.slice(1, -1) : marca + l + marca)).join('\n');
  area.setSelectionRange(a, b);
  insertar(area, nuevo);
  if (a === b) area.setSelectionRange(a + 1, a + 1); else area.setSelectionRange(a, a + nuevo.length);
}
function cuerpoTexto(caja) {
  const area = crear('textarea', { rows: 5, maxLength: 20000, placeholder: 'Escribe el mensaje. Puedes usar emojis.' });
  const formato = [['*', 'N', 'Negrita (Ctrl + B)'], ['_', 'C', 'Cursiva (Ctrl + I)'], ['~', 'T', 'Tachado']].map(([marca, letra, rotulo]) => crear('button', { type: 'button', className: `forma ${letra}`, textContent: letra, title: rotulo, 'aria-label': rotulo, onclick: () => envolver(area, marca) }));
  area.oninput = () => { pasoDe(caja).texto = area.value; marcar(); revisarTexto(caja); };
  area.onkeydown = (ev) => {
    const marca = (ev.ctrlKey || ev.metaKey) && !ev.altKey && { b: '*', i: '_' }[ev.key.toLowerCase()];
    if (marca) { ev.preventDefault(); envolver(area, marca); }
  };
  caja.lastChild.append(area, crear('div', { className: 'nota', hidden: true }), crear('div', { className: 'vars' }, ...formato, crear('span', { className: 'chico suave', textContent: 'Insertar:' }), crear('span', { className: 'insertables' })));
}
function ponerTexto(caja, p) {
  const [area, , vars] = caja.lastChild.children, lista = [...Object.entries(VARIABLES), ...S.ajustes.datos.map((d) => [d, `Dato de cada curso: ${d}`])], firma = lista.map(([v]) => v).join();
  if (area.value !== p.texto) area.value = p.texto;
  area.setAttribute('aria-label', p.titulo);
  if (vars.dataset.firma !== firma) {
    vars.dataset.firma = firma;
    vars.lastChild.replaceChildren(...lista.map(([v, ayuda]) => crear('button', { type: 'button', textContent: `{${v}}`, title: ayuda, onclick: () => insertar(area, `{${v}}`) })));
  }
  revisarTexto(caja);
}
function revisarTexto(caja) {
  const nota = caja.lastChild.children[1], { texto } = pasoDe(caja), [rara] = variablesDesconocidas(texto, S.ajustes.datos), [falta] = datosQueFaltan(texto, valoresDe(S.borrador, 'x', S.ajustes), S.ajustes);
  const firma = `${rara ?? ''}|${falta ?? ''}`;
  if (nota.dataset.firma === firma) return;
  nota.dataset.firma = firma;
  nota.hidden = !rara && !falta;
  nota.className = `nota ${rara ? 'mal' : 'ojo'}`;
  if (rara) nota.replaceChildren(crear('p', { textContent: `{${rara}} no existe. ${esNombreDeDato(rara) ? 'Créalo para escribir uno distinto en cada curso, o' : 'Corrígelo, o'} usa una de las variables de abajo.` }), ...(esNombreDeDato(rara) ? [crear('button', { type: 'button', textContent: `Crear {${claveDe(rara)}}`, onclick: async () => enfocarDato(await crearDato(rara)) })] : []));
  else if (falta) nota.replaceChildren(crear('p', { textContent: `Este curso todavía no tiene {${falta}}.` }), crear('button', { type: 'button', textContent: 'Escribirlo', onclick: () => enfocarDato(falta) }));
}

// ---- Archivos ----
const describir = (a) => [a.nombre, pesoLegible(a.tamano), a.video && `${a.video.ancho}×${a.video.alto}`, a.video && duracionLegible(a.video.duracion)].filter(Boolean).join(', ');
const listaDe = (mensajes) => crear('ul', { className: 'avisos' }, ...mensajes.map((t) => crear('li', { textContent: t })));
/** Los archivos que ya no se muestran dejan de ocupar memoria. */
function soltarUrls() {
  // Un video que se quitó de la página sigue leyendo su archivo hasta que se le quita la dirección.
  for (const m of medios) if (!m.isConnected) { m.removeAttribute('src'); m.load(); medios.delete(m); }
  const enUso = new Set(S.borrador?.pasos.map((p) => p.archivoId));
  for (const [id, u] of urls) if (!enUso.has(id)) { URL.revokeObjectURL(u); urls.delete(id); }
}
const medio = (tag, props) => { const e = crear(tag, props); medios.add(e); return e; };
const urlDe = (a) => { if (!urls.has(a.id)) urls.set(a.id, URL.createObjectURL(a.blob)); return urls.get(a.id); };
const botonConvertir = (p, file, video, origen) => crear('button', { type: 'button', className: 'principal', textContent: 'Convertir para WhatsApp', onclick: () => convertir(p.id, file, video, origen) });

function ponerArchivo(caja, p) {
  const det = caja.lastChild, a = archivoDe(p.archivoId), tarea = S.tareas.get(p.id), aviso = avisos.get(p.id);
  // Se vuelve a dibujar solo si cambió algo: así un video no parpadea ni deja de reproducirse mientras se edita otra cosa.
  if (det.archivo === a && det.tarea === tarea && det.aviso === aviso && det.como === p.como) return;
  Object.assign(det, { archivo: a, tarea, aviso, como: p.como });

  const campo = crear('input', { type: 'file', accept: ACEPTADOS, hidden: true, onchange: () => campo.files[0] && recibir(p.id, campo.files[0]) });
  const boton = crear('button', { type: 'button', textContent: a ? 'Reemplazar archivo' : 'Elegir archivo', disabled: !!tarea, onclick: () => campo.click() });
  const zona = crear('div', { className: a ? 'zona llena' : 'zona' }, boton, campo, crear('span', { className: 'suave crece', textContent: a ? describir(a) : 'o arrástralo aquí. PDF, imagen, video o audio.' }));
  zona.ondragover = () => zona.classList.add('encima');
  zona.ondragleave = () => zona.classList.remove('encima');
  zona.ondrop = (ev) => { zona.classList.remove('encima'); if (!tarea && ev.dataTransfer.files[0]) recibir(p.id, ev.dataTransfer.files[0]); };

  if (tarea) {
    tarea.barra = crear('progress', { max: 1, value: tarea.avance, 'aria-label': 'Avance de la conversión' });
    return det.replaceChildren(zona, crear('div', { className: 'nota' }, crear('p', { textContent: 'Convirtiendo el video en esta PC. Deja esta pestaña abierta.' }), tarea.barra, crear('button', { type: 'button', textContent: 'Cancelar conversión', onclick: () => tarea.control.abort() })));
  }
  const partes = [zona];
  if (aviso?.revisando) partes.push(crear('p', { className: 'chico suave', textContent: 'Revisando el archivo…' }));
  if (aviso?.error) partes.push(crear('div', { className: 'nota mal', role: 'alert', textContent: aviso.error }));
  if (aviso?.pendiente) partes.push(crear('div', { className: 'nota ojo' }, listaDe(aviso.pendiente.r.mensajes), botonConvertir(p, aviso.pendiente.file, aviso.pendiente.r.video)));
  if (a) {
    if (a.mensajes?.length) partes.push(crear('div', { className: 'nota ojo' }, listaDe(a.mensajes), a.convertible && botonConvertir(p, new File([a.blob], a.nombre), a.video, a.origen ?? origenDe({ name: a.nombre, size: a.tamano }))));
    if (a.clase === 'video') partes.push(medio('video', { className: 'medio', src: urlDe(a), controls: true, preload: 'metadata' }));
    else if (a.clase === 'imagen') partes.push(crear('img', { className: 'medio', src: urlDe(a), alt: a.nombre }));
    else if (a.clase === 'audio') partes.push(medio('audio', { src: urlDe(a), controls: true }));
    else partes.push(crear('div', {}, crear('button', { type: 'button', icono: 'abrir', textContent: 'Abrir para revisar', onclick: () => window.open(urlDe(a)) })));
    if (a.clase !== 'documento') {
      const chk = crear('input', { type: 'checkbox', className: 'llave', checked: p.como === 'documento', onchange: () => { det.como = pasoDe(caja).como = chk.checked ? 'documento' : 'auto'; marcar(); } });
      partes.push(crear('label', { className: 'chk' }, chk, 'Enviar como documento'));
    }
  }
  det.replaceChildren(...partes);
}

async function recibir(id, file, origen) {
  const deCurso = S.borrador, paso = () => (S.borrador === deCurso ? deCurso.pasos.find((p) => p.id === id) : null);
  const decirEn = (aviso) => { aviso ? avisos.set(id, aviso) : avisos.delete(id); pintarPasos(); };
  // En los archivos chicos la revisión es inmediata: mostrarla solo si demora evita un parpadeo.
  const demora = setTimeout(() => paso() && decirEn({ revisando: true }), 400);
  const r = await revisarArchivo(file, S.ajustes.limiteVideoMB);
  clearTimeout(demora);
  if (!paso()) return;
  if (r.nivel === 'error') return decirEn(r.convertible ? { pendiente: { file, r } } : { error: `${file.name}: ${r.mensajes[0]}` });
  let a;
  try { a = await prepararArchivo(file, r, origen); } catch (e) { return paso() && decirEn({ error: `${file.name}: ${e.message}` }); }
  if (!paso()) return;
  S.nuevos.set(a.id, a);
  Object.assign(paso(), { archivoId: a.id, como: r.como });
  marcar();
  decirEn(null);
}
async function convertir(id, file, video, origen = origenDe(file)) {
  const deCurso = S.borrador, tarea = { control: new AbortController(), avance: 0 }, sigue = () => S.borrador === deCurso && deCurso.pasos.some((p) => p.id === id);
  const previo = avisos.get(id);
  S.tareas.set(id, tarea);
  pintarPasos();
  pintarSucio();
  try {
    const listo = await convertirVideo(file, video, S.ajustes.limiteVideoMB, (v) => { tarea.avance = v; if (tarea.barra) tarea.barra.value = v; }, tarea.control.signal);
    if (S.tareas.get(id) === tarea) S.tareas.delete(id);
    if (sigue()) await recibir(id, listo, origen);
  } catch (e) {
    if (S.tareas.get(id) === tarea) S.tareas.delete(id);
    if (sigue() && e?.name !== 'AbortError') avisos.set(id, { ...previo, error: motivoDe(e) });
  }
  if (S.borrador === deCurso) { pintarPasos(); pintarSucio(); }
}
/** Los errores previstos ya vienen explicados; los demás van a la consola y la persona recibe una salida. */
export function motivoDe(e) {
  if (/^(El video|Este Chrome|No se logró)/.test(e?.message)) return e.message;
  console.error(e);
  return 'La conversión falló. Conviértelo a MP4 (H.264) con HandBrake, que es gratis, y vuelve a subirlo.';
}
/** Un video del curso abierto se convirtió por su cuenta: se cambia también en la copia que se está editando. */
export function cambiarEnEditor(esEl, archivo, cambios) {
  const b = S.borrador, c = cambios.get(b?.id);
  if (!c) return;
  for (const p of b.pasos) if (esEl(p, b)) Object.assign(p, { archivoId: archivo.id, como: 'auto' });
  if (S.base === c.antes) S.base = c.despues;
  pintarPasos();
  pintarPrevia();
}

// ---- Vista previa ----
let cuadro = 0;
function pintarPrevia() {
  cuadro ||= requestAnimationFrame(() => {
    cuadro = 0;
    const b = S.borrador, caja = $('previa').children[1];
    if (!b) return;
    const valores = valoresDe(b, 'Rosa', S.ajustes), hora = new Date().toLocaleTimeString('es-PE', { hour: 'numeric', minute: '2-digit' });
    const mensajes = b.pasos.filter((p) => p.activo).map((p) => ({ p, a: archivoDe(p.archivoId), texto: p.tipo === 'texto' ? completar(p.texto, valores) : '' })).filter((m) => m.texto || m.a);
    caja.classList.toggle('sola', !mensajes.length);
    listar(caja, mensajes, ({ p, a }) => `${p.id} ${a?.id ?? ''} ${p.como ?? ''}`, nuevaBurbuja, (e, { texto }) => {
      if (texto && e.dataset.texto !== texto) { e.dataset.texto = texto; e.firstChild.replaceChildren(formatear(texto)); }
      poner(e.lastChild, hora);
    });
    soltarUrls();
  });
}
function nuevaBurbuja({ p, a }) {
  const hora = crear('time');
  if (!a) return crear('div', { className: 'burbuja' }, crear('span'), hora);
  if (a.clase === 'documento' || p.como === 'documento') return crear('div', { className: 'burbuja doc' }, icono('archivo'), crear('span', { className: 'crece' }, crear('b', { className: 'corta', textContent: a.nombre }), crear('span', { className: 'chico', textContent: `${a.nombre.split('.').pop().toUpperCase()}, ${pesoLegible(a.tamano)}` })), hora);
  if (a.clase === 'audio') return crear('div', { className: 'burbuja doc' }, icono('audio'), crear('span', { className: 'crece corta', textContent: a.nombre }), hora);
  const vista = a.clase === 'imagen' ? crear('img', { src: urlDe(a), alt: '' }) : medio('video', { src: `${urlDe(a)}#t=0.1`, preload: 'metadata', muted: true, tabIndex: -1 });
  return crear('div', { className: `burbuja medio ${a.clase}` }, vista, hora);
}

// ---- Guardar, duplicar y eliminar ----
export async function guardar(forzar = false) {
  const b = S.borrador, nombre = b.nombre.trim(), mal = (t) => { decir(t, 'mal'); $('nombre').focus(); };
  if (!nombre) return mal('Ponle un nombre al curso para guardarlo.');
  if (S.cursos.some((c) => c.id !== b.id && c.nombre.trim().toLowerCase() === nombre.toLowerCase())) return mal(`Ya existe un curso llamado "${nombre}". Usa otro nombre.`);
  const categoria = (b.categoria ?? '').trim();
  const limpio = {
    ...b, nombre,
    categoria: categorias().find((c) => plano(c) === plano(categoria)) ?? categoria, // "ofimatica" y "Ofimática" son la misma
    claves: [...new Set((b.claves ?? []).map((c) => c.trim()).filter(Boolean))],
    datos: Object.fromEntries(Object.entries(b.datos ?? {}).map(([k, v]) => [k, v.trim()]).filter(([, v]) => v)),
    pasos: b.pasos.map((p) => ({ ...p, titulo: p.titulo.trim() || (p.tipo === 'texto' ? 'Texto' : 'Archivo') })),
  };
  const enUso = new Set(limpio.pasos.map((p) => p.archivoId));
  $('guardar').disabled = true;
  try {
    S.base = (await A.guardarCurso(limpio, [...S.nuevos.values()].filter((a) => enUso.has(a.id)), { base: S.base, forzar })).modificado;
    S.sucio = false;
    await recargar();
    await abrir(limpio.id, true);
    decir(`"${nombre}" quedó guardado.`);
  } catch (e) {
    pintarSucio();
    if (!(e instanceof A.ConflictoError)) return decir(e.message || 'No se pudo guardar.', 'mal');
    if ((await preguntar('Este curso cambió en otra pestaña', 'Si guardas, se reemplaza esa otra versión.', [['no', 'No guardar', 'principal'], ['si', 'Guardar la mía', 'peligro']])) === 'si') return guardar(true);
  }
}
async function duplicar() {
  if (!(await permitirSalir())) return;
  const c = structuredClone(cursoDe(S.borrador.id));
  let nombre = `${c.nombre} (copia)`, n = 2;
  while (S.cursos.some((x) => x.nombre === nombre)) nombre = `${c.nombre} (copia ${n++})`;
  const { id, orden, creado, modificado, ...resto } = c, copia = { ...resto, id: A.nuevoId(), nombre, pasos: c.pasos.map((p) => ({ ...p, id: A.nuevoId() })) };
  await A.guardarCurso(copia);
  await recargar();
  await abrir(copia.id, true);
  $('nombre').select();
  decir('Curso duplicado. Cambia lo que sea distinto y guarda.');
}
async function eliminar() {
  const { id, nombre } = cursoDe(S.borrador.id);
  if ((await preguntar(`¿Eliminar "${nombre}"?`, 'Se borran sus textos y archivos de este Chrome.', [['no', 'Conservar', 'principal'], ['si', 'Eliminar curso', 'peligro']])) !== 'si') return;
  const quitado = await A.eliminarCursos([id]);
  await recargar();
  await abrir(null, true);
  decir(`"${nombre}" se eliminó.`, '', { accion: 'Deshacer', alHacer: () => restaurar(quitado) });
}
/** Devuelve a su sitio los cursos eliminados, con sus archivos. */
export async function restaurar({ cursos, archivos }) {
  try { await A.guardarVarios(cursos, archivos); } catch { return decir('Ya no se pudo recuperar. Usa tu último respaldo.', 'mal'); }
  await recargar();
  if (cursos.length === 1 && !S.elegidos && !S.sucio) await abrir(cursos[0].id, true);
  decir(cursos.length === 1 ? `"${cursos[0].nombre}" volvió a tu lista.` : `Volvieron ${cursos.length} cursos a tu lista.`);
}

export function iniciarEditor() {
  $('nombre').oninput = () => { S.borrador.nombre = $('nombre').value; marcar(); };
  $('activo').onchange = () => { S.borrador.activo = $('activo').checked; marcar(); };
  $('categoria').oninput = () => { S.borrador.categoria = $('categoria').value; marcar(); };
  $('claves').oninput = () => { S.borrador.claves = $('claves').value.split(/[,;\n]/); marcar(); };
  const agregar = (p) => {
    S.borrador.pasos.push(p);
    marcar();
    pintarPasos();
    $('pasos').lastChild.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
  };
  $('mas-texto').onclick = () => { agregar(pasoTexto('Texto')); $('pasos').lastChild.querySelector('textarea').focus({ preventScroll: true }); };
  $('mas-archivo').onclick = () => agregar(pasoArchivo('Archivo'));
  $('editor').onsubmit = (ev) => { ev.preventDefault(); if (!$('guardar').disabled) guardar(); };
  $('descartar').onclick = async () => { if (await permitirSalir()) { decir(''); await reabrir(); } };
  $('duplicar').onclick = duplicar;
  $('eliminar').onclick = eliminar;
  arrastrable($('pasos'), (claves) => { S.borrador.pasos = claves.map((k) => S.borrador.pasos.find((p) => p.id === k)); marcar(); pintarPasos(); });
}
