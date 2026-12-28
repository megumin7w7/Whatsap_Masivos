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

/** Guarda varios cursos de una vez: quedan todos o no queda ninguno. */
export async function guardarVarios(lista, archivosNuevos = []) {
  await transaccion(['cursos', 'archivos'], 'readwrite', async (cursos, archivos) => {
    const todos = await pedido(cursos.getAll());
    let orden = Math.max(-1, ...todos.map((c) => c.orden ?? 0)) + 1;
    for (const a of archivosNuevos) archivos.put(a);
    for (const c of lista) {
      const actual = todos.find((x) => x.id === c.id);
      cursos.put({ ...c, orden: c.orden ?? actual?.orden ?? orden++, creado: actual?.creado ?? Date.now(), modificado: Math.max(Date.now(), (actual?.modificado ?? 0) + 1) });
    }
    await limpiarHuerfanos(cursos, archivos);
  });
  await anotarCambio();
  canal.postMessage('cambio');
}

/**
 * Pone `archivo` en los pasos que cumplen `esEl(paso, curso)` y descarta el anterior si ya nadie lo usa.
 * Devuelve qué cursos cambiaron: Map de id a { antes, despues }, con su fecha de modificación.
 */
export async function cambiarArchivo(esEl, archivo) {
  const cambios = await transaccion(['cursos', 'archivos'], 'readwrite', async (cursos, archivos) => {
    const r = new Map();
    for (const c of await pedido(cursos.getAll())) {
      if (!c.pasos.some((p) => esEl(p, c))) continue;
      const despues = Math.max(Date.now(), (c.modificado ?? 0) + 1);
      cursos.put({ ...c, modificado: despues, pasos: c.pasos.map((p) => (esEl(p, c) ? { ...p, archivoId: archivo.id, como: 'auto' } : p)) });
      r.set(c.id, { antes: c.modificado ?? null, despues });
    }
    if (r.size) archivos.put(archivo);
    await limpiarHuerfanos(cursos, archivos);
    return r;
  });
  if (cambios.size) await anotarCambio();
  canal.postMessage('cambio');
  return cambios;
}

/** Elimina cursos y devuelve lo eliminado, para poder deshacerlo con guardarVarios(cursos, archivos). */
export async function eliminarCursos(ids) {
  const quitado = await transaccion(['cursos', 'archivos'], 'readwrite', async (cursos, archivos) => {
    const antes = await pedido(cursos.getAll()), fuera = antes.filter((c) => ids.includes(c.id)), quedan = usados(antes.filter((c) => !ids.includes(c.id)));
    const suyos = [];
    for (const id of usados(fuera)) if (!quedan.has(id)) { const a = await pedido(archivos.get(id)); if (a) suyos.push(a); }
    for (const c of fuera) cursos.delete(c.id);
    await limpiarHuerfanos(cursos, archivos);
    return { cursos: fuera, archivos: suyos };
  });
  await anotarCambio();
  canal.postMessage('cambio');
  return quitado;
}
export const eliminarCurso = (id) => eliminarCursos([id]);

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

const mismoNombre = (a, b) => a.trim().toLocaleLowerCase('es') === b.trim().toLocaleLowerCase('es');
/**
 * Trae cursos de un respaldo. modo: 'agregar' a los que hay, 'actualizar' los que se llaman igual y agregar el resto,
 * o 'reemplazar' todo.
 */
export async function incorporar(cursosNuevos, archivosNuevos, modo = 'agregar') {
  await transaccion(['cursos', 'archivos'], 'readwrite', async (cursos, archivos) => {
    if (modo === 'reemplazar') { cursos.clear(); archivos.clear(); }
    const hay = await pedido(cursos.getAll());
    let orden = Math.max(-1, ...hay.map((c) => c.orden ?? 0)) + 1;
    for (const a of archivosNuevos) archivos.put(a);
    for (const c of cursosNuevos) {
      const igual = modo === 'actualizar' && hay.find((x) => mismoNombre(x.nombre, c.nombre));
      cursos.put({ ...c, ...(igual ? { id: igual.id, creado: igual.creado } : {}), orden: igual ? igual.orden : orden++, modificado: Math.max(Date.now(), (igual?.modificado ?? 0) + 1) });
    }
    await limpiarHuerfanos(cursos, archivos);
  });
  await anotarCambio();
  canal.postMessage('cambio');
}

// datos: nombres de los datos propios de cada curso (precio, inicio…). avisar: notificación al terminar un envío.
export const AJUSTES_BASE = { asesor: '', centro: '', pausaSeg: 2, limiteVideoMB: 16, datos: [], avisar: true, ultimoRespaldo: 0, ultimoCambio: 0 };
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
