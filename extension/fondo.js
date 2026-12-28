import { leerArchivo, leerAjustes } from './comun/almacen.js';
import { operarCola, enEspera } from './comun/cola.js';
import { cuantos } from './comun/textos.js';

chrome.sidePanel.setPanelBehavior({ openPanelOnActionClick: true }).catch(console.error);
chrome.runtime.onInstalled.addListener(({ reason }) => {
  if (reason === 'install') chrome.tabs.create({ url: chrome.runtime.getURL('cursos/cursos.html') });
});

// ---- Archivos y cola ----
const TROZO = 3 * 1024 * 1024;
function aBase64(bytes) {
  if (bytes.toBase64) return bytes.toBase64();
  let s = '';
  for (let i = 0; i < bytes.length; i += 0x8000) s += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
  return btoa(s);
}
// WhatsApp Web pide el archivo por partes: un solo mensaje grande excedería el máximo de Chrome.
async function darTrozo({ id, n }) {
  const a = await leerArchivo(id);
  if (!a) return { error: 'El archivo ya no está en el catálogo. Vuelve a elegir el curso.' };
  const parte = a.blob.slice(n * TROZO, (n + 1) * TROZO);
  return { datos: aBase64(new Uint8Array(await parte.arrayBuffer())), total: Math.ceil(a.blob.size / TROZO), nombre: a.nombre, tipo: a.tipo, tamano: a.blob.size };
}
chrome.runtime.onMessage.addListener((m, origen, responder) => {
  if (origen.id !== chrome.runtime.id) return;
  if (m?.t === 'trozo') darTrozo(m).then(responder, () => responder({ error: 'No se pudo leer el archivo guardado. Vuelve a subirlo en "Administrar cursos".' }));
  else if (m?.t === 'cola') operarCola(m.op, m, origen.tab?.id).then(responder, (e) => { console.error(e); responder({ error: 'No se pudo guardar la cola. Vuelve a intentar.' }); });
  else return;
  return true;
});

// ---- Avisos ----
// En el icono: el avance del envío o, si no hay ninguno, cuántos clientes esperan en la cola.
async function pintarIcono() {
  const { trabajo, cola } = await chrome.storage.local.get(['trabajo', 'cola']);
  const n = enEspera(cola).length;
  const [texto, color] = trabajo?.estado === 'pausado' ? ['!', '#c0392b']
    : trabajo?.estado === 'enviando' ? [trabajo.cola ? `${trabajo.cola.n}/${trabajo.cola.de}` : `${trabajo.indice + 1}/${trabajo.pasos.length}`, '#0f7a5f']
    : [n ? String(n) : '', '#a36a00'];
  await chrome.action.setBadgeBackgroundColor({ color });
  await chrome.action.setBadgeText({ text: texto });
}

async function whatsAppALaVista(tabId) {
  const pestana = await chrome.tabs.get(tabId).catch(() => null);
  const ventana = pestana?.active && (await chrome.windows.get(pestana.windowId).catch(() => null));
  return !!ventana?.focused;
}
// ¿Llegó a un punto en que la persona tiene que saberlo? En la cola, solo al final o si se detuvo.
const importa = (t) => !!t && (t.cola ? !!t.finCola || (t.estado === 'pausado' && !t.saltar) : t.estado !== 'enviando');
// Se avisa con una notificación solo si está en otra cosa.
async function notificar(trabajo) {
  if (!(await leerAjustes()).avisar || (await whatsAppALaVista(trabajo.tabId))) return;
  const { items = [] } = (await chrome.storage.local.get('cola')).cola ?? {}, con = (estado) => items.filter((x) => x.estado === estado).length;
  const [titulo, texto] = trabajo.estado === 'pausado' ? [`El envío a ${trabajo.chat.titulo} se detuvo`, trabajo.error]
    : trabajo.cola ? ['La cola terminó', `${cuantos(con('listo'), 'cliente atendido', 'clientes atendidos')}${con('fallo') ? `, ${con('fallo')} con problemas` : ''}.`]
    : ['Envío terminado', `${trabajo.cursoNombre} para ${trabajo.chat.titulo}.`];
  await chrome.notifications.create('envio', { type: 'basic', iconUrl: chrome.runtime.getURL('iconos/128.png'), title: titulo, message: texto || ' ' });
}
chrome.notifications.onClicked.addListener(async (id) => {
  chrome.notifications.clear(id);
  const { trabajo } = await chrome.storage.local.get('trabajo');
  const pestana = trabajo && (await chrome.tabs.update(trabajo.tabId, { active: true }).catch(() => null));
  if (pestana) await chrome.windows.update(pestana.windowId, { focused: true });
});
chrome.storage.local.onChanged.addListener((c) => {
  if (c.trabajo || c.cola) pintarIcono().catch(console.error);
  if (c.trabajo && importa(c.trabajo.newValue) && !importa(c.trabajo.oldValue)) notificar(c.trabajo.newValue).catch(console.error);
});
chrome.runtime.onStartup.addListener(() => pintarIcono());

// ---- Atajos de teclado ----
// El panel hace el trabajo: aquí se abre, si estaba cerrado, y se le deja el pedido.
chrome.commands.onCommand.addListener((orden, pestana) => {
  if (orden !== 'encolar' && orden !== 'enviar') return;
  chrome.sidePanel.open({ windowId: pestana.windowId }).catch(() => {}); // solo se puede abrir dentro del mismo gesto
  chrome.storage.session.set({ atajo: { orden, fecha: Date.now() } });
});
