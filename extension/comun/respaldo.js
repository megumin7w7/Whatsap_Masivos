import { crearZip, leerZip } from './zip.js';
import { listarCursos, listarArchivos, incorporar, nuevoId, leerAjustes, guardarAjustes } from './almacen.js';
import { claveDe } from './textos.js';

const FORMATO = 'envio-cursos';
const carpeta = (s) => s.normalize('NFC').replace(/[\\/:*?"<>|\u0000-\u001f.]/g, ' ').replace(/\s+/g, ' ').trim().slice(0, 60) || 'curso';

/** Con `ids` guarda solo esos cursos, para compartirlos; eso no cuenta como respaldo. */
export async function exportar(ids = null) {
  const [todos, archivos, ajustes] = [await listarCursos(), await listarArchivos(), await leerAjustes()], cursos = todos.filter((c) => !ids || ids.includes(c.id));
  const entradas = [], fichas = [], vistos = new Set();
  for (const [i, c] of cursos.entries()) {
    for (const p of c.pasos) {
      const a = p.archivoId && archivos.get(p.archivoId);
      if (!a || vistos.has(a.id)) continue;
      vistos.add(a.id);
      const ruta = `${String(i + 1).padStart(2, '0')} ${carpeta(c.nombre)}/${vistos.size}-${a.nombre}`;
      const { blob, ...ficha } = a;
      fichas.push({ ...ficha, ruta });
      entradas.push({ nombre: ruta, blob });
    }
  }
  const { asesor, centro, pausaSeg, limiteVideoMB, datos: nombresDeDatos } = ajustes;
  const datos = { formato: FORMATO, version: 1, fecha: new Date().toISOString(), ajustes: { asesor, centro, pausaSeg, limiteVideoMB, datos: nombresDeDatos }, cursos, archivos: fichas };
  entradas.unshift({ nombre: 'catalogo.json', blob: new Blob([JSON.stringify(datos, null, 2)]) });
  const zip = await crearZip(entradas);
  if (!ids) await guardarAjustes({ ultimoRespaldo: Date.now() });
  return zip;
}

export async function leerRespaldo(file) {
  const zip = await leerZip(file);
  const ruta = [...zip.keys()].find((k) => k === 'catalogo.json' || k.endsWith('/catalogo.json'));
  if (!ruta) throw new Error('Ese ZIP no es un respaldo de esta extensión (falta catalogo.json).');
  const base = ruta.slice(0, -'catalogo.json'.length);
  let datos;
  try { datos = JSON.parse(await zip.get(ruta).text()); } catch { throw new Error('El catálogo del respaldo está dañado.'); }
  if (datos.formato !== FORMATO || !Array.isArray(datos.cursos) || !Array.isArray(datos.archivos)) throw new Error('Ese ZIP no es un respaldo de esta extensión.');
  if (datos.version > 1) throw new Error('El respaldo es de una versión más nueva. Actualiza la extensión en esta PC.');

  // Identificadores nuevos: así importar dos veces nunca pisa un curso existente.
  const ids = new Map(), archivos = [];
  for (const f of datos.archivos) {
    const blob = zip.get(base + f.ruta);
    if (!blob) throw new Error(`Falta "${f.ruta}" dentro del respaldo.`);
    const id = nuevoId();
    ids.set(f.id, id);
    archivos.push({ id, nombre: String(f.nombre), tipo: String(f.tipo), clase: String(f.clase), tamano: blob.size, video: f.video ?? null, mensajes: Array.isArray(f.mensajes) ? f.mensajes.map(String) : [], convertible: f.convertible === true, origen: f.origen ?? null, blob: new Blob([blob], { type: String(f.tipo) }) });
  }
  const cursos = datos.cursos.map((c) => ({
    id: nuevoId(), nombre: String(c.nombre ?? 'Curso'), activo: c.activo !== false, creado: Date.now(),
    categoria: String(c.categoria ?? ''), claves: (Array.isArray(c.claves) ? c.claves : []).map(String),
    datos: Object.fromEntries(Object.entries(c.datos ?? {}).map(([k, v]) => [claveDe(k), String(v ?? '')])),
    pasos: (Array.isArray(c.pasos) ? c.pasos : []).filter((p) => p.tipo === 'texto' || p.tipo === 'archivo').map((p) => ({
      id: nuevoId(), tipo: p.tipo, titulo: String(p.titulo ?? ''), activo: p.activo !== false,
      ...(p.tipo === 'texto' ? { texto: String(p.texto ?? '') } : { archivoId: ids.get(p.archivoId) ?? null, como: p.como === 'documento' ? 'documento' : 'auto' }),
    })),
  }));
  const ajustes = datos.ajustes ?? {};
  return { cursos, archivos, ajustes: { ...ajustes, datos: (Array.isArray(ajustes.datos) ? ajustes.datos : []).map(String) }, fecha: datos.fecha };
}

export async function importar(r, modo) {
  await incorporar(r.cursos, r.archivos, modo);
  // Los datos propios que traen esos cursos ({precio}, {inicio}…) también pasan a existir aquí.
  const { datos } = await leerAjustes(), hay = new Set(datos.map(claveDe)), faltan = r.ajustes.datos.filter((d) => !hay.has(claveDe(d)));
  if (faltan.length) await guardarAjustes({ datos: [...datos, ...faltan] });
}
