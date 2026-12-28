import { leerArchivo } from './comun/almacen.js';

chrome.sidePanel.setPanelBehavior({ openPanelOnActionClick: true }).catch(console.error);
chrome.runtime.onInstalled.addListener(({ reason }) => {
  if (reason === 'install') chrome.tabs.create({ url: chrome.runtime.getURL('cursos/cursos.html') });
});

const TROZO = 3 * 1024 * 1024;
function aBase64(bytes) {
  if (bytes.toBase64) return bytes.toBase64();
  let s = '';
  for (let i = 0; i < bytes.length; i += 0x8000) s += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
  return btoa(s);
}

// WhatsApp Web pide el archivo por partes: un solo mensaje grande excedería el máximo de Chrome.
chrome.runtime.onMessage.addListener((m, origen, responder) => {
  if (origen.id !== chrome.runtime.id || m?.t !== 'trozo') return;
  (async () => {
    const a = await leerArchivo(m.id);
    if (!a) return { error: 'El archivo ya no está en el catálogo. Vuelve a elegir el curso.' };
    const parte = a.blob.slice(m.n * TROZO, (m.n + 1) * TROZO);
    return { datos: aBase64(new Uint8Array(await parte.arrayBuffer())), total: Math.ceil(a.blob.size / TROZO), nombre: a.nombre, tipo: a.tipo, tamano: a.blob.size };
  })().then(responder, () => responder({ error: 'No se pudo leer el archivo guardado. Vuelve a subirlo en "Administrar cursos".' }));
  return true;
});
