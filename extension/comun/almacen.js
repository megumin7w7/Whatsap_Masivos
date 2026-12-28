// Catálogo de cursos y archivos, guardado en IndexedDB dentro de este Chrome.
const NOMBRE = 'envio-cursos';
const VERSION = 1;
let conexion;

export const canal = new BroadcastChannel('envio-cursos');
export const nuevoId = () => crypto.randomUUID();

function abrir() {
  conexion ??= new Promise((ok, mal) => {
    const p = indexedDB.open(NOMBRE, VERSION);
    p.onupgradeneeded = () => {
      const bd = p.result;
      if (!bd.objectStoreNames.contains('cursos')) bd.createObjectStore('cursos', { keyPath: 'id' });
      if (!bd.objectStoreNames.contains('archivos')) bd.createObjectStore('archivos', { keyPath: 'id' });
    };
    p.onsuccess = () => {
      const bd = p.result;
      bd.onversionchange = () => { bd.close(); conexion = undefined; };
      bd.onclose = () => { conexion = undefined; };
      ok(bd);
    };
    p.onerror = () => { conexion = undefined; mal(p.error); };
    p.onblocked = () => mal(new Error('Cierra las otras pestañas de la extensión y vuelve a intentar.'));
  });
  return conexion;
}

const pedido = (r) => new Promise((ok, mal) => { r.onsuccess = () => ok(r.result); r.onerror = () => mal(r.error); });

function traducir(e) {
  if (e?.name === 'QuotaExceededError') {
    return new Error('No queda espacio en el disco para guardar el archivo. Libera espacio y vuelve a intentar. No se cambió nada.');
  }
  return e ?? new Error('No se pudo guardar.');
}

// Todo lo que pasa dentro de `fn` se guarda completo o no se guarda nada.
async function transaccion(almacenes, modo, fn) {
  const bd = await abrir();
  // "strict" espera a que quede escrito en el disco: un corte de luz justo después de guardar no pierde el curso.
  const tx = bd.transaction(almacenes, modo, { durability: modo === 'readwrite' ? 'strict' : 'default' });
  const fin = new Promise((ok, mal) => {
    tx.oncomplete = () => ok();
    tx.onabort = () => mal(traducir(tx.error));
    tx.onerror = () => {};
  });
  let salida;
  try {
    salida = await fn(...almacenes.map((a) => tx.objectStore(a)));
  } catch (e) {
    try { tx.abort(); } catch { /* ya terminó */ }
    await fin.catch(() => {});
    throw traducir(e);
  }
  await fin;
  return salida;
}

export async function listarCursos() {
  const todos = await transaccion(['cursos'], 'readonly', (c) => pedido(c.getAll()));
  return todos.sort((a, b) => (a.orden ?? 0) - (b.orden ?? 0) || a.nombre.localeCompare(b.nombre, 'es'));
}

export const leerArchivo = (id) => transaccion(['archivos'], 'readonly', (a) => pedido(a.get(id)));

// Datos de los archivos sin cargar el contenido en memoria (Blob es solo una referencia).
export async function listarArchivos() {
  const lista = await transaccion(['archivos'], 'readonly', (a) => pedido(a.getAll()));
  return new Map(lista.map((a) => [a.id, a]));
}

const usados = (cursos) => new Set(cursos.flatMap((c) => c.pasos.map((p) => p.archivoId).filter(Boolean)));

async function limpiarHuerfanos(cursos, archivos) {
  const enUso = usados(await pedido(cursos.getAll()));
  for (const id of await pedido(archivos.getAllKeys())) if (!enUso.has(id)) archivos.delete(id);
}

export class ConflictoError extends Error {}

export async function guardarCurso(curso, archivosNuevos = [], { base, forzar = false } = {}) {
  const guardado = await transaccion(['cursos', 'archivos'], 'readwrite', async (cursos, archivos) => {
    const actual = await pedido(cursos.get(curso.id));
    if (!forzar && base !== undefined && (actual?.modificado ?? null) !== base) {
      throw new ConflictoError('Este curso se cambió o eliminó en otra pestaña.');
    }
    const listo = { ...curso, creado: actual?.creado ?? Date.now(), modificado: Math.max(Date.now(), (actual?.modificado ?? 0) + 1) };
    if (listo.orden === undefined) {
      const todos = await pedido(cursos.getAll());
      listo.orden = Math.max(-1, ...todos.map((c) => c.orden ?? 0)) + 1;
    }
    for (const a of archivosNuevos) archivos.put(a);
    cursos.put(listo);
    await limpiarHuerfanos(cursos, archivos);
    return listo;
  });
  await anotarCambio();
  canal.postMessage('cambio');
  return guardado;
}

export async function eliminarCurso(id) {
  await transaccion(['cursos', 'archivos'], 'readwrite', async (cursos, archivos) => {
    cursos.delete(id);
    await limpiarHuerfanos(cursos, archivos);
  });
  await anotarCambio();
  canal.postMessage('cambio');
}

export async function reordenar(ids) {
  await transaccion(['cursos'], 'readwrite', async (cursos) => {
    for (const [orden, id] of ids.entries()) {
      const c = await pedido(cursos.get(id));
      if (c) cursos.put({ ...c, orden });
    }
  });
  await anotarCambio();
  canal.postMessage('cambio');
}

export async function incorporar(cursosNuevos, archivosNuevos, reemplazar) {
  await transaccion(['cursos', 'archivos'], 'readwrite', async (cursos, archivos) => {
    let orden = 0;
    if (reemplazar) { cursos.clear(); archivos.clear(); }
    else orden = Math.max(-1, ...(await pedido(cursos.getAll())).map((c) => c.orden ?? 0)) + 1;
    for (const a of archivosNuevos) archivos.put(a);
    for (const c of cursosNuevos) cursos.put({ ...c, orden: orden++, modificado: Date.now() });
  });
  await anotarCambio();
  canal.postMessage('cambio');
}

export const AJUSTES_BASE = { asesor: '', centro: '', pausaSeg: 2, limiteVideoMB: 16, ultimoRespaldo: 0, ultimoCambio: 0 };
const anotarCambio = () => leerAjustes().then((a) => chrome.storage.local.set({ ajustes: { ...a, ultimoCambio: Date.now() } }));
export async function leerAjustes() {
  const { ajustes } = await chrome.storage.local.get('ajustes');
  return { ...AJUSTES_BASE, ...ajustes };
}
export async function guardarAjustes(cambios) {
  const ajustes = { ...(await leerAjustes()), ...cambios };
  await chrome.storage.local.set({ ajustes });
  canal.postMessage('cambio');
  return ajustes;
}
