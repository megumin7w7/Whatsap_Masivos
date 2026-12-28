import * as A from '../comun/almacen.js';
import { revisarArchivo, convertirVideo, limpiarNombre, ACEPTADOS } from '../comun/archivos.js';
import { VARIABLES, variablesDesconocidas, pesoLegible, duracionLegible } from '../comun/textos.js';
import { exportar, leerRespaldo, importar } from '../comun/respaldo.js';

const $ = (id) => document.getElementById(id);
const crear = (tag, props = {}, ...hijos) => { const e = Object.assign(document.createElement(tag), props); e.append(...hijos); return e; };

let cursos = [], archivos = new Map(), ajustes = {};
let borrador = null;      // copia editable del curso
let base = null;          // versión guardada de la que partió
let nuevos = new Map();   // archivos cargados y todavía no guardados
let sucio = false;
const urls = new Map();   // vistas previas
const tareas = new Map(); // conversiones en curso: id de paso -> {control, avance}

const pasoTexto = (titulo) => ({ id: A.nuevoId(), tipo: 'texto', titulo, texto: '', activo: true });
const pasoArchivo = (titulo) => ({ id: A.nuevoId(), tipo: 'archivo', titulo, archivoId: null, como: 'auto', activo: true });
const archivoDe = (id) => nuevos.get(id) ?? archivos.get(id);

function decir(texto, tipo = '') {
  $('mensaje').hidden = !texto;
  $('mensaje').className = 'nota ' + tipo;
  $('mensaje').textContent = texto;
  if (tipo === 'mal') $('mensaje').scrollIntoView({ block: 'nearest' });
}
function preguntar(titulo, texto, opciones) {
  const d = $('d-pregunta');
  d.querySelector('h2').textContent = titulo;
  d.querySelector('p').textContent = texto;
  $('d-botones').replaceChildren(...opciones.map(([valor, rotulo, clase = '']) => crear('button', { value: valor, textContent: rotulo, className: clase })));
  d.returnValue = '';
  d.showModal();
  return new Promise((r) => d.addEventListener('close', () => r(d.returnValue), { once: true }));
}
const marcar = () => { sucio = true; pintarSucio(); };
function pintarSucio() {
  $('sucio').textContent = tareas.size ? 'Espera a que termine la conversión.' : sucio ? 'Hay cambios sin guardar.' : 'Todo guardado.';
  $('guardar').disabled = !sucio || tareas.size > 0;
  $('descartar').disabled = !sucio;
}

// ---- Lista ----
function pintarLista() {
  const plano = (s) => s.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase();
  const q = plano($('buscar').value.trim());
  const vistos = cursos.filter((c) => plano(c.nombre).includes(q));
  $('lista').replaceChildren(...vistos.map((c) => {
    const faltan = c.pasos.filter((p) => p.activo && (p.tipo === 'texto' ? !p.texto.trim() : !p.archivoId)).map((p) => p.titulo);
    const b = crear('button', { className: 'c' }, crear('span', { className: 'corta', textContent: c.nombre }),
      crear('span', { className: 'chico suave corta', textContent: !c.activo ? 'Oculto en el panel' : faltan.length ? `Falta: ${faltan.join(', ')}` : 'Completo' }));
    b.setAttribute('aria-current', String(c.id === borrador?.id));
    b.onclick = () => abrir(c.id);
    const li = crear('li', {}, b);
    if (!q) for (const [flecha, paso, rotulo] of [['↑', -1, 'Subir'], ['↓', 1, 'Bajar']]) {
      const m = crear('button', { className: 'm', textContent: flecha, title: `${rotulo} ${c.nombre}`, disabled: !cursos[cursos.indexOf(c) + paso] });
      m.setAttribute('aria-label', m.title);
      m.onclick = async () => {
        const ids = cursos.map((x) => x.id), i = ids.indexOf(c.id);
        [ids[i], ids[i + paso]] = [ids[i + paso], ids[i]];
        await A.reordenar(ids); await recargar();
      };
      li.append(m);
    }
    return li;
  }));
  $('buscar').hidden = cursos.length < 6;
}

// ---- Editor ----
async function permitirSalir() {
  if (!sucio && !tareas.size) return true;
  const r = await preguntar('Tienes cambios sin guardar', 'Si sales ahora, se pierden.', [['quedarme', 'Seguir editando', 'principal'], ['perder', 'Descartar cambios', 'peligro']]);
  return r === 'perder';
}
function soltar() {
  for (const t of tareas.values()) t.control.abort();
  tareas.clear();
  for (const u of urls.values()) URL.revokeObjectURL(u);
  urls.clear(); nuevos.clear(); sucio = false;
}
async function abrir(id, sinPreguntar = false) {
  if (id === borrador?.id && !sinPreguntar) return;
  if (!sinPreguntar && !(await permitirSalir())) return;
  soltar();
  const c = cursos.find((x) => x.id === id);
  borrador = c ? structuredClone(c) : null;
  base = c?.modificado ?? null;
  pintarEditor(); pintarLista();
}
async function nuevo() {
  if (!(await permitirSalir())) return;
  soltar(); decir('');
  borrador = { id: A.nuevoId(), nombre: '', activo: true, pasos: [pasoTexto('Speech'), pasoArchivo('Brochure'), pasoArchivo('Video'), pasoTexto('Mensaje adicional')] };
  base = null;
  marcar(); pintarEditor(); pintarLista();
  $('nombre').focus();
}

function pintarEditor() {
  $('editor').hidden = !borrador;
  $('vacio').hidden = !!borrador;
  if (!borrador) {
    $('vacio').querySelector('h2').textContent = cursos.length ? 'Elige un curso para editarlo' : 'Agrega tu primer curso';
    $('vacio').querySelector('p').textContent = cursos.length ? 'También puedes agregar uno nuevo.' : 'Cada curso guarda su speech, brochure, video y mensaje adicional. Si ya tienes un respaldo de otra PC, cárgalo arriba.';
    return;
  }
  $('nombre').value = borrador.nombre;
  $('activo').checked = borrador.activo;
  $('duplicar').disabled = $('eliminar').disabled = base === null;
  pintarPasos(); pintarSucio();
}
function pintarPasos() { $('pasos').replaceChildren(...borrador.pasos.map(tarjeta)); }

function tarjeta(p, i) {
  const caja = crear('div', { className: 'paso' });
  caja.dataset.paso = p.id;
  const titulo = crear('input', { type: 'text', className: 'titulo', value: p.titulo, maxLength: 40 });
  titulo.setAttribute('aria-label', 'Título del paso');
  titulo.oninput = () => { p.titulo = titulo.value; marcar(); };
  const mover = (d, r) => {
    const b = crear('button', { type: 'button', textContent: d < 0 ? '↑' : '↓', title: r, disabled: !borrador.pasos[i + d] });
    b.setAttribute('aria-label', `${r} ${p.titulo}`);
    b.onclick = () => { [borrador.pasos[i], borrador.pasos[i + d]] = [borrador.pasos[i + d], borrador.pasos[i]]; marcar(); pintarPasos(); };
    return b;
  };
  const quitar = crear('button', { type: 'button', textContent: 'Quitar', className: 'peligro' });
  quitar.onclick = async () => {
    const lleno = p.tipo === 'texto' ? p.texto.trim() : p.archivoId;
    if (lleno && (await preguntar(`¿Quitar "${p.titulo}"?`, 'Se borra al guardar el curso.', [['no', 'Conservar', 'principal'], ['si', 'Quitar', 'peligro']])) !== 'si') return;
    tareas.get(p.id)?.control.abort(); tareas.delete(p.id);
    borrador.pasos.splice(borrador.pasos.indexOf(p), 1); marcar(); pintarPasos();
  };
  caja.append(crear('div', { className: 'fila' }, titulo, mover(-1, 'Subir'), mover(1, 'Bajar'), quitar));
  p.tipo === 'texto' ? cuerpoTexto(caja, p) : cuerpoArchivo(caja, p);
  return caja;
}

function cuerpoTexto(caja, p) {
  const area = crear('textarea', { value: p.texto, rows: 5, maxLength: 20000, placeholder: 'Escribe el mensaje. Puedes usar *negrita*, _cursiva_ y emojis.' });
  area.setAttribute('aria-label', p.titulo);
  const error = crear('div', { className: 'nota mal', hidden: true });
  const revisar = () => {
    const r = variablesDesconocidas(area.value);
    error.hidden = !r.length;
    error.textContent = r.length ? `{${r[0]}} no existe. Usa una de las variables de abajo.` : '';
  };
  area.oninput = () => { p.texto = area.value; marcar(); revisar(); };
  const vars = crear('div', { className: 'vars' }, crear('span', { className: 'chico suave', textContent: 'Insertar:' }), ...Object.entries(VARIABLES).map(([v, ayuda]) => {
    const b = crear('button', { type: 'button', textContent: `{${v}}`, title: ayuda });
    b.onclick = () => { area.setRangeText(`{${v}}`, area.selectionStart, area.selectionEnd, 'end'); area.focus(); area.oninput(); };
    return b;
  }));
  revisar();
  caja.append(area, error, vars);
}

function cuerpoArchivo(caja, p) {
  const a = p.archivoId && archivoDe(p.archivoId), tarea = tareas.get(p.id);
  const elegir = crear('input', { type: 'file', accept: ACEPTADOS, hidden: true });
  elegir.onchange = () => elegir.files[0] && recibir(p, elegir.files[0]);
  const boton = crear('button', { type: 'button', textContent: a ? 'Reemplazar archivo' : 'Elegir archivo', disabled: !!tarea });
  boton.onclick = () => elegir.click();
  const zona = crear('div', { className: 'zona' }, boton, elegir, crear('span', { className: 'suave crece', textContent: a ? describir(a) : 'o arrástralo aquí. PDF, imagen, video o audio.' }));
  zona.ondragover = (e) => { e.preventDefault(); zona.classList.add('encima'); };
  zona.ondragleave = () => zona.classList.remove('encima');
  zona.ondrop = (e) => { e.preventDefault(); zona.classList.remove('encima'); if (!tarea && e.dataTransfer.files[0]) recibir(p, e.dataTransfer.files[0]); };
  caja.append(zona);

  if (tarea) {
    const barra = crear('progress', { max: 1, value: tarea.avance });
    barra.setAttribute('aria-label', 'Avance de la conversión');
    const parar = crear('button', { type: 'button', textContent: 'Cancelar conversión' });
    parar.onclick = () => tarea.control.abort();
    tarea.barra = barra;
    caja.append(crear('div', { className: 'nota' }, crear('p', { textContent: 'Convirtiendo el video en esta PC. Deja esta pestaña abierta.' }), barra, parar));
    return;
  }
  if (p.error) caja.append(crear('div', { className: 'nota mal', role: 'alert', textContent: p.error }));
  if (p.pendiente) caja.append(crear('div', { className: 'nota ojo' }, listaAvisos(p.pendiente.r.mensajes), botonConvertir(p, p.pendiente.file, p.pendiente.r.video)));
  if (!a) return;

  if (a.mensajes?.length) caja.append(crear('div', { className: 'nota ojo' }, listaAvisos(a.mensajes), ...(a.convertible ? [botonConvertir(p, new File([a.blob], a.nombre), a.video)] : [])));
  if (!urls.has(a.id)) urls.set(a.id, URL.createObjectURL(a.blob));
  const url = urls.get(a.id);
  if (a.clase === 'video') caja.append(crear('video', { className: 'previa', src: url, controls: true, preload: 'metadata' }));
  else if (a.clase === 'imagen') caja.append(crear('img', { className: 'previa', src: url, alt: a.nombre }));
  else if (a.clase === 'audio') caja.append(crear('audio', { src: url, controls: true }));
  if (a.clase !== 'documento') {
    const chk = crear('input', { type: 'checkbox', checked: p.como === 'documento' });
    chk.onchange = () => { p.como = chk.checked ? 'documento' : 'auto'; marcar(); };
    caja.append(crear('label', { className: 'fila' }, chk, 'Enviar como documento'));
  } else {
    const ver = crear('button', { type: 'button', textContent: 'Abrir para revisar' });
    ver.onclick = () => window.open(url);
    caja.append(crear('div', {}, ver));
  }
}
const listaAvisos = (m) => crear('ul', { className: 'avisos' }, ...m.map((t) => crear('li', { textContent: t })));
const describir = (a) => [a.nombre, pesoLegible(a.tamano), a.video && `${a.video.ancho}×${a.video.alto}`, a.video && duracionLegible(a.video.duracion)].filter(Boolean).join(', ');
function botonConvertir(p, file, video) {
  const b = crear('button', { type: 'button', className: 'principal', textContent: 'Convertir para WhatsApp' });
  b.style.marginTop = '8px';
  b.onclick = () => convertir(p, file, video);
  return b;
}

async function recibir(p, file) {
  const deCurso = borrador;
  p.error = null; p.pendiente = null;
  const r = await revisarArchivo(file, ajustes.limiteVideoMB);
  if (borrador !== deCurso) return;
  if (r.nivel === 'error') {
    if (r.convertible) p.pendiente = { file, r }; else p.error = `${file.name}: ${r.mensajes[0]}`;
    return pintarPasos();
  }
  let blob;
  try {
    // Copia real: si después mueven o borran el original, el curso no se rompe.
    blob = new Blob([await file.arrayBuffer()], { type: r.tipo });
  } catch {
    p.error = `${file.name}: no se pudo leer. Si está en la nube, descárgalo primero a la PC.`;
    return pintarPasos();
  }
  if (borrador !== deCurso) return;
  const a = { id: A.nuevoId(), nombre: limpiarNombre(file.name), tipo: r.tipo, clase: r.clase, tamano: blob.size, video: r.video ?? null, mensajes: r.mensajes, convertible: r.convertible, blob };
  nuevos.set(a.id, a);
  p.archivoId = a.id; p.como = r.como;
  marcar(); pintarPasos();
}

async function convertir(p, file, video) {
  const deCurso = borrador, tarea = { control: new AbortController(), avance: 0 };
  tareas.set(p.id, tarea); p.error = null;
  pintarPasos(); pintarSucio();
  try {
    const listo = await convertirVideo(file, video, ajustes.limiteVideoMB, (v) => { tarea.avance = v; if (tarea.barra) tarea.barra.value = v; }, tarea.control.signal);
    if (tareas.get(p.id) === tarea) tareas.delete(p.id);
    if (borrador === deCurso && borrador.pasos.includes(p)) { p.pendiente = null; await recibir(p, listo); }
  } catch (e) {
    if (tareas.get(p.id) === tarea) tareas.delete(p.id);
    if (e?.name !== 'AbortError') {
      const conocido = /^(El video|Este Chrome|No se logró)/.test(e?.message);
      if (!conocido) console.error(e);
      p.error = conocido ? e.message : 'La conversión falló. Conviértelo a MP4 (H.264) con HandBrake, que es gratis, y vuelve a subirlo.';
    }
  }
  if (borrador === deCurso) { pintarPasos(); pintarSucio(); }
}

async function guardar(forzar = false) {
  const nombre = borrador.nombre.trim();
  if (!nombre) { decir('Ponle un nombre al curso para guardarlo.', 'mal'); $('nombre').focus(); return; }
  if (cursos.some((c) => c.id !== borrador.id && c.nombre.trim().toLowerCase() === nombre.toLowerCase())) { decir(`Ya existe un curso llamado "${nombre}". Usa otro nombre.`, 'mal'); $('nombre').focus(); return; }
  const limpio = { ...borrador, nombre, pasos: borrador.pasos.map(({ error, pendiente, ...p }) => ({ ...p, titulo: p.titulo.trim() || (p.tipo === 'texto' ? 'Texto' : 'Archivo') })) };
  const enUso = new Set(limpio.pasos.map((p) => p.archivoId));
  $('guardar').disabled = true;
  try {
    const r = await A.guardarCurso(limpio, [...nuevos.values()].filter((a) => enUso.has(a.id)), { base, forzar });
    sucio = false; base = r.modificado;
    await recargar();
    await abrir(limpio.id, true);
    decir(`"${nombre}" quedó guardado.`);
  } catch (e) {
    pintarSucio();
    if (e instanceof A.ConflictoError) {
      const que = await preguntar('Este curso cambió en otra pestaña', 'Si guardas, se reemplaza esa otra versión.', [['no', 'No guardar', 'principal'], ['si', 'Guardar la mía', 'peligro']]);
      if (que === 'si') return guardar(true);
    } else decir(e.message || 'No se pudo guardar.', 'mal');
  }
}

async function duplicar() {
  if (!(await permitirSalir())) return;
  const c = structuredClone(cursos.find((x) => x.id === borrador.id));
  let nombre = `${c.nombre} (copia)`, n = 2;
  while (cursos.some((x) => x.nombre === nombre)) nombre = `${c.nombre} (copia ${n++})`;
  const copia = { id: A.nuevoId(), nombre, activo: c.activo, pasos: c.pasos.map((p) => ({ ...p, id: A.nuevoId() })) };
  await A.guardarCurso(copia);
  await recargar(); await abrir(copia.id, true);
  decir('Curso duplicado. Cambia lo que sea distinto y guarda.');
}
async function eliminar() {
  const c = borrador;
  if ((await preguntar(`¿Eliminar "${c.nombre}"?`, 'Se borran sus textos y archivos de este Chrome. No se puede deshacer, salvo que tengas un respaldo.', [['no', 'Conservar', 'principal'], ['si', 'Eliminar curso', 'peligro']])) !== 'si') return;
  await A.eliminarCurso(c.id);
  soltar(); borrador = null;
  await recargar(); pintarEditor();
  decir(`"${c.nombre}" se eliminó.`);
}

// ---- Respaldo ----
function pintarRespaldo() {
  const t = ajustes.ultimoRespaldo, pendiente = ajustes.ultimoCambio > t;
  const fecha = t && new Date(t).toLocaleDateString('es-PE', { day: 'numeric', month: 'short' });
  $('respaldo-estado').textContent = !cursos.length ? '' : !t ? 'Aún no guardas un respaldo' : pendiente ? `Hay cambios después del respaldo del ${fecha}` : `Respaldo al día (${fecha})`;
  $('respaldo-estado').classList.toggle('pendiente', pendiente);
}
async function hacerRespaldo() {
  if (sucio) return decir('Guarda o descarta los cambios del curso antes de hacer el respaldo.', 'mal');
  $('exportar').disabled = true; decir('Preparando el respaldo…');
  try {
    const zip = await exportar(), url = URL.createObjectURL(zip);
    const f = new Date();
    const fecha = [f.getFullYear(), f.getMonth() + 1, f.getDate()].map((n) => String(n).padStart(2, '0')).join('-');
    crear('a', { href: url, download: `respaldo-cursos-${fecha}.zip` }).click();
    setTimeout(() => URL.revokeObjectURL(url), 60000);
    decir(`Respaldo de ${cursos.length} ${cursos.length === 1 ? 'curso' : 'cursos'} (${pesoLegible(zip.size)}) en tu carpeta de descargas. Guárdalo también fuera de esta PC.`);
  } catch (e) { decir(e.message || 'No se pudo crear el respaldo.', 'mal'); }
  $('exportar').disabled = false;
  ajustes = await A.leerAjustes(); pintarRespaldo();
}
async function cargarRespaldo(file) {
  if (!(await permitirSalir())) return;
  decir('Leyendo el respaldo…');
  try {
    const r = await leerRespaldo(file);
    let modo = 'agregar';
    if (cursos.length) modo = await preguntar(`El respaldo tiene ${r.cursos.length} cursos`, `Ahora tienes ${cursos.length} en este Chrome.`, [['agregar', 'Agregar a los que tengo', 'principal'], ['reemplazar', 'Reemplazar todo', 'peligro'], ['no', 'Cancelar']]);
    if (modo !== 'agregar' && modo !== 'reemplazar') return decir('');
    if (modo === 'agregar') for (const c of r.cursos) { let n = 2; const b = c.nombre; while (cursos.some((x) => x.nombre.toLowerCase() === c.nombre.toLowerCase())) c.nombre = `${b} (${n++})`; }
    await importar(r, modo === 'reemplazar');
    const { asesor, centro } = r.ajustes;
    await A.guardarAjustes({ asesor: ajustes.asesor || String(asesor ?? ''), centro: ajustes.centro || String(centro ?? '') });
    soltar(); borrador = null;
    await recargar(); pintarEditor();
    decir(`Se cargaron ${r.cursos.length} cursos.`);
  } catch (e) { decir(e.message || 'No se pudo leer el respaldo.', 'mal'); }
}

// ---- Ajustes ----
const acotar = (v, min, max, def) => (Number.isFinite(+v) && v !== '' ? Math.min(max, Math.max(min, Math.round(+v))) : def);
async function abrirAjustes() {
  $('a-asesor').value = ajustes.asesor; $('a-centro').value = ajustes.centro;
  $('a-pausa').value = ajustes.pausaSeg; $('a-limite').value = ajustes.limiteVideoMB;
  const total = [...archivos.values()].reduce((s, a) => s + a.tamano, 0);
  $('a-espacio').textContent = `${cursos.length} cursos y ${archivos.size} archivos ocupan ${pesoLegible(total)} en este Chrome.`;
  const d = $('d-ajustes'); d.returnValue = ''; d.showModal();
  await new Promise((r) => d.addEventListener('close', r, { once: true }));
  if (d.returnValue !== 'ok') return;
  ajustes = await A.guardarAjustes({ asesor: $('a-asesor').value.trim(), centro: $('a-centro').value.trim(), pausaSeg: acotar($('a-pausa').value, 1, 30, 2), limiteVideoMB: acotar($('a-limite').value, 5, 100, 16) });
  decir('Ajustes guardados.');
}

async function recargar() {
  [cursos, archivos, ajustes] = await Promise.all([A.listarCursos(), A.listarArchivos(), A.leerAjustes()]);
  pintarLista(); pintarRespaldo();
}

$('nuevo').onclick = nuevo;
$('buscar').oninput = pintarLista;
$('nombre').oninput = () => { borrador.nombre = $('nombre').value; marcar(); };
$('activo').onchange = () => { borrador.activo = $('activo').checked; marcar(); };
$('mas-texto').onclick = () => { borrador.pasos.push(pasoTexto('Texto')); marcar(); pintarPasos(); };
$('mas-archivo').onclick = () => { borrador.pasos.push(pasoArchivo('Archivo')); marcar(); pintarPasos(); };
$('editor').onsubmit = (e) => { e.preventDefault(); if (!$('guardar').disabled) guardar(); };
$('descartar').onclick = async () => { if (await permitirSalir()) { decir(''); await abrir(base === null ? null : borrador.id, true); } };
$('duplicar').onclick = duplicar;
$('eliminar').onclick = eliminar;
$('exportar').onclick = hacerRespaldo;
$('importar').onclick = () => $('f-importar').click();
$('f-importar').onchange = async () => { const f = $('f-importar').files[0]; $('f-importar').value = ''; if (f) await cargarRespaldo(f); };
$('ajustes').onclick = abrirAjustes;
$('a-historial').onclick = async () => { await chrome.storage.local.remove('historial'); $('a-espacio').textContent = 'Historial de envíos borrado.'; };
addEventListener('beforeunload', (e) => { if (sucio || tareas.size) e.preventDefault(); });
// Un archivo soltado fuera de su recuadro abriría el archivo y perdería lo editado.
addEventListener('dragover', (e) => e.preventDefault());
addEventListener('drop', (e) => e.preventDefault());
A.canal.onmessage = async () => { await recargar(); if (!sucio && !tareas.size && borrador) await abrir(borrador.id, true); };

navigator.storage?.persist?.();
await recargar();
pintarEditor();
