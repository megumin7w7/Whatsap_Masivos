// Datos propios de cada curso: precio, inicio, horario… Se crean aquí y se usan en los textos entre llaves.
import { guardarAjustes, guardarVarios } from '../comun/almacen.js';
import { $, crear, botonIcono, avisar } from '../comun/dom.js';
import { claveDe, plano, esNombreDeDato, cuantos } from '../comun/textos.js';
import { valoresDe, datosQueFaltan } from '../comun/pasos.js';
import { S, recargar, decir, preguntar, abrirDialogo } from './estado.js';
import { permitirSalir, reabrir } from './editor.js';

const IDEAS = ['precio', 'inicio', 'horario', 'duración', 'modalidad'];
const existe = (nombre) => S.ajustes.datos.some((d) => claveDe(d) === claveDe(nombre));

/** Pide el nombre de un dato nuevo y lo crea. Devuelve el nombre, o null si se canceló. */
export async function pedirDato() {
  const campo = $('n-dato'), error = $('n-error'), d = $('d-dato');
  campo.value = '';
  error.hidden = true;
  const ideas = IDEAS.filter((i) => !existe(i));
  $('n-ideas').replaceChildren(...ideas.map((i) => crear('button', { type: 'button', className: 'chip', textContent: i, onclick: () => { campo.value = i; campo.focus(); } })));
  d.firstElementChild.onsubmit = (ev) => {
    if (ev.submitter?.value === 'no') return;
    const motivo = problemaDelNombre(campo.value);
    if (!motivo) return;
    ev.preventDefault();
    error.textContent = motivo;
    error.hidden = false;
    campo.focus();
  };
  if ((await abrirDialogo(d)) !== 'ok') return null;
  return crearDato(campo.value);
}
function problemaDelNombre(nombre) {
  if (!nombre.trim()) return 'Escribe un nombre, por ejemplo precio.';
  if (existe(nombre)) return `Ya tienes el dato {${nombre.trim()}}.`;
  return esNombreDeDato(nombre) ? '' : 'Usa solo letras, números y espacios, y empieza con una letra. {nombre}, {saludo}, {curso}, {asesor} y {centro} ya existen.';
}
export async function crearDato(nombre) {
  const limpio = nombre.trim().replace(/\s+/g, ' ').toLocaleLowerCase('es');
  if (!existe(limpio)) S.ajustes = await guardarAjustes({ datos: [...S.ajustes.datos, limpio] });
  await recargar();
  return limpio;
}

// ---- Tabla: una fila por curso y una columna por dato ----
let filas = []; // { curso, valores: {clave: texto} }
const campoEn = (f, c) => $('d-tabla').querySelectorAll('tbody tr')[f]?.querySelectorAll('input')[c];
const cambiadas = () => filas.flatMap((f) => S.ajustes.datos.map(claveDe).filter((k) => (f.valores[k] ?? '').trim() !== (f.curso.datos?.[k] ?? '')).map((k) => [f, k]));

export async function abrirTabla() {
  if (!(await permitirSalir())) return;
  await reabrir();
  filas = S.cursos.map((curso) => ({ curso, valores: { ...curso.datos } }));
  if (!S.cursos.length) return decir('Agrega primero un curso.');
  pintarTabla();
  $('d-tabla').showModal();
  campoEn(0, 0)?.focus();
  if (!S.ajustes.datos.length) await agregarColumna();
}
function pintarTabla() {
  const datos = S.ajustes.datos, tabla = $('d-tabla').querySelector('table');
  tabla.tHead.replaceChildren(crear('tr', {}, crear('th', { textContent: 'Curso', scope: 'col' }), ...datos.map((d) => crear('th', { scope: 'col' },
    crear('span', { className: 'fila' }, crear('span', { className: 'crece', textContent: d }), botonIcono('cerrar', `Quitar el dato ${d}`, { onclick: () => quitarColumna(d) }))))));
  tabla.tBodies[0].replaceChildren(...filas.map((f) => crear('tr', {}, crear('th', { scope: 'row', className: 'corta', textContent: f.curso.nombre, title: f.curso.nombre }),
    ...datos.map((d) => crear('td', {}, crear('input', { type: 'text', maxLength: 200, value: f.valores[claveDe(d)] ?? '', autocomplete: 'off', 'aria-label': `${d} de ${f.curso.nombre}`, 'data-de': claveDe(d) }))))));
  $('t-guardar').hidden = !datos.length;
  revisarTabla();
}
function revisarTabla() {
  const nuevas = new Set(cambiadas().map(([f, k]) => `${f.curso.id} ${k}`)), trs = $('d-tabla').querySelectorAll('tbody tr');
  let faltan = 0;
  for (const [i, f] of filas.entries()) {
    const textos = f.curso.pasos.filter((p) => p.activo && p.tipo === 'texto').map((p) => p.texto).join('\n');
    const sin = new Set(datosQueFaltan(textos, valoresDe({ ...f.curso, datos: f.valores }, 'x', S.ajustes), S.ajustes).map(claveDe));
    faltan += sin.size;
    for (const campo of trs[i].querySelectorAll('input')) {
      const k = campo.dataset.de;
      campo.classList.toggle('cambio', nuevas.has(`${f.curso.id} ${k}`));
      campo.classList.toggle('falta', sin.has(k));
      campo.placeholder = sin.has(k) ? 'Falta: lo usa en sus textos' : '';
    }
  }
  $('t-guardar').disabled = !nuevas.size;
  $('t-estado').textContent = [nuevas.size ? `${cuantos(nuevas.size, 'casilla cambiada', 'casillas cambiadas')} sin guardar` : '', faltan ? `${faltan === 1 ? 'Falta' : 'Faltan'} ${cuantos(faltan, 'dato', 'datos')} que ${faltan === 1 ? 'se usa' : 'se usan'} en los textos` : ''].filter(Boolean).join(' · ');
}
async function agregarColumna() {
  const nombre = await pedirDato();
  if (!nombre) return;
  filas.forEach((f, i) => { f.curso = S.cursos[i]; });
  pintarTabla();
  campoEn(0, S.ajustes.datos.length - 1)?.focus();
}
async function quitarColumna(nombre) {
  const k = claveDe(nombre), llave = new RegExp(`\\{\\s*${plano(nombre).replace(/\s+/g, '[\\s_]+')}\\s*\\}`);
  const usan = S.cursos.filter((c) => c.pasos.some((p) => p.tipo === 'texto' && llave.test(plano(p.texto)))).length, llenos = filas.filter((f) => f.valores[k]?.trim()).length;
  if ((usan || llenos) && (await preguntar(`¿Quitar el dato {${nombre}}?`, [llenos && `Se borra lo que escribiste en ${cuantos(llenos, 'curso', 'cursos')}.`, usan && `${cuantos(usan, 'curso lo usa', 'cursos lo usan')} en sus textos y no se ${usan === 1 ? 'podrá' : 'podrán'} enviar hasta corregirlo.`].filter(Boolean).join(' '), [['no', 'Conservar', 'principal'], ['si', 'Quitar dato', 'peligro']])) !== 'si') return;
  await guardarVarios(S.cursos.filter((c) => c.datos?.[k]).map((c) => ({ ...c, datos: Object.fromEntries(Object.entries(c.datos).filter(([x]) => x !== k)) })));
  await guardarAjustes({ datos: S.ajustes.datos.filter((d) => claveDe(d) !== k) });
  await recargar();
  filas.forEach((f, i) => { f.curso = S.cursos[i]; delete f.valores[k]; });
  pintarTabla();
}
async function guardarTabla() {
  const claves = S.ajustes.datos.map(claveDe), tocados = [...new Set(cambiadas().map(([f]) => f))], previos = tocados.map((f) => f.curso);
  try {
    await guardarVarios(tocados.map((f) => ({ ...f.curso, datos: Object.fromEntries(claves.map((k) => [k, (f.valores[k] ?? '').trim()]).filter(([, v]) => v)) })));
  } catch (e) { return avisar(e.message, { tipo: 'mal' }); }
  $('d-tabla').close();
  await recargar();
  decir(`Se actualizó ${cuantos(tocados.length, 'curso', 'cursos')}.`, '', { accion: 'Deshacer', alHacer: async () => { await guardarVarios(previos); await recargar(); decir('Los datos quedaron como estaban.'); } });
}
async function cerrarTabla() {
  if (cambiadas().length && (await preguntar('Tienes datos sin guardar', 'Si cierras ahora, se pierden.', [['no', 'Seguir editando', 'principal'], ['si', 'Descartar cambios', 'peligro']])) !== 'si') return;
  $('d-tabla').close();
}

// ---- Pegar desde Excel ----
/** Excel separa las columnas con tabulaciones y pone entre comillas las celdas con saltos de línea. */
export function leerCeldas(texto) {
  const r = [[]];
  let celda = '', entre = false;
  const cerrar = () => { r.at(-1).push(celda.trim()); celda = ''; };
  const t = texto.replace(/\r\n?/g, '\n').replace(/\n$/, '');
  for (let i = 0; i < t.length; i++) {
    if (entre) { if (t[i] === '"') { if (t[i + 1] === '"') celda += t[++i]; else entre = false; } else celda += t[i] === '\n' ? ' ' : t[i]; }
    else if (t[i] === '"' && !celda) entre = true;
    else if (t[i] === '\t') cerrar();
    else if (t[i] === '\n') { cerrar(); r.push([]); }
    else celda += t[i];
  }
  cerrar();
  return r;
}
/**
 * Reparte lo pegado. Si la primera columna nombra cursos, cada fila va al suyo aunque el orden sea otro: así un precio no
 * termina en el curso equivocado. Si no, se llena desde la casilla elegida.
 */
function pegar(celdas, fila, columna) {
  const claves = S.ajustes.datos.map(claveDe), porNombre = new Map(filas.map((f) => [plano(f.curso.nombre), f]));
  const conNombre = celdas.filter((c) => c.length > 1 && porNombre.has(plano(c[0]))).length;
  if (!conNombre) {
    let puestas = 0;
    celdas.forEach((c, i) => c.forEach((v, j) => { if (filas[fila + i] && claves[columna + j]) { filas[fila + i].valores[claves[columna + j]] = v; puestas++; } }));
    return `Se llenaron ${cuantos(puestas, 'casilla', 'casillas')}, en el orden en que estaban. Revisa que cada fila sea la de su curso.`;
  }
  const titulos = celdas[0].slice(1).map(claveDe), conTitulos = !porNombre.has(plano(celdas[0][0])) && titulos.some((t) => claves.includes(t));
  const destino = conTitulos ? titulos.map((t) => (claves.includes(t) ? t : null)) : claves.slice(columna), perdidos = [];
  for (const [nombre, ...valores] of conTitulos ? celdas.slice(1) : celdas) {
    const f = porNombre.get(plano(nombre));
    if (!f) { if (nombre) perdidos.push(nombre); continue; }
    valores.forEach((v, j) => { if (destino[j]) f.valores[destino[j]] = v; });
  }
  return `Se llenó ${cuantos(conNombre, 'curso', 'cursos')} por su nombre.${perdidos.length ? ` No encontré: ${perdidos.slice(0, 4).join(', ')}${perdidos.length > 4 ? ` y ${perdidos.length - 4} más` : ''}.` : ''}`;
}

export function iniciarDatos() {
  const cuerpo = $('d-tabla').querySelector('tbody');
  const lugar = (campo) => { const tr = campo.closest('tr'); return [[...cuerpo.rows].indexOf(tr), [...tr.querySelectorAll('input')].indexOf(campo)]; };
  cuerpo.addEventListener('input', (ev) => { filas[lugar(ev.target)[0]].valores[ev.target.dataset.de] = ev.target.value; revisarTabla(); });
  cuerpo.addEventListener('paste', (ev) => {
    const celdas = leerCeldas(ev.clipboardData.getData('text/plain'));
    if (celdas.length < 2 && celdas[0].length < 2) return; // un solo valor se pega como siempre
    ev.preventDefault();
    const [f, c] = lugar(ev.target), dicho = pegar(celdas, f, c);
    pintarTabla();
    campoEn(f, c)?.focus();
    $('t-estado').textContent = dicho;
  });
  cuerpo.addEventListener('keydown', (ev) => {
    const baja = { ArrowDown: 1, ArrowUp: -1, Enter: ev.shiftKey ? -1 : 1 }[ev.key];
    if (!baja || ev.ctrlKey || ev.isComposing) return;
    ev.preventDefault();
    const [f, c] = lugar(ev.target);
    campoEn(f + baja, c)?.select();
  });
  $('d-tabla').firstElementChild.onsubmit = (ev) => { ev.preventDefault(); guardarTabla(); };
  $('d-tabla').addEventListener('cancel', (ev) => { ev.preventDefault(); cerrarTabla(); });
  $('t-cerrar').onclick = cerrarTabla;
  $('t-agregar').onclick = agregarColumna;
}
