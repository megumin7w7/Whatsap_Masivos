// Cola de clientes: a quién se le va a enviar qué curso. Solo el servicio de la extensión (fondo.js) la cambia, y de a un
// cambio por vez, para que el panel y la página de WhatsApp no se pisen.
import { listarCursos, leerArchivo, leerAjustes, nuevoId } from './almacen.js';
import { armarPasos, valoresDe, problemaDe } from './pasos.js';

export const LIMITE_COLA = 10;
export const enEspera = (cola) => (cola?.items ?? []).filter((x) => x.estado === 'espera');
// Entre un cliente y otro se espera un rato que varía, como haría una persona.
const DESCANSO = [3000, 7000];

const mismoEnvio = (a, b) => a.cursoId === b.cursoId && a.chat.titulo === b.chat.titulo && (!a.chat.huella?.length || !b.chat.huella?.length || a.chat.huella.some((x) => b.chat.huella.includes(x)));

async function armarTrabajo(item) {
  const curso = (await listarCursos()).find((c) => c.id === item.cursoId);
  if (!curso) return { problema: 'Este curso ya no existe.' };
  const ajustes = await leerAjustes(), archivos = new Map();
  for (const id of new Set(curso.pasos.map((p) => p.archivoId).filter(Boolean))) archivos.set(id, await leerArchivo(id));
  // Los textos se completan recién ahora: si se cambió el precio o pasó el mediodía, sale lo correcto.
  const valores = valoresDe(curso, item.nombre, ajustes), pasos = armarPasos(curso, archivos, valores, item);
  const problema = problemaDe(pasos, valores, ajustes);
  return problema ? { problema } : { cursoId: curso.id, cursoNombre: curso.nombre, pasos, pausaMs: ajustes.pausaSeg * 1000 };
}

function cerrarTurno(cola, anterior) {
  const item = anterior && cola.items.find((x) => x.id === anterior.id);
  if (!item) return;
  Object.assign(item, { estado: anterior.estado, detalle: anterior.detalle ?? '' });
}

const OPERACIONES = {
  agregar(cola, { item }) {
    if (item.chat.colectivo) return { error: `La cola es solo para clientes. ${item.chat.titulo} es ${item.chat.colectivo}.` };
    if (!item.chat.huella?.length && !item.chat.ids?.length) return { error: 'Este chat no tiene mensajes todavía. Envíale el curso directamente.' };
    if (cola.items.some((x) => x.estado === 'espera' && mismoEnvio(x, item))) return { error: `${item.chat.titulo} ya está en la cola con ${item.cursoNombre}.` };
    if (enEspera(cola).length >= LIMITE_COLA) return { error: `La cola admite ${LIMITE_COLA} clientes por vez. Envía estos y luego agrega más.` };
    cola.items = cola.items.filter((x) => !mismoEnvio(x, item)); // uno anterior, ya enviado o con problema
    cola.items.push({ ...item, id: nuevoId(), estado: 'espera', detalle: '', agregado: Date.now() });
    return { ok: true, id: cola.items.at(-1).id };
  },
  quitar(cola, { id }) {
    cola.items = cola.items.filter((x) => x.id !== id);
    return { ok: true };
  },
  reponer(cola, { id }) {
    const item = cola.items.find((x) => x.id === id && x.estado === 'fallo');
    if (item) Object.assign(item, { estado: 'espera', detalle: '' });
    return { ok: !!item };
  },
  // Quita lo que ya se envió. Los que tuvieron un problema quedan a la vista hasta que la persona decida.
  limpiar(cola, { todo = false } = {}) {
    cola.items = todo ? [] : cola.items.filter((x) => x.estado !== 'listo');
    return { ok: true };
  },
  empezar(cola, _, tabId) {
    this.limpiar(cola);
    // No debería haber ninguno a medio enviar. Si lo hay, no se repite: podría llegarle dos veces.
    for (const x of cola.items) if (x.estado === 'enviando') Object.assign(x, { estado: 'fallo', detalle: 'Quedó a medias. Mira su chat antes de enviarle de nuevo.' });
    return this.siguiente(cola, {}, tabId);
  },
  async siguiente(cola, { anterior }, tabId) {
    cerrarTurno(cola, anterior);
    let n = anterior?.n ?? 0;
    for (const item of enEspera(cola)) {
      n++;
      const { problema, ...trabajo } = await armarTrabajo(item);
      if (problema) { cerrarTurno(cola, { id: item.id, estado: 'fallo', detalle: problema }); continue; }
      item.estado = 'enviando';
      return {
        trabajo: {
          ...trabajo, id: nuevoId(), tabId, chat: item.chat, indice: 0, estado: 'enviando', error: null, latido: Date.now(),
          abrir: true, espera: anterior ? Math.round(DESCANSO[0] + Math.random() * (DESCANSO[1] - DESCANSO[0])) : 0,
          cola: { id: item.id, n, de: n + enEspera(cola).length },
        },
      };
    }
    return { fin: true };
  },
  // Anota cómo quedó un cliente, sin seguir con otro.
  cerrar(cola, { anterior }) {
    cerrarTurno(cola, anterior);
    return { ok: true };
  },
};

let turno = Promise.resolve();
export function operarCola(op, datos = {}, tabId = null) {
  const p = turno.then(async () => {
    if (!Object.hasOwn(OPERACIONES, op)) return { error: 'Orden desconocida.' };
    const { cola = { items: [] } } = await chrome.storage.local.get('cola');
    const r = await OPERACIONES[op](cola, datos, tabId);
    await chrome.storage.local.set({ cola });
    return r;
  });
  turno = p.catch(() => {});
  return p;
}
