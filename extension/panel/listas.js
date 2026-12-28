// Las pestañas "Cola" y "Hoy".
import { enEspera } from '../comun/cola.js';
import { cuantos } from '../comun/textos.js';
import { icono } from '../comun/iconos.js';
import { crearExcel, bajar, fechaDeArchivo } from '../comun/excel.js';
import { $, crear, botonIcono, listar, poner, ficha, ponerFicha, avisar } from '../comun/dom.js';
import { E, deHoy, demoraDeCola, enMarcha } from './estado.js';

/** Cambia la cola. La guarda el servicio de la extensión; el panel se entera por el almacenamiento. */
export const alFondo = (op, datos = {}) => chrome.runtime.sendMessage({ t: 'cola', op, ...datos }).catch(() => ({ error: 'No se pudo cambiar la cola. Vuelve a intentar.' }));

const ESTADO = { espera: 'Esperando', enviando: 'En turno', listo: 'Enviado', fallo: 'Con problemas' };
const abrir = (chat) => dispatchEvent(new CustomEvent('abrir-chat', { detail: chat }));

function nuevoCliente() {
  return crear('li', {}, ficha(''), crear('div', { className: 'crece' }, crear('b', { className: 'corta' }), crear('span', { className: 'chico suave corta' }), crear('span', { className: 'chico mal' })), crear('span', { className: 'final' }));
}
/** Clientes de la cola, cada uno con su estado. */
export function pintarClientes(ul, items) {
  listar(ul, items, (x) => x.id, nuevoCliente, (li, x) => {
    const [f, centro, final] = li.children, [nombre, curso, detalle] = centro.children;
    ponerFicha(f, x.chat.titulo);
    poner(nombre, x.chat.titulo);
    poner(curso, x.cursoNombre);
    poner(detalle, x.estado === 'fallo' ? x.detalle : '');
    if (final.dataset.estado === x.estado) return;
    final.dataset.estado = li.className = x.estado;
    final.title = ESTADO[x.estado];
    const quitar = botonIcono('cerrar', `Quitar a ${x.chat.titulo} de la cola`, { onclick: () => alFondo('quitar', { id: x.id }) });
    final.replaceChildren(...{
      espera: [quitar],
      enviando: [crear('span', { className: 'rueda', role: 'img', 'aria-label': 'En turno' })],
      listo: [icono('visto')],
      fallo: [botonIcono('abrir', `Abrir el chat de ${x.chat.titulo}`, { onclick: () => abrir(x.chat) }), botonIcono('deshacer', 'Volver a ponerlo en la cola', { onclick: () => alFondo('reponer', { id: x.id }) }), quitar],
    }[x.estado]);
    if (x.estado === 'listo') final.firstChild.classList.add('traza');
  });
}

export function pintarCola() {
  const { items } = E.cola, esperan = enEspera(E.cola), malos = items.filter((x) => x.estado === 'fallo').length, andando = enMarcha();
  $('cola-llena').hidden = !items.length;
  $('cola-vacia').hidden = items.length > 0;
  if (!items.length) return;
  poner($('cola-titulo'), esperan.length ? cuantos(esperan.length, 'cliente esperando', 'clientes esperando') : andando ? 'Enviando al último' : 'Nadie espera');
  poner($('cola-tiempo'), esperan.length ? `Tomará ${demoraDeCola(esperan)}` : malos ? `${cuantos(malos, 'cliente tuvo', 'clientes tuvieron')} un problema` : '');
  $('cola-enviar').hidden = !esperan.length;
  $('cola-enviar').disabled = andando || (!!E.trabajo && E.trabajo.estado !== 'terminado');
  poner($('cola-enviar'), $('cola-enviar').disabled ? 'Hay un envío en curso' : esperan.length === 1 ? `Enviar a ${esperan[0].chat.titulo}` : `Enviar a los ${esperan.length}, uno tras otro`);
  $('cola-vaciar').hidden = andando;
  pintarClientes($('cola-lista'), items);
}
$('cola-vaciar').onclick = async () => {
  const antes = E.cola.items.filter((x) => x.estado !== 'listo');
  await alFondo('limpiar', { todo: true });
  if (antes.length) avisar('Se vació la cola.', { accion: 'Deshacer', alHacer: async () => { for (const item of antes) await alFondo('agregar', { item }); } });
};

export function pintarHoy() {
  const envios = deHoy().reverse(), clientes = new Set(envios.map((h) => h.chat.titulo)).size, porCurso = new Map();
  for (const h of envios) porCurso.set(h.cursoNombre, (porCurso.get(h.cursoNombre) ?? 0) + 1);
  poner($('hoy-titulo'), envios.length ? `Hoy atendiste a ${cuantos(clientes, 'cliente', 'clientes')}` : 'Hoy todavía no envías nada');
  listar($('hoy-cursos'), [...porCurso].sort((a, b) => b[1] - a[1]), ([c]) => c, () => crear('span', { className: 'chip' }), (e, [c, n]) => poner(e, `${c}: ${n}`));
  listar($('hoy-lista'), envios, (h) => h.id, nuevoCliente, (li, h) => {
    const [f, centro, final] = li.children, [nombre, curso, detalle] = centro.children;
    ponerFicha(f, h.chat.titulo);
    poner(nombre, h.chat.titulo);
    poner(curso, `${h.cursoNombre}, ${new Date(h.fecha).toLocaleTimeString('es-PE', { hour: 'numeric', minute: '2-digit' })}`);
    poner(detalle, h.enviados < h.total ? `Salieron ${h.enviados} de ${h.total}` : '');
    if (!final.children.length) final.append(botonIcono('abrir', `Abrir el chat de ${h.chat.titulo}`, { onclick: () => abrir({ titulo: h.chat.titulo }) }));
  });
  $('hoy-excel').hidden = !E.historial.length;
}
$('hoy-excel').onclick = async () => {
  const filas = [...E.historial].sort((a, b) => a.fecha - b.fecha).map((h) => [new Date(h.fecha), h.chat.titulo, h.cursoNombre, h.enviados, h.total, h.segundos ?? '']);
  bajar(await crearExcel('Envíos', [{ titulo: 'Fecha y hora', ancho: 18 }, { titulo: 'Cliente', ancho: 32 }, { titulo: 'Curso', ancho: 32 }, { titulo: 'Mensajes enviados', ancho: 19 }, { titulo: 'Mensajes del curso', ancho: 19 }, { titulo: 'Segundos', ancho: 11 }], filas), `envios-${fechaDeArchivo()}.xlsx`);
  avisar(`${cuantos(filas.length, 'envío', 'envíos')} en tu carpeta de descargas.`);
};
