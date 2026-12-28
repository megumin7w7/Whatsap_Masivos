import { listarCursos, listarArchivos, leerAjustes, canal, nuevoId } from '../comun/almacen.js';
import { plano, claveDe, completar, variablesVacias, variablesDesconocidas, nombreDesdeChat, nombreDesdeMensajes, pesoLegible, cuantos } from '../comun/textos.js';
import { tieneContenido, porCompletar, datosQueFaltan } from '../comun/pasos.js';
import { sugerir, sinDuda } from '../comun/sugerencias.js';
import { enEspera } from '../comun/cola.js';
import { formatear } from '../comun/formato.js';
import { icono, ICONO_DE } from '../comun/iconos.js';
import { $, crear, botonIcono, listar, poner, ficha, ponerFicha, avisar, callar } from '../comun/dom.js';
import { enlace, iniciarEnlace, pedir, mostrarWhatsApp, abrirWhatsApp, recargarWhatsApp } from './enlace.js';
import { E, chat, cursoDe, visibles, mismoCliente, enviadosAlCliente, cuando, preparar, enMarcha, interrumpido, colaCortada } from './estado.js';
import { pintarCola, pintarHoy, pintarClientes, alFondo } from './listas.js';

let categoria = '', resaltado = null; // resaltado: curso marcado con las flechas del teclado
let ultimoChat = null, enviando = false, errorEnvio = '', cuenta = null, repaso = 0;

// ---- Lo que avisa la página de WhatsApp ----
async function alCambiarLaPagina(estado) {
  if (estado.chat) {
    if (!mismoCliente(estado.chat, ultimoChat)) {
      ultimoChat = estado.chat;
      $('cliente').value = nombreDesdeChat(estado.chat.titulo) || nombreDesdeMensajes(estado.escribio);
      $('extra').value = '';
      $('c-error').hidden = true;
      if (cuenta) cancelarCuenta('Cambiaste de chat. No se envió nada.');
      // Con otro cliente al frente, el envío que ya terminó bien deja libre la lista de cursos.
      if (E.trabajo?.estado === 'terminado' && !E.trabajo.cola && !E.trabajo.pasos.some((p) => p.estado === 'sin-confirmar')) await cerrarEnvio();
      if (E.elegido) pintarCurso();
    }
    E.sugeridos = sugerir(estado.escribio, visibles());
  }
  pintar();
}

// ---- Pantalla ----
const AVISOS = {
  'sin-pestana': ['WhatsApp Web no está abierto en este Chrome.', 'Abrir WhatsApp Web', abrirWhatsApp],
  cargando: ['WhatsApp Web está cargando. Si te pregunta dónde usarlo, elige "Usar aquí". Si demora más de un minuto, recarga la página.', 'Recargar', recargarWhatsApp],
  'sin-sesion': ['Inicia sesión en WhatsApp Web escaneando el código QR con el celular.'],
  'sin-chat': ['Abre el chat del cliente en WhatsApp Web.'],
  'no-escribible': ['En este chat no se puede escribir. Puede estar bloqueado, ser un grupo solo para administradores o tener mensajes seleccionados.'],
  tapado: ['Hay una ventana de WhatsApp abierta encima del chat. Ciérrala para enviar.'],
  'previa-abierta': ['Hay un archivo a medio enviar en WhatsApp. Envíalo o ciérralo.'],
};

function pintar() {
  const { situacion } = enlace.estado, t = E.trabajo, enCurso = !!t && t.estado !== 'terminado';
  const quien = enCurso ? t.chat.titulo : chat()?.titulo;
  poner($('destino'), quien ?? 'Ningún chat abierto');
  poner($('destino-rotulo'), enCurso ? 'Enviando a' : 'Se enviará a');
  ponerFicha($('cara'), quien ?? '', chat()?.colectivo ? 'grupo' : 'persona');

  const a = enMarcha() ? null : AVISOS[situacion];
  $('aviso').hidden = !a;
  if (a) {
    const [p, b] = $('aviso').children;
    poner(p, a[0]);
    b.hidden = !a[1];
    poner(b, a[1] ?? '');
    b.onclick = a[2] ?? null;
  }

  for (const b of $('pestanas').children) b.setAttribute('aria-selected', b.dataset.vista === E.vista);
  const n = enEspera(E.cola).length;
  if ($('n-cola').textContent !== String(n)) { $('n-cola').textContent = n; $('n-cola').hidden = !n; animar($('n-cola'), 'salta'); }

  const enCursos = E.vista === 'cursos';
  $('v-envio').hidden = !enCursos || !t;
  $('v-lista').hidden = !enCursos || !!t || !!E.elegido;
  $('v-curso').hidden = $('pie').hidden = !enCursos || !!t || !E.elegido;
  $('v-cola').hidden = E.vista !== 'cola';
  $('v-hoy').hidden = E.vista !== 'hoy';
  if (!$('v-envio').hidden) pintarEnvio();
  if (!$('v-lista').hidden) pintarLista();
  if (!$('v-curso').hidden) pintarBoton();
  if (!$('v-cola').hidden) pintarCola();
  if (!$('v-hoy').hidden) pintarHoy();

  // Si el envío se cortó, se nota recién cuando pasan unos segundos sin noticias.
  clearTimeout(repaso);
  if (t && !enlace.estado.activo && !t.finCola && t.estado !== 'pausado') repaso = setTimeout(pintar, Math.max(200, 4100 - (Date.now() - t.latido)));
}
function animar(e, clase) {
  e.classList.remove(clase);
  void e.offsetWidth;
  e.classList.add(clase);
}
function irA(vista) {
  E.vista = vista;
  pintar();
  scrollTo(0, 0);
}

// ---- Lista de cursos ----
function filtrados() {
  const partes = plano($('buscar').value).split(/\s+/);
  if (!partes[0]) return visibles().filter((c) => !categoria || c.categoria === categoria);
  return visibles().filter((c) => { const t = plano([c.nombre, c.categoria, ...(c.claves ?? [])].join(' ')); return partes.every((p) => t.includes(p)); });
}
function nuevaTarjeta() {
  return crear('div', { className: 'tarjeta' },
    crear('button', { className: 'curso' }, ficha('', 'curso'), crear('span', { className: 'crece' }, crear('b', { className: 'corta' }), crear('span', { className: 'piezas' }))),
    botonIcono('cola', 'Agregar a la cola', { 'data-hacer': 'encolar' }), botonIcono('enviar', 'Enviar ahora', { 'data-hacer': 'enviar' }));
}
function ponerTarjeta(e, c, enviados) {
  const [abrir, encolar, enviar] = e.children, [f, centro] = abrir.children, [nombre, piezas] = centro.children;
  ponerFicha(f, c.nombre, 'curso');
  poner(nombre, c.nombre);
  e.classList.toggle('resaltada', c.id === resaltado);
  const fecha = enviados.get(c.id), esperando = chat() && enEspera(E.cola).some((x) => x.cursoId === c.id && mismoCliente(x.chat, chat()));
  const falta = porCompletar(c, E.ajustes), firma = [c.modificado, fecha, falta].join();
  encolar.classList.toggle('hecho', !!esperando);
  encolar.title = esperando ? 'Ya está en la cola' : 'Agregar a la cola';
  encolar.disabled = enviar.disabled = !chat();
  if (piezas.dataset.firma === firma) return;
  piezas.dataset.firma = firma;
  const con = c.pasos.filter((p) => p.activo && tieneContenido(p));
  piezas.replaceChildren(...(fecha ? [crear('span', { className: 'hecho', icono: 'visto', textContent: `Enviado ${cuando(fecha)}` })]
    : !con.length ? ['Sin contenido todavía']
    : [...con.map((p) => { const i = icono(p.tipo === 'texto' ? 'texto' : ICONO_DE[E.archivos.get(p.archivoId)?.clase] ?? 'archivo'); return crear('span', { title: p.titulo }, i); }),
      falta && crear('span', { className: 'ojo corta', textContent: falta })].filter(Boolean)));
}
function pintarLista() {
  const todos = visibles(), vistos = filtrados(), enviados = enviadosAlCliente();
  const categorias = [...new Set(todos.map((c) => c.categoria).filter(Boolean))].sort((a, b) => a.localeCompare(b, 'es'));
  if (!categorias.includes(categoria)) categoria = '';
  $('buscar').parentElement.hidden = !todos.length;
  $('categorias').hidden = categorias.length < 2 || !!$('buscar').value.trim();
  listar($('categorias'), ['', ...categorias], (c) => c, (c) => crear('button', { className: 'chip', textContent: c || 'Todos', onclick: () => { categoria = c; pintarLista(); } }), (e, c) => e.setAttribute('aria-pressed', c === categoria));
  if (resaltado && !vistos.some((c) => c.id === resaltado)) resaltado = null;
  if ($('buscar').value.trim()) resaltado ??= vistos[0]?.id ?? null;
  listar($('lista'), vistos, (c) => c.id, nuevaTarjeta, (e, c) => ponerTarjeta(e, c, enviados));
  const [p, b] = $('sin-cursos').children;
  $('sin-cursos').hidden = vistos.length > 0;
  poner(p, todos.length ? 'Ningún curso coincide con la búsqueda.' : 'Todavía no hay cursos. Agrégalos una vez y quedan guardados en este Chrome.');
  b.hidden = todos.length > 0;
  pintarSugeridos(enviados);
}
// Lo que parece pedir el cliente, con el pedazo de mensaje que lo delata.
function pintarSugeridos(enviados) {
  const lista = $('buscar').value.trim() || !chat() ? [] : E.sugeridos.slice(0, sinDuda(E.sugeridos) ? 1 : 3);
  const firma = JSON.stringify([chat()?.titulo, lista.map((s) => [s.curso.id, s.curso.modificado, s.cita, enviados.get(s.curso.id)])]);
  $('sugerido').hidden = !lista.length;
  if ($('sugerido').dataset.firma === firma) return;
  $('sugerido').dataset.firma = firma;
  const varios = lista.length > 1;
  $('sugerido').replaceChildren(crear('p', { className: 'chico', textContent: varios ? 'Puede ser uno de estos' : 'Parece que pide' }),
    ...(varios ? [cita(lista[0].cita)] : []), ...lista.map((s) => opcion(s, enviados.get(s.curso.id), varios)));
}
const cita = (t) => crear('q', { className: 'chico suave corta', textContent: t, title: t });
function opcion({ curso, cita: dijo }, fecha, breve) {
  const titulo = crear('div', { className: 'crece' }, crear('b', { className: 'corta', textContent: curso.nombre }), fecha ? crear('span', { className: 'chico suave corta', textContent: `Ya se lo enviaste ${cuando(fecha)}` }) : !breve && cita(dijo));
  if (breve) return crear('div', { className: 'opcion fila', 'data-clave': curso.id }, crear('button', { className: 'curso', 'data-hacer': 'ver' }, ficha(curso.nombre, 'curso'), titulo), botonIcono('cola', 'Agregar a la cola', { 'data-hacer': 'encolar' }), botonIcono('enviar', 'Enviar ahora', { 'data-hacer': 'enviar' }));
  return crear('div', { className: 'opcion', 'data-clave': curso.id }, crear('div', { className: 'fila' }, ficha(curso.nombre, 'curso'), titulo),
    crear('div', { className: 'fila' }, crear('button', { className: fecha ? 'crece' : 'principal crece', 'data-hacer': fecha ? 'ver' : 'enviar', icono: fecha ? 'ver' : 'enviar', textContent: fecha ? 'Ver' : 'Enviar' }),
      crear('button', { 'data-hacer': 'encolar', icono: 'cola', textContent: 'A la cola' }), !fecha && crear('button', { 'data-hacer': 'ver', textContent: 'Ver' })));
}
// Un solo oyente para toda la lista: hay los mismos con 12 cursos que con 200.
$('v-lista').addEventListener('click', (ev) => {
  const b = ev.target.closest('button'), id = b?.closest('[data-clave].tarjeta, .opcion')?.dataset.clave;
  if (!id) return;
  if (b.dataset.hacer === 'enviar') envioRapido(id);
  else if (b.dataset.hacer === 'encolar') encolar(id);
  else abrirCurso(id);
});

// ---- Un curso ----
function abrirCurso(id, error = '') {
  E.elegido = id;
  E.apagados = new Set();
  E.vista = 'cursos';
  $('c-error').hidden = true;
  $('c-pasos').replaceChildren();
  pintarCurso();
  pintar();
  scrollTo(0, 0);
  if (error) fallar(error);
}
function volver() {
  E.elegido = null;
  $('v-lista').classList.add('de-vuelta');
  pintar();
}
function nuevoPaso(p) {
  const chk = crear('input', { type: 'checkbox', className: 'llave', onchange: () => { chk.checked ? E.apagados.delete(p.id) : E.apagados.add(p.id); pintarCurso(); pintarBoton(); } });
  return crear('div', { className: 'paso' }, crear('label', {}, icono(p.tipo === 'texto' ? 'texto' : ICONO_DE[E.archivos.get(p.archivoId)?.clase] ?? 'archivo'), crear('span', { className: 'crece', textContent: p.titulo }), chk), crear('div', { className: 'det' }));
}
function ponerPaso(caja, p, curso, valores) {
  const chk = caja.querySelector('input'), det = caja.lastChild, a = E.archivos.get(p.archivoId), vacio = p.tipo === 'texto' ? !p.texto.trim() : !a;
  chk.checked = !vacio && !E.apagados.has(p.id);
  chk.disabled = vacio;
  caja.classList.toggle('apagado', !chk.checked);
  const texto = p.tipo === 'texto' ? completar(p.texto, valores) : '', firma = [curso.modificado, texto, JSON.stringify(E.ajustes.datos)].join();
  if (det.dataset.firma === firma) return;
  det.dataset.firma = firma;
  const nota = (clase, t) => crear('p', { className: `chico ${clase}`, textContent: t });
  if (vacio) return det.replaceChildren(nota('suave', p.tipo === 'texto' ? 'Sin texto. No se envía.' : 'Sin archivo. No se envía.'));
  if (p.tipo === 'archivo') {
    const ver = crear('button', { className: 'enlace', textContent: 'Ver', title: `Abrir ${a.nombre}`, onclick: () => { const u = URL.createObjectURL(a.blob); window.open(u); setTimeout(() => URL.revokeObjectURL(u), 60000); } });
    return det.replaceChildren(crear('div', { className: 'fila' }, crear('span', { className: 'chico suave crece', textContent: `${a.nombre}, ${pesoLegible(a.tamano)}${p.como === 'documento' && a.clase !== 'documento' ? ', como documento' : ''}` }), ver));
  }
  const raras = variablesDesconocidas(p.texto, E.ajustes.datos), delCurso = datosQueFaltan(p.texto, valores, E.ajustes), burbuja = crear('div', { className: 'burbuja' });
  const deAjustes = variablesVacias(p.texto, valores).filter((v) => claveDe(v) !== 'nombre' && !delCurso.includes(v));
  burbuja.append(formatear(texto));
  const larga = texto.length > 280 || texto.split('\n').length > 7, todo = larga && crear('button', { className: 'enlace', textContent: 'Ver completo', onclick: () => { burbuja.classList.remove('larga'); todo.remove(); } });
  burbuja.classList.toggle('larga', larga);
  det.replaceChildren(burbuja, ...(larga ? [todo] : []),
    ...(deAjustes.length ? [nota('ojo', `Falta definir en Ajustes: ${deAjustes.join(', ')}.`)] : []),
    ...(delCurso.length ? [nota('mal', `Falta el dato {${delCurso.join('}, {')}} de este curso.`)] : []),
    ...(raras.length ? [nota('mal', `No existe la variable {${raras[0]}}. Corrígela en "Administrar cursos".`)] : []));
}
function pintarCurso() {
  const c = cursoDe(E.elegido);
  if (!c) { E.elegido = null; return; }
  poner($('c-nombre'), c.nombre);
  ponerFicha($('c-ficha'), c.nombre, 'curso');
  const { valores } = preparar(c, $('cliente').value);
  listar($('c-pasos'), c.pasos.filter((p) => p.activo), (p) => `${p.id} ${p.archivoId ?? ''} ${p.titulo}`, nuevoPaso, (e, p) => ponerPaso(e, p, c, valores));
}
const opciones = () => ({ apagados: [...E.apagados], extra: $('extra').value });
function pintarBoton() {
  const c = cursoDe(E.elegido), n = c ? preparar(c, $('cliente').value, opciones()).pasos.length : 0, listo = enlace.estado.situacion === 'listo' && !enlace.estado.activo;
  $('enviar').disabled = enviando || !n || !listo;
  $('encolar').disabled = !n || !listo;
  poner($('enviar'), !n ? 'No hay nada para enviar' : chat() ? `Enviar ${cuantos(n, 'mensaje', 'mensajes')} a ${chat().titulo}` : 'Abre un chat para enviar');
  $('c-grupo').hidden = !chat()?.colectivo;
  poner($('c-grupo'), `Este chat es ${chat()?.colectivo}. Lo recibirán todos sus miembros.`);
  const fecha = enviadosAlCliente().get(E.elegido);
  $('c-repetido').hidden = !fecha;
  if (fecha) poner($('c-repetido'), `Ya le enviaste este curso ${cuando(fecha)}.`);
}

// ---- Enviar ----
function fallar(texto) {
  if ($('v-curso').hidden) return avisar(texto, { tipo: 'mal' });
  $('c-error').textContent = texto;
  $('c-error').hidden = false;
  $('c-error').scrollIntoView({ block: 'nearest', behavior: 'smooth' });
}
async function enviar(id, { apagados, extra } = {}) {
  const curso = cursoDe(id), destino = chat();
  if (enviando || !curso || !destino) return;
  $('c-error').hidden = true;
  const { pasos, problema } = preparar(curso, $('cliente').value, { apagados, extra });
  if (problema) return fallar(problema);
  enviando = true;
  pintar();
  try {
    await mostrarWhatsApp();
    const nuevo = { id: nuevoId(), tabId: enlace.pestana.id, cursoId: curso.id, cursoNombre: curso.nombre, chat: destino, pasos, indice: 0, estado: 'enviando', error: null, pausaMs: E.ajustes.pausaSeg * 1000, latido: Date.now() };
    const r = await pedir({ t: 'iniciar', trabajo: nuevo });
    if (!r?.ok) return fallar(r?.error ?? 'WhatsApp Web no responde. Recarga la página y vuelve a intentar.');
    E.trabajo ??= nuevo;
    E.vista = 'cursos';
  } finally {
    enviando = false;
    pintar();
  }
}
// Un clic desde la lista: da unos segundos para arrepentirse.
const ESPERA = 2500;
function envioRapido(id) {
  const curso = cursoDe(id), destino = chat();
  if (!destino) return avisar('Abre primero el chat del cliente en WhatsApp Web.');
  if (enlace.estado.activo || enviando) return avisar('Espera a que termine el envío en curso.');
  const { problema } = preparar(curso, $('cliente').value);
  // Hay algo que conviene mirar antes: se abre el curso en vez de enviarlo.
  if (problema || destino.colectivo || enviadosAlCliente().has(id)) return abrirCurso(id, problema);
  cancelarCuenta();
  cuenta = setTimeout(() => { cancelarCuenta(); enviar(id); }, ESPERA);
  $('cuenta').firstChild.textContent = `Se envía ${curso.nombre} a ${destino.titulo}`;
  $('cuenta').style.setProperty('--ms', `${ESPERA}ms`);
  $('cuenta').hidden = false;
}
function cancelarCuenta(motivo = '') {
  clearTimeout(cuenta);
  cuenta = null;
  $('cuenta').hidden = true;
  if (motivo) avisar(motivo);
}
async function encolar(id, { igual = false, apagados, extra } = {}) {
  const curso = cursoDe(id), destino = chat();
  if (!destino) return avisar('Abre primero el chat del cliente en WhatsApp Web.');
  const { problema } = preparar(curso, $('cliente').value, { apagados, extra });
  if (problema) return abrirCurso(id, problema);
  const fecha = enviadosAlCliente().get(id);
  if (fecha && !igual) return avisar(`Ya le enviaste ${curso.nombre} ${cuando(fecha)}.`, { accion: 'Agregar igual', alHacer: () => encolar(id, { igual: true, apagados, extra }) });
  const r = await alFondo('agregar', { item: { chat: destino, cursoId: id, cursoNombre: curso.nombre, nombre: $('cliente').value, apagados, extra } });
  if (!r.ok) return avisar(r.error, { tipo: 'mal' });
  if (E.elegido) volver();
  avisar(`${destino.titulo} está en la cola con ${curso.nombre}.`, { accion: 'Deshacer', alHacer: () => alFondo('quitar', { id: r.id }) });
}
async function enviarCola() {
  await mostrarWhatsApp();
  const r = await pedir({ t: 'cola' });
  if (!r?.ok) return avisar(r?.error ?? 'WhatsApp Web no responde. Recarga la página y vuelve a intentar.', { tipo: 'mal' });
  callar();
  irA('cursos');
}

// ---- Envío en curso ----
const ROTULO = { pendiente: 'Pendiente', enviando: 'Enviando', enviado: 'Enviado', 'sin-confirmar': 'Salió, sin confirmar', error: 'No salió', dudoso: 'Revisar en el chat', omitido: 'Omitido' };
const SALIDOS = ['enviado', 'sin-confirmar', 'omitido'];
function pintarEnvio() {
  const t = E.trabajo, corte = interrumpido(), entre = colaCortada(), finCola = !!t.finCola, fin = t.estado === 'terminado' && (!t.cola || finCola);
  const paso = t.pasos[t.indice], hechos = t.pasos.filter((p) => SALIDOS.includes(p.estado)).length, faltan = enEspera(E.cola).length;
  const con = (e) => E.cola.items.filter((x) => x.estado === e).length;
  poner($('e-titulo'), finCola ? (faltan ? 'Cola detenida' : 'Cola terminada') : fin ? `${t.cursoNombre}: envío terminado` : t.cursoNombre);
  poner($('e-sub'), finCola ? [cuantos(con('listo'), 'cliente atendido', 'clientes atendidos'), con('fallo') && `${con('fallo')} con problemas`, faltan && `${faltan} esperando`].filter(Boolean).join(', ')
    : t.cola ? `Cliente ${t.cola.n} de ${t.cola.de}` : fin ? (t.ms ? `En ${cuantos(Math.max(1, Math.round(t.ms / 1000)), 'segundo', 'segundos')}` : '') : `Mensaje ${Math.min(t.indice + 1, t.pasos.length)} de ${t.pasos.length}`);

  const mal = !fin && (corte || entre || t.estado === 'pausado'), aro = $('e-aro'), clase = fin ? 'bien' : mal ? 'mal' : 'va';
  aro.style.setProperty('--a', fin ? 1 : (hechos + (t.estado === 'enviando' && !corte ? 0.35 : 0)) / t.pasos.length);
  if (aro.dataset.clase !== clase) { aro.dataset.clase = clase; aro.lastChild.replaceChildren(clase === 'va' ? icono('enviar') : icono(clase === 'bien' ? 'visto' : 'alerta')); }

  $('e-pasos').hidden = finCola;
  listar($('e-pasos'), t.pasos.map((p, i) => [p, i]), ([, i]) => t.id + i, () => crear('li', {}, crear('span', { className: 'punto' }), crear('span', { className: 'corta crece' }), crear('span')), (li, [p]) => {
    const e = corte && p.estado === 'enviando' ? 'dudoso' : p.estado;
    if (li.className === e) return;
    li.className = e;
    li.children[0].replaceChildren(...(['enviado', 'sin-confirmar'].includes(e) ? [icono('visto')] : ['error', 'dudoso'].includes(e) ? [icono('alerta')] : []));
    li.children[1].textContent = p.titulo;
    li.children[2].textContent = ROTULO[e] ?? e;
  });

  const dudas = !finCola && t.pasos.some((p) => p.estado === 'sin-confirmar'), duda = !fin && !entre && (paso?.estado === 'dudoso' || (corte && paso?.estado === 'enviando'));
  const nota = errorEnvio || (corte || entre ? 'El envío se interrumpió porque se recargó o cerró WhatsApp Web.' : t.estado === 'pausado' ? t.error : fin && dudas ? 'WhatsApp no mostró el check de algún mensaje. Dale una mirada al chat.' : '')
    + (duda ? ` ¿"${paso.titulo}" salió? Míralo en el chat antes de seguir.` : '');
  $('e-nota').hidden = !nota;
  poner($('e-nota'), nota);
  $('e-nota').className = 'nota ' + (fin ? 'ojo' : 'mal');

  const botones = [];
  const boton = (rotulo, fn, clase = '') => {
    const b = crear('button', { textContent: rotulo, className: clase });
    b.onclick = async () => { b.disabled = true; errorEnvio = ''; try { await fn(); pintar(); } finally { b.disabled = false; } };
    botones.push(b);
  };
  const otroChat = enlace.estado.situacion !== 'ocupado' && enlace.pestana && chat()?.titulo !== t.chat.titulo;
  if (finCola && faltan) boton(`Seguir con ${faltan === 1 ? 'el que falta' : `los ${faltan} que faltan`}`, seguirCola, 'principal');
  if (fin) boton('Listo', cerrarEnvio, finCola && faltan ? '' : 'principal');
  else if (entre) boton('Seguir con los demás', () => saltarCliente('listo'), 'principal');
  else if (mal) {
    if (duda) {
      boton('Sí salió, continuar', () => seguir('enviado'), 'principal');
      boton('No salió, reintentar', () => seguir());
    } else {
      boton(corte ? 'Continuar' : 'Reintentar', () => seguir(), 'principal');
      boton('Omitir paso', () => seguir('omitido'));
    }
    if (otroChat && !t.cola) boton('Abrir su chat', () => abrirChat(t.chat));
    if (t.cola) boton('Saltar este cliente', () => saltarCliente('fallo'));
    boton('Cancelar envío', cerrarEnvio, 'peligro');
  } else boton('Detener', () => pedir({ t: 'detener' }));
  // Solo se cambian los botones cuando cambia algo, para no perder un clic en curso.
  const firma = [t.id, t.latido, ...botones.map((b) => b.textContent)].join();
  if ($('e-acciones').dataset.firma !== firma) { $('e-acciones').replaceChildren(...botones); $('e-acciones').dataset.firma = firma; }

  $('e-cola').hidden = !t.cola;
  if (t.cola) {
    poner($('e-cola').firstElementChild, finCola ? 'Cómo quedó cada uno' : 'Todos los de la cola');
    pintarClientes($('e-cola').lastElementChild, E.cola.items);
  }
}
const NO_RESPONDE = 'WhatsApp Web no responde. Ábrelo o recarga la página, y vuelve a intentar.';
async function seguir(saltar) {
  await mostrarWhatsApp();
  const r = await pedir({ t: 'continuar', saltar });
  if (!r?.ok) errorEnvio = r?.error ?? NO_RESPONDE;
}
async function seguirCola() {
  await mostrarWhatsApp();
  const r = await pedir({ t: 'cola' });
  if (!r?.ok) errorEnvio = r?.error ?? NO_RESPONDE;
}
// Deja a este cliente como está y sigue con el que viene.
async function saltarCliente(estado) {
  const t = E.trabajo, enviados = t.pasos.filter((p) => SALIDOS.includes(p.estado) && p.estado !== 'omitido').length;
  await alFondo('cerrar', { anterior: { id: t.cola.id, estado, detalle: estado === 'listo' ? '' : enviados ? `Le llegaron ${enviados} de ${t.pasos.length} mensajes.` : 'Lo saltaste.' } });
  if (enEspera(E.cola).length) return seguirCola();
  await chrome.storage.local.set({ trabajo: { ...t, estado: 'terminado', finCola: true, latido: Date.now() } });
}
async function cerrarEnvio() {
  const t = E.trabajo;
  if (t?.cola) {
    if (!t.finCola) {
      const enviados = t.pasos.filter((p) => ['enviado', 'sin-confirmar', 'dudoso'].includes(p.estado)).length;
      await alFondo('cerrar', { anterior: { id: t.cola.id, estado: enviados ? 'fallo' : 'espera', detalle: enviados ? `Lo cancelaste después de enviarle ${enviados} de ${t.pasos.length} mensajes.` : '' } });
    }
    await alFondo('limpiar');
  }
  await chrome.storage.local.remove('trabajo');
  E.trabajo = null;
  E.elegido = null;
  errorEnvio = '';
  $('extra').value = '';
  if (t?.cola && E.cola.items.length) E.vista = 'cola';
}
async function abrirChat(c) {
  await mostrarWhatsApp();
  const r = await pedir({ t: 'abrir', chat: c });
  if (!r?.ok) avisar(r?.error ?? NO_RESPONDE, { tipo: 'mal' });
}

// ---- Teclado ----
// Con el panel activo: escribir busca, las flechas eligen, Enter abre, Ctrl+Enter envía y Esc vuelve.
document.addEventListener('keydown', (e) => {
  const enTexto = e.target.matches?.('input:not([type=checkbox]), textarea'), enLista = !$('v-lista').hidden, enCurso = !$('v-curso').hidden;
  if (e.key === 'Escape') {
    if (cuenta) cancelarCuenta('Envío cancelado.');
    else if (enLista && $('buscar').value) { $('buscar').value = ''; resaltado = null; pintarLista(); }
    else if (enCurso) volver();
    else return;
    e.preventDefault();
  } else if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) {
    if (enCurso && !$('enviar').disabled) enviar(E.elegido, opciones());
    else if (enLista && resaltado) envioRapido(resaltado);
    else if (enLista && sinDuda(E.sugeridos)) envioRapido(sinDuda(E.sugeridos).id);
  } else if (enLista && (e.key === 'ArrowDown' || e.key === 'ArrowUp')) {
    const ids = filtrados().map((c) => c.id), i = ids.indexOf(resaltado) + (e.key === 'ArrowDown' ? 1 : -1);
    resaltado = ids[Math.min(ids.length - 1, Math.max(0, i))] ?? null;
    pintarLista();
    $('lista').querySelector('.resaltada')?.scrollIntoView({ block: 'nearest' });
    e.preventDefault();
  } else if (enLista && e.key === 'Enter' && resaltado && (e.target === $('buscar') || e.target === document.body)) abrirCurso(resaltado);
  else if (enLista && !enTexto && e.key.length === 1 && e.key !== ' ' && !e.ctrlKey && !e.altKey && !e.metaKey) $('buscar').focus();
});
// Los atajos que funcionan desde WhatsApp llegan por aquí, con el panel ya abierto.
async function atenderAtajo(atajo) {
  if (!atajo || Date.now() - atajo.fecha > 8000) return;
  await chrome.storage.session.remove('atajo');
  const fin = Date.now() + 3000;
  while (!chat() && Date.now() < fin) await new Promise((r) => setTimeout(r, 100));
  if (!chat()) return avisar('Abre primero el chat del cliente en WhatsApp Web.');
  const curso = sinDuda(E.sugeridos);
  if (!curso) { if (!E.trabajo) irA('cursos'); return avisar('No está claro qué curso pide. Elígelo en la lista.'); }
  return atajo.orden === 'encolar' ? encolar(curso.id) : envioRapido(curso.id);
}

// ---- Diagnóstico ----
$('diag').onclick = async () => {
  const ul = $('diag-res');
  ul.replaceChildren(crear('li', { textContent: 'Revisando…' }));
  $('diag').disabled = true;
  // Se trae WhatsApp al frente: Chrome puede demorar o no abrir la vista previa en una pestaña oculta.
  await mostrarWhatsApp();
  const d = await pedir({ t: 'diagnostico' });
  $('diag').disabled = false;
  $('diag-copiar').hidden = !d?.piezas;
  $('diag-copiar').textContent = 'Copiar informe';
  if (!d?.piezas) return ul.replaceChildren(crear('li', { textContent: d?.error ?? 'WhatsApp Web no está abierto o no responde.' }));
  const dice = (ok) => (ok === null ? 'sin revisar' : ok ? 'reconocido' : 'no encontrado');
  ul.replaceChildren(...Object.entries(d.piezas).map(([k, ok]) => crear('li', { className: ok ? 'si' : ok === null ? 'suave' : 'no', textContent: `${k}: ${dice(ok)}` })));
  $('diag-copiar').onclick = async () => {
    await navigator.clipboard.writeText(JSON.stringify({ version: chrome.runtime.getManifest().version, ...d }, null, 1));
    $('diag-copiar').textContent = 'Copiado';
  };
};

// ---- Arranque ----
async function cargar() {
  [E.cursos, E.archivos, E.ajustes] = await Promise.all([listarCursos(), listarArchivos(), leerAjustes()]);
  E.sugeridos = sugerir(enlace.estado.escribio, visibles());
  if (E.elegido) pintarCurso();
  pintar();
}
$('volver').append(icono('volver'));
$('editar').append(icono('editar'));
$('administrar').prepend(icono('editar'));
$('encolar').prepend(icono('cola'));
$('buscar').before(icono('buscar'));
$('hoy-excel').prepend(icono('guardar'));
$('pestanas').onclick = (e) => { const v = e.target.closest('button')?.dataset.vista; if (v) irA(v); };
$('buscar').oninput = () => { resaltado = null; pintarLista(); };
$('volver').onclick = volver;
$('v-lista').addEventListener('animationend', (e) => { if (e.target === $('v-lista')) $('v-lista').classList.remove('de-vuelta'); });
$('cliente').oninput = () => pintarCurso();
$('extra').oninput = pintarBoton;
$('enviar').onclick = () => enviar(E.elegido, opciones());
$('encolar').onclick = () => encolar(E.elegido, opciones());
$('cuenta').children[1].onclick = () => cancelarCuenta('Envío cancelado.');
$('cola-enviar').onclick = enviarCola;
$('editar').onclick = async () => { await chrome.storage.session.set({ editar: E.elegido }); chrome.runtime.openOptionsPage(); };
$('administrar').onclick = $('sin-cursos').children[1].onclick = () => chrome.runtime.openOptionsPage();
addEventListener('abrir-chat', (e) => abrirChat(e.detail));
canal.addEventListener('message', cargar);
chrome.storage.local.onChanged.addListener((c) => {
  if (c.trabajo) E.trabajo = c.trabajo.newValue ?? null;
  if (c.historial) E.historial = c.historial.newValue ?? [];
  if (c.cola) E.cola = c.cola.newValue ?? { items: [] };
  if (c.trabajo || c.historial || c.cola) pintar();
});
chrome.storage.session.onChanged.addListener((c) => atenderAtajo(c.atajo?.newValue));
({ trabajo: E.trabajo = null, historial: E.historial = [], cola: E.cola = { items: [] } } = await chrome.storage.local.get(['trabajo', 'historial', 'cola']));
await cargar();
await iniciarEnlace(alCambiarLaPagina, () => (E.trabajo && E.trabajo.estado !== 'terminado' ? E.trabajo.tabId : null));
atenderAtajo((await chrome.storage.session.get('atajo')).atajo);
