import { listarCursos, listarArchivos, leerAjustes, canal, nuevoId } from '../comun/almacen.js';
import { completar, variablesVacias, variablesDesconocidas, nombreDesdeChat, saludoSegunHora, pesoLegible } from '../comun/textos.js';

const $ = (id) => document.getElementById(id);
const crear = (tag, props = {}, ...hijos) => { const e = Object.assign(document.createElement(tag), props); e.append(...hijos); return e; };
const URL_WA = 'https://web.whatsapp.com/';

let cursos = [], archivos = new Map(), ajustes = {}, trabajo = null, historial = [];
let elegido = null, apagados = new Set(), pestana = null, estado = { situacion: 'sin-pestana', chat: null, activo: false };
let ultimoChat = null, enviando = false, errorEnvio = '';

// Aquí no se comparan los mensajes a la vista: cambian al subir a leer mensajes antiguos y el cliente sigue siendo el mismo.
const mismoCliente = (a, b) => globalThis.ECW_MISMO_CHAT(a && { ...a, huella: null }, b);

// ---- Comunicación con WhatsApp Web ----
async function buscarPestana() {
  // Un envío en curso se sigue en la pestaña donde empezó, aunque haya otra de WhatsApp abierta.
  if (trabajo?.tabId && trabajo.estado !== 'terminado') {
    const suya = await chrome.tabs.get(trabajo.tabId).catch(() => null);
    if (suya?.url?.startsWith(URL_WA)) return suya;
  }
  const [activa] = await chrome.tabs.query({ active: true, currentWindow: true, url: URL_WA + '*' });
  if (activa) return activa;
  const todas = await chrome.tabs.query({ url: URL_WA + '*' });
  return todas.find((t) => t.active) ?? todas[0] ?? null;
}
async function pedir(m) {
  if (!pestana) return null;
  try {
    return await chrome.tabs.sendMessage(pestana.id, m, { frameId: 0 });
  } catch {
    // La pestaña ya estaba abierta cuando se instaló o actualizó la extensión.
    if (pestana.status !== 'complete') return null;
    try {
      await chrome.scripting.executeScript({ target: { tabId: pestana.id }, files: ['contenido/identidad.js', 'contenido/selectores.js', 'contenido/pagina.js', 'contenido/envio.js'] });
      return await chrome.tabs.sendMessage(pestana.id, m, { frameId: 0 });
    } catch { return null; }
  }
}

// Se trae WhatsApp al frente: se ve lo que sale y Chrome no lo pone en pausa por estar oculto.
async function mostrarWhatsApp() {
  await chrome.tabs.update(pestana.id, { active: true }).catch(() => {});
  await chrome.windows.update(pestana.windowId, { focused: true }).catch(() => {});
}

async function actualizar() {
  if (document.hidden) return;
  pestana = await buscarPestana();
  estado = (pestana && (await pedir({ t: 'estado' }))) || { situacion: pestana ? 'cargando' : 'sin-pestana', chat: null, activo: false };
  if (estado.chat) {
    const cambio = !mismoCliente(estado.chat, ultimoChat);
    ultimoChat = estado.chat;
    if (cambio) {
      $('cliente').value = nombreDesdeChat(estado.chat.titulo);
      $('extra').value = '';
      $('c-error').hidden = true;
      // Con otro cliente al frente, el envío que ya terminó bien deja libre la lista de cursos.
      if (trabajo?.estado === 'terminado' && !trabajo.pasos.some((p) => p.estado === 'sin-confirmar')) await cerrarEnvio();
      if (elegido) pintarCurso();
    }
  }
  pintar();
}

// ---- Pantalla ----
const AVISOS = {
  'sin-pestana': ['WhatsApp Web no está abierto en este Chrome.', 'Abrir WhatsApp Web', () => chrome.tabs.create({ url: URL_WA })],
  cargando: ['WhatsApp Web está cargando. Si te pregunta dónde usarlo, elige "Usar aquí". Si demora más de un minuto, recarga la página.', 'Recargar', () => pestana && chrome.tabs.reload(pestana.id)],
  'sin-sesion': ['Inicia sesión en WhatsApp Web escaneando el código QR con el celular.'],
  'sin-chat': ['Abre el chat del cliente en WhatsApp Web.'],
  'no-escribible': ['En este chat no se puede escribir. Puede estar bloqueado, ser un grupo solo para administradores o tener mensajes seleccionados.'],
  tapado: ['Hay una ventana de WhatsApp abierta encima del chat. Ciérrala para enviar.'],
  'previa-abierta': ['Hay un archivo a medio enviar en WhatsApp. Envíalo o ciérralo.'],
};

const enMarcha = () => trabajo?.estado === 'enviando' && estado.activo;
const interrumpido = () => trabajo?.estado === 'enviando' && !estado.activo && Date.now() - trabajo.latido > 4000;

function pintar() {
  const chat = estado.chat;
  const enEnvio = !!trabajo;
  $('destino').textContent = enEnvio && trabajo.estado !== 'terminado' ? trabajo.chat.titulo : chat?.titulo ?? 'Ningún chat abierto';
  $('destino-rotulo').textContent = enEnvio && trabajo.estado !== 'terminado' ? 'Enviando a' : 'Se enviará a';

  const a = enMarcha() ? null : AVISOS[estado.situacion];
  $('aviso').hidden = !a;
  if (a) {
    $('aviso').querySelector('p').textContent = a[0];
    const b = $('aviso').querySelector('button');
    b.hidden = !a[1]; b.textContent = a[1] ?? ''; b.onclick = a[2] ?? null;
  }
  $('v-envio').hidden = !enEnvio;
  $('v-lista').hidden = enEnvio || !!elegido;
  $('v-curso').hidden = enEnvio || !elegido;
  $('pie').hidden = enEnvio || !elegido;
  if (enEnvio) pintarEnvio();
  if (elegido) pintarBoton();
}

function pintarLista() {
  const plano = (s) => s.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase();
  const q = plano($('buscar').value.trim());
  const activos = cursos.filter((c) => c.activo);
  const vistos = activos.filter((c) => plano(c.nombre).includes(q));
  $('buscar').hidden = !activos.length;
  $('lista').replaceChildren(...vistos.map((c) => {
    const n = c.pasos.filter((p) => p.activo && (p.tipo === 'texto' ? p.texto.trim() : p.archivoId));
    const b = crear('button', { className: 'curso' }, crear('b', { textContent: c.nombre }), crear('span', { className: 'chico suave', textContent: n.map((p) => p.titulo).join(', ') || 'Sin contenido todavía' }));
    b.onclick = () => { elegido = c.id; apagados = new Set(); $('c-error').hidden = true; pintarCurso(); pintar(); scrollTo(0, 0); };
    return b;
  }));
  if (!activos.length) $('lista').append(crear('div', { className: 'nota', textContent: 'Todavía no hay cursos. Agrégalos en "Administrar cursos".' }));
  else if (!vistos.length) $('lista').append(crear('p', { className: 'suave', textContent: 'Ningún curso coincide con la búsqueda.' }));
}

const valores = (c) => ({ nombre: $('cliente').value, saludo: saludoSegunHora(), curso: c.nombre, asesor: ajustes.asesor, centro: ajustes.centro });

function pintarCurso() {
  const c = cursos.find((x) => x.id === elegido);
  if (!c) { elegido = null; return; }
  $('c-nombre').textContent = c.nombre;
  const v = valores(c);
  $('c-pasos').replaceChildren(...c.pasos.filter((p) => p.activo).map((p) => {
    const vacio = p.tipo === 'texto' ? !p.texto.trim() : !archivos.has(p.archivoId);
    const chk = crear('input', { type: 'checkbox', checked: !vacio && !apagados.has(p.id), disabled: vacio });
    const caja = crear('div', { className: 'paso' + (chk.checked ? '' : ' apagado') }, crear('label', {}, chk, crear('span', { textContent: p.titulo })));
    chk.onchange = () => { chk.checked ? apagados.delete(p.id) : apagados.add(p.id); caja.classList.toggle('apagado', !chk.checked); pintarBoton(); };
    if (vacio) caja.append(crear('span', { className: 'chico suave', textContent: p.tipo === 'texto' ? 'Sin texto. No se envía.' : 'Sin archivo. No se envía.' }));
    else if (p.tipo === 'texto') {
      caja.append(crear('pre', { textContent: completar(p.texto, v) }));
      const faltan = variablesVacias(p.texto, v).filter((x) => x !== 'nombre'), raras = variablesDesconocidas(p.texto);
      if (faltan.length) caja.append(crear('span', { className: 'chico ojo det', textContent: `Falta definir en Ajustes: ${faltan.join(', ')}.` }));
      if (raras.length) caja.append(crear('span', { className: 'chico mal det', textContent: `No existe la variable {${raras[0]}}. Corrígela en "Administrar cursos".` }));
    } else {
      const a = archivos.get(p.archivoId);
      caja.append(crear('span', { className: 'chico suave det', textContent: `${a.nombre}, ${pesoLegible(a.tamano)}${p.como === 'documento' && a.clase !== 'documento' ? ', como documento' : ''}` }));
    }
    return caja;
  }));
}

function pasosElegidos() {
  const c = cursos.find((x) => x.id === elegido);
  if (!c) return [];
  const v = valores(c), pasos = [];
  for (const p of c.pasos) {
    if (!p.activo || apagados.has(p.id)) continue;
    if (p.tipo === 'texto') {
      const texto = completar(p.texto, v);
      if (texto) pasos.push({ id: p.id, tipo: 'texto', titulo: p.titulo, texto, raras: variablesDesconocidas(p.texto) });
    } else {
      const a = archivos.get(p.archivoId);
      if (a) pasos.push({ id: p.id, tipo: 'archivo', titulo: p.titulo, archivoId: a.id, nombre: a.nombre, como: p.como });
    }
  }
  const extra = completar($('extra').value, v);
  if (extra) pasos.push({ id: 'extra', tipo: 'texto', titulo: 'Mensaje extra', texto: extra, raras: variablesDesconocidas($('extra').value) });
  return pasos.map((p) => ({ ...p, estado: 'pendiente' }));
}

function pintarBoton() {
  const n = pasosElegidos().length;
  $('enviar').disabled = enviando || !n || estado.situacion !== 'listo' || estado.activo;
  $('enviar').textContent = !n ? 'No hay nada para enviar' : estado.chat ? `Enviar ${n} ${n === 1 ? 'mensaje' : 'mensajes'} a ${estado.chat.titulo}` : 'Abre un chat para enviar';
  $('c-grupo').hidden = !estado.chat?.colectivo;
  $('c-grupo').textContent = `Este chat es ${estado.chat?.colectivo}. Lo recibirán todos sus miembros.`;
  const previo = historial.filter((h) => h.cursoId === elegido && mismoCliente(h.chat, estado.chat)).at(-1);
  $('c-repetido').hidden = !previo;
  if (previo) $('c-repetido').textContent = `Ya le enviaste este curso el ${new Date(previo.fecha).toLocaleString('es-PE', { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' })}.`;
}

const ROTULO = { pendiente: 'Pendiente', enviando: 'Enviando', enviado: 'Enviado', 'sin-confirmar': 'Salió, sin confirmar', error: 'No salió', dudoso: 'Revisar en el chat', omitido: 'Omitido' };
function pintarEnvio() {
  const corte = interrumpido(), fin = trabajo.estado === 'terminado';
  $('e-titulo').textContent = fin ? `${trabajo.cursoNombre}: envío terminado` : trabajo.cursoNombre;
  $('e-pasos').replaceChildren(...trabajo.pasos.map((p) => {
    const e = corte && p.estado === 'enviando' ? 'dudoso' : p.estado;
    return crear('li', {}, crear('span', { className: 'corta', textContent: p.titulo }), crear('span', { className: e, textContent: ROTULO[e] ?? e }));
  }));
  const dudas = trabajo.pasos.some((p) => p.estado === 'sin-confirmar');
  const paso = trabajo.pasos[trabajo.indice];
  const duda = !fin && (paso?.estado === 'dudoso' || (corte && paso?.estado === 'enviando'));
  const nota = errorEnvio || (corte ? 'El envío se interrumpió porque se recargó o cerró WhatsApp Web.' : trabajo.estado === 'pausado' ? trabajo.error : fin && dudas ? 'WhatsApp no mostró el check de algún mensaje. Dale una mirada al chat.' : '')
    + (duda ? ` ¿"${paso.titulo}" salió? Míralo en el chat antes de seguir.` : '');
  $('e-nota').hidden = !nota;
  $('e-nota').textContent = nota;
  $('e-nota').className = 'nota ' + (fin ? 'ojo' : 'mal');
  const botones = [];
  const boton = (t, fn, clase = '') => {
    const b = crear('button', { textContent: t, className: clase });
    b.onclick = async () => { b.disabled = true; errorEnvio = ''; try { await fn(); await actualizar(); } finally { b.disabled = false; } };
    botones.push(b);
  };
  if (fin) boton('Listo', cerrarEnvio, 'principal');
  else if (corte || trabajo.estado === 'pausado') {
    if (duda) {
      boton('Sí salió, continuar', () => seguir('enviado'), 'principal');
      boton('No salió, reintentar', () => seguir());
    } else {
      boton(corte ? 'Continuar' : 'Reintentar', () => seguir(), 'principal');
      boton('Omitir paso', () => seguir('omitido'));
    }
    boton('Cancelar envío', cerrarEnvio, 'peligro');
  } else boton('Detener', () => pedir({ t: 'detener' }));
  // Solo se cambian los botones cuando cambia algo, para no perder un clic en curso.
  const firma = [trabajo.id, trabajo.latido, ...botones.map((b) => b.textContent)].join();
  if ($('e-acciones').dataset.firma !== firma) { $('e-acciones').replaceChildren(...botones); $('e-acciones').dataset.firma = firma; }
}
async function seguir(saltar) {
  if (pestana) await mostrarWhatsApp();
  const r = await pedir({ t: 'continuar', saltar });
  if (!r?.ok) errorEnvio = r?.error ?? 'WhatsApp Web no responde. Ábrelo o recarga la página, y vuelve a intentar.';
}
async function cerrarEnvio() {
  await chrome.storage.local.remove('trabajo');
  trabajo = null; elegido = null; errorEnvio = ''; apagados = new Set(); $('extra').value = '';
}

async function enviar() {
  if (enviando) return;
  const error = (t) => { $('c-error').textContent = t; $('c-error').hidden = false; };
  $('c-error').hidden = true;
  const c = cursos.find((x) => x.id === elegido), pasos = pasosElegidos(), chat = estado.chat;
  if (!c || !chat || !pasos.length) return;
  const rara = pasos.flatMap((p) => p.raras ?? [])[0];
  if (rara) return error(`El texto tiene la variable {${rara}}, que no existe. Corrígela antes de enviar.`);
  enviando = true; pintarBoton();
  try {
    await mostrarWhatsApp();
    const nuevo = { id: nuevoId(), tabId: pestana.id, cursoId: c.id, cursoNombre: c.nombre, chat, pasos, indice: 0, estado: 'enviando', error: null, pausaMs: ajustes.pausaSeg * 1000, latido: Date.now() };
    const r = await pedir({ t: 'iniciar', trabajo: nuevo });
    if (!r?.ok) return error(r?.error ?? 'WhatsApp Web no responde. Recarga la página y vuelve a intentar.');
    trabajo ??= nuevo; estado.activo = true;
  } finally {
    enviando = false; pintar();
  }
}

// ---- Diagnóstico ----
$('diag').onclick = async () => {
  pestana = await buscarPestana();
  const ul = $('diag-res');
  ul.replaceChildren(crear('li', { textContent: 'Revisando…' }));
  $('diag').disabled = true;
  // Se trae WhatsApp al frente: Chrome puede demorar o no abrir la vista previa en una pestaña oculta.
  if (pestana) await mostrarWhatsApp();
  const d = await pedir({ t: 'diagnostico' });
  $('diag').disabled = false;
  $('diag-copiar').hidden = !d?.piezas;
  $('diag-copiar').textContent = 'Copiar informe';
  if (!d?.piezas) return ul.replaceChildren(crear('li', { textContent: d?.error ?? 'WhatsApp Web no está abierto o no responde.' }));
  const dice = (ok) => (ok === null ? 'sin revisar' : ok ? 'reconocido' : 'no encontrado');
  ul.replaceChildren(...Object.entries(d.piezas).map(([k, ok]) => crear('li', { className: ok ? '' : ok === null ? 'suave' : 'no', textContent: `${k}: ${dice(ok)}` })));
  $('diag-copiar').onclick = async () => {
    await navigator.clipboard.writeText(JSON.stringify({ version: chrome.runtime.getManifest().version, ...d }, null, 1));
    $('diag-copiar').textContent = 'Copiado';
  };
};

// ---- Arranque ----
async function cargar() {
  [cursos, archivos, ajustes] = await Promise.all([listarCursos(), listarArchivos(), leerAjustes()]);
  pintarLista();
  if (elegido) pintarCurso();
  pintar();
}
$('buscar').oninput = pintarLista;
$('volver').onclick = () => { elegido = null; pintar(); };
$('cliente').oninput = () => pintarCurso();
$('extra').oninput = pintarBoton;
$('enviar').onclick = enviar;
$('administrar').onclick = () => chrome.runtime.openOptionsPage();
canal.onmessage = () => cargar();
chrome.storage.onChanged.addListener((c) => {
  if (c.trabajo) trabajo = c.trabajo.newValue ?? null;
  if (c.historial) historial = c.historial.newValue ?? [];
  if (c.trabajo || c.historial) pintar();
});
chrome.tabs.onActivated.addListener(actualizar);
document.addEventListener('visibilitychange', actualizar);
({ trabajo = null, historial = [] } = await chrome.storage.local.get(['trabajo', 'historial']));
await cargar();
await actualizar();
(async function ciclo() { for (;;) { await new Promise((r) => setTimeout(r, 1000)); await actualizar().catch(() => {}); } })();
