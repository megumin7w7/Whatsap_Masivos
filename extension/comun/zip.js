// ZIP mínimo para los respaldos: escribe sin comprimir y lee también los recomprimidos con Windows.
const TABLA = new Uint32Array(256).map((_, n) => { for (let k = 0; k < 8; k++) n = n & 1 ? 0xedb88320 ^ (n >>> 1) : n >>> 1; return n; });
async function crc32(blob) {
  let c = 0xffffffff;
  const lector = blob.stream().getReader();
  for (;;) {
    const { done, value } = await lector.read();
    if (done) break;
    for (let i = 0; i < value.length; i++) c = TABLA[(c ^ value[i]) & 255] ^ (c >>> 8);
  }
  return (c ^ 0xffffffff) >>> 0;
}
const LIMITE = 0xffffffff;

/** @param {{nombre:string, blob:Blob}[]} entradas */
export async function crearZip(entradas) {
  const partes = [], indice = [];
  let pos = 0;
  for (const { nombre, blob } of entradas) {
    const n = new TextEncoder().encode(nombre);
    const crc = await crc32(blob);
    const comun = new DataView(new ArrayBuffer(26));
    comun.setUint16(0, 20, true); comun.setUint16(2, 0x0800, true); comun.setUint16(4, 0, true);
    comun.setUint16(8, 0x21, true);
    comun.setUint32(10, crc, true); comun.setUint32(14, blob.size, true); comun.setUint32(18, blob.size, true);
    comun.setUint16(22, n.length, true);
    partes.push(new Uint8Array([0x50, 0x4b, 3, 4]), comun.buffer, n, blob);
    const cola = new DataView(new ArrayBuffer(14));
    cola.setUint32(10, pos, true);
    indice.push(new Uint8Array([0x50, 0x4b, 1, 2, 20, 0]), comun.buffer, new Uint8Array(cola.buffer).slice(0, 14), n);
    pos += 30 + n.length + blob.size;
    if (pos > LIMITE) throw new Error('El respaldo supera 4 GB. Convierte los videos para que pesen menos.');
  }
  const dir = new Blob(indice);
  const fin = new DataView(new ArrayBuffer(22));
  fin.setUint32(0, 0x06054b50, true);
  fin.setUint16(8, entradas.length, true); fin.setUint16(10, entradas.length, true);
  fin.setUint32(12, dir.size, true); fin.setUint32(16, pos, true);
  return new Blob([...partes, dir, fin.buffer], { type: 'application/zip' });
}

export async function leerZip(blob) {
  const malo = () => new Error('El archivo no es un respaldo válido o está incompleto.');
  const inicioCola = Math.max(0, blob.size - 65557);
  const cola = new DataView(await blob.slice(inicioCola).arrayBuffer());
  let f = cola.byteLength - 22;
  while (f >= 0 && cola.getUint32(f, true) !== 0x06054b50) f--;
  if (f < 0) throw malo();
  const total = cola.getUint16(f + 10, true), tam = cola.getUint32(f + 12, true), desde = cola.getUint32(f + 16, true);
  if (desde + tam > blob.size) throw malo();
  const d = new DataView(await blob.slice(desde, desde + tam).arrayBuffer());
  const salida = new Map();
  let p = 0;
  for (let i = 0; i < total; i++) {
    if (p + 46 > d.byteLength || d.getUint32(p, true) !== 0x02014b50) throw malo();
    const metodo = d.getUint16(p + 10, true), crc = d.getUint32(p + 16, true), comp = d.getUint32(p + 20, true);
    const ln = d.getUint16(p + 28, true), le = d.getUint16(p + 30, true), lc = d.getUint16(p + 32, true), pos = d.getUint32(p + 42, true);
    const nombre = new TextDecoder().decode(new Uint8Array(d.buffer, p + 46, ln)).replaceAll('\\', '/');
    p += 46 + ln + le + lc;
    if (nombre.endsWith('/')) continue;
    const cab = new DataView(await blob.slice(pos, pos + 30).arrayBuffer());
    if (cab.byteLength < 30) throw malo();
    const ini = pos + 30 + cab.getUint16(26, true) + cab.getUint16(28, true);
    let datos = blob.slice(ini, ini + comp);
    if (metodo === 8) datos = await new Response(datos.stream().pipeThrough(new DecompressionStream('deflate-raw'))).blob();
    else if (metodo !== 0) throw malo();
    if ((await crc32(datos)) !== crc) throw new Error(`El respaldo está dañado en "${nombre}".`);
    salida.set(nombre, datos);
  }
  return salida;
}
