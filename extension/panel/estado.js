// Lo que el panel sabe en este momento y lo que se deduce de eso. No dibuja nada.
import { armarPasos, valoresDe, problemaDe } from '../comun/pasos.js';
import { enlace } from './enlace.js';

export const E = {
  cursos: [], archivos: new Map(), ajustes: {}, historial: [], cola: { items: [] },
  trabajo: null,       // el envío en curso o el último, hasta que la persona lo cierra
  sugeridos: [],       // cursos que parece pedir el cliente del chat abierto
  vista: 'cursos',     // cursos, cola u hoy
  elegido: null,       // id del curso abierto
  apagados: new Set(), // pasos que no se enviarán esta vez
};

export const chat = () => enlace.estado.chat;
export const cursoDe = (id) => E.cursos.find((c) => c.id === id);
export const visibles = () => E.cursos.filter((c) => c.activo);

// Aquí no se comparan los mensajes a la vista: cambian al subir a leer mensajes antiguos y el cliente sigue siendo el mismo.
export const mismoCliente = (a, b) => globalThis.ECW_MISMO_CHAT(a && { ...a, huella: null }, b);

const DIA = 864e5, medianoche = () => new Date().setHours(0, 0, 0, 0);
export const deHoy = () => E.historial.filter((h) => h.fecha >= medianoche());
/** Último envío de cada curso al cliente del chat abierto. */
export function enviadosAlCliente() {
  const r = new Map();
  if (chat()) for (const h of E.historial) if (mismoCliente(h.chat, chat())) r.set(h.cursoId, h.fecha);
  return r;
}
export function cuando(fecha) {
  const d = new Date(fecha), hora = d.toLocaleTimeString('es-PE', { hour: 'numeric', minute: '2-digit' }), hoy = medianoche();
  return fecha >= hoy ? `hoy a las ${hora}` : fecha >= hoy - DIA ? `ayer a las ${hora}` : `el ${d.toLocaleDateString('es-PE', { day: 'numeric', month: 'short' })} a las ${hora}`;
}

/** Los mensajes que saldrían ahora y, si algo lo impide, por qué. */
export function preparar(curso, nombre, opciones) {
  const valores = valoresDe(curso, nombre, E.ajustes), pasos = armarPasos(curso, E.archivos, valores, opciones);
  return { valores, pasos, problema: problemaDe(pasos, valores, E.ajustes) };
}

/** Segundos que suele demorar un curso, según los últimos envíos. */
function demora(cursoId) {
  const con = E.historial.filter((h) => h.segundos && h.enviados === h.total), suyos = con.filter((h) => h.cursoId === cursoId);
  const muestra = (suyos.length ? suyos : con).slice(-5);
  return muestra.length ? muestra.reduce((s, h) => s + h.segundos, 0) / muestra.length : 30;
}
export function demoraDeCola(items) {
  const seg = items.reduce((s, x) => s + demora(x.cursoId), 0) + Math.max(0, items.length - 1) * 5;
  return seg < 60 ? 'menos de un minuto' : seg < 90 ? 'alrededor de un minuto' : `unos ${Math.round(seg / 60)} minutos`;
}

// ---- Envío en curso ----
const quieto = () => Date.now() - E.trabajo.latido > 4000;
/** Se está enviando ahora mismo. */
export const enMarcha = () => !!E.trabajo && enlace.estado.activo && !E.trabajo.finCola && (E.trabajo.estado === 'enviando' || !!E.trabajo.cola);
/** Quedó a medias porque se recargó o cerró WhatsApp Web. */
export const interrumpido = () => E.trabajo?.estado === 'enviando' && !enlace.estado.activo && quieto();
/** Lo mismo, pero justo entre un cliente de la cola y el siguiente. */
export const colaCortada = () => !!E.trabajo?.cola && E.trabajo.estado === 'terminado' && !E.trabajo.finCola && !enlace.estado.activo && quieto();
