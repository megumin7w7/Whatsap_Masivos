// Enlace con la pestaña de WhatsApp Web. La página avisa cuando cambia el chat: el panel no tiene que preguntar.
const URL_WA = 'https://web.whatsapp.com/';
const SIN_PESTANA = { situacion: 'sin-pestana', chat: null, escribio: [], activo: false };
const CARGANDO = { ...SIN_PESTANA, situacion: 'cargando' };

export const enlace = { pestana: null, estado: SIN_PESTANA };
let alCambiar = () => {}, preferida = () => null, puerto = null, turno = Promise.resolve();

async function buscarPestana() {
  // Un envío en curso se sigue en la pestaña donde empezó, aunque haya otra de WhatsApp abierta.
  const suya = preferida() && (await chrome.tabs.get(preferida()).catch(() => null));
  if (suya?.url?.startsWith(URL_WA)) return suya;
  const [activa] = await chrome.tabs.query({ active: true, currentWindow: true, url: URL_WA + '*' });
  if (activa) return activa;
  const todas = await chrome.tabs.query({ url: URL_WA + '*' });
  return todas.find((t) => t.active) ?? todas[0] ?? null;
}

function cambiar(estado) {
  enlace.estado = estado;
  alCambiar(estado);
}
// La pestaña ya estaba abierta cuando se instaló o actualizó la extensión: todavía no tiene su parte.
const poner = (tabId) => chrome.scripting.executeScript({ target: { tabId }, files: chrome.runtime.getManifest().content_scripts[0].js });

// Una pestaña congelada por Chrome puede no contestar nunca: no se la espera para siempre.
const conLimite = (promesa, ms = 4000) => Promise.race([promesa, new Promise((ok) => setTimeout(ok, ms, false))]);

// Resuelve true si la página contestó.
function conectar(tabId) {
  return new Promise((ok) => {
    const p = chrome.tabs.connect(tabId, { name: 'panel', frameId: 0 });
    p.onMessage.addListener((estado) => { puerto = p; ok(true); cambiar(estado); });
    p.onDisconnect.addListener(() => {
      void chrome.runtime.lastError; // no hay nadie del otro lado
      ok(false);
      if (puerto !== p) return;
      puerto = null; // la página se recargó o se cerró
      cambiar(CARGANDO);
      revisar();
    });
  });
}
async function enlazar() {
  const antes = enlace.pestana?.id, pestana = await buscarPestana();
  enlace.pestana = pestana;
  if (pestana && puerto && antes === pestana.id) return;
  if (puerto) { const viejo = puerto; puerto = null; viejo.disconnect(); }
  if (!pestana) { if (enlace.estado !== SIN_PESTANA) cambiar(SIN_PESTANA); return; }
  if (await conLimite(conectar(pestana.id))) return;
  if (pestana.status === 'complete' && (await conLimite(poner(pestana.id).then(() => true, () => false))) && (await conLimite(conectar(pestana.id)))) return;
  if (enlace.estado !== CARGANDO) cambiar(CARGANDO);
}
/** Vuelve a ver cuál es la pestaña de WhatsApp y si sigue enlazada. */
export function revisar() {
  turno = turno.then(enlazar).catch(console.error);
  return turno;
}

/** Le pide algo a la página. Devuelve null si no hay quien responda. */
export async function pedir(m) {
  await revisar();
  if (!enlace.pestana || !puerto) return null;
  return chrome.tabs.sendMessage(enlace.pestana.id, m, { frameId: 0 }).catch(() => null);
}
// Se trae WhatsApp al frente: se ve lo que sale y Chrome no lo pone en pausa por estar oculto.
export async function mostrarWhatsApp() {
  if (!enlace.pestana) return;
  await chrome.tabs.update(enlace.pestana.id, { active: true }).catch(() => {});
  await chrome.windows.update(enlace.pestana.windowId, { focused: true }).catch(() => {});
}
export const abrirWhatsApp = () => chrome.tabs.create({ url: URL_WA });
export const recargarWhatsApp = () => enlace.pestana && chrome.tabs.reload(enlace.pestana.id);

/** @param alCambio recibe el estado de la página. @param pestanaDelEnvio devuelve el id de la pestaña de un envío en curso, o null. */
export function iniciarEnlace(alCambio, pestanaDelEnvio) {
  alCambiar = alCambio;
  preferida = pestanaDelEnvio;
  chrome.tabs.onActivated.addListener(revisar);
  chrome.tabs.onRemoved.addListener((id) => { if (id === enlace.pestana?.id) revisar(); });
  chrome.tabs.onUpdated.addListener((id, cambio, pestana) => {
    if ((cambio.status || cambio.url) && (id === enlace.pestana?.id || pestana.url?.startsWith(URL_WA))) revisar();
  });
  document.addEventListener('visibilitychange', () => { if (!document.hidden) revisar(); });
  setInterval(() => { if (!document.hidden) revisar(); }, 5000); // por si se perdió algún aviso
  return revisar();
}
