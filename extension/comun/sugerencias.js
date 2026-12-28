// Qué curso pide el cliente, según lo que escribió. Todo se compara aquí, en la PC.
import { plano } from './textos.js';

// Palabras que no distinguen un curso de otro.
const COMUNES = new Set('a al con curso cursos taller diplomado programa especializacion clase clases de del e el en la las lo los para por que su un una y informacion info'.split(' '));
const NIVELES = new Set('basico basica intermedio avanzado avanzada intensivo inicial nivel i ii iii iv 1 2 3 4 virtual presencial online'.split(' '));
// Lo que viene después de estas palabras es lo que el cliente pide: "info de…", "el curso de…".
const PEDIDOS = new Set('curso cursos taller clase clases diplomado info informacion informes interesa interesado interesada sobre precio costo cuesta aprender estudiar llevar matricula'.split(' '));

const palabras = (t) => plano(t).match(/[\p{L}\p{N}]+[+#]*/gu) ?? [];

// Una letra de más, de menos o cambiada: "exel" por "excel".
function casiIgual(a, b) {
  if (Math.abs(a.length - b.length) > 1 || Math.max(a.length, b.length) < 5 || a[0] !== b[0]) return false;
  let i = 0;
  while (i < a.length && a[i] === b[i]) i++;
  if (a.length === b.length && i === a.length - 1) return false; // "corto" y "corte" son palabras distintas
  const largo = a.length >= b.length ? a : b, corto = largo === a ? b : a;
  return largo.slice(i + 1) === corto.slice(largo.length === corto.length ? i + 1 : i);
}
function parecido(a, b) {
  if (a === b) return 1;
  // "diseños" y "diseño", "contable" y "contables"
  if (Math.min(a.length, b.length) >= 5 && Math.abs(a.length - b.length) <= 2 && (a.startsWith(b) || b.startsWith(a))) return 0.95;
  return casiIgual(a, b) ? 0.8 : 0;
}
const mejor = (palabra, lista) => lista.reduce((m, x) => Math.max(m, parecido(palabra, x)), 0);

function preparar(curso) {
  const todas = palabras(curso.nombre), utiles = todas.filter((p) => !COMUNES.has(p));
  const fuertes = [...new Set(utiles.filter((p) => !NIVELES.has(p)))];
  return {
    curso, fuertes: fuertes.length ? fuertes : utiles, niveles: utiles.filter((p) => NIVELES.has(p)),
    junto: fuertes.join(''), // "power bi" también se escribe "powerbi"
    claves: (curso.claves ?? []).map((c) => palabras(c)).filter((c) => c.length),
  };
}

// Cuánto se parece lo que dice un mensaje al nombre de un curso: 0 si no lo menciona, 1 si lo nombra completo.
function coincidencia(c, mensaje, dichas) {
  // "auto cad" cuenta como "autocad": se prueban también las palabras de a dos.
  const juntas = mensaje.slice(1).map((p, i) => mensaje[i] + p), lista = [...mensaje, ...juntas];
  let r = 0;
  if (c.claves.some((clave) => clave.every((p) => mejor(p, lista) >= 0.8))) r = 1;
  else if (c.fuertes.length > 1 && mejor(c.junto, lista) >= 0.8) r = 1;
  else {
    const hallado = c.fuertes.map((p) => mejor(p, lista)), parte = hallado.reduce((s, x) => s + x, 0) / (hallado.length || 1);
    // La primera palabra suele ser la que da nombre al curso. Las demás ("digital", "datos") solo valen si las está pidiendo.
    if (hallado[0]) r = hallado[0] * (0.7 + 0.3 * parte);
    else if (parte >= 0.6) r = parte;
    else if (parte && mensaje.some((p, i) => mejor(p, c.fuertes) >= 0.8 && mensaje.slice(Math.max(0, i - 4), i).some((x) => PEDIDOS.has(x)))) r = 0.6;
  }
  if (!r) return 0;
  // El nivel desempata, aunque lo diga en otro mensaje: "info de excel", "el avanzado".
  if (c.niveles.some((p) => dichas.has(p))) return r + 0.2;
  return c.niveles.length && [...NIVELES].some((p) => p.length > 4 && dichas.has(p)) ? r - 0.1 : r;
}

function citar(texto, c) {
  const partes = texto.split(/(\s+)/), en = partes.findIndex((p) => palabras(p).some((x) => [...c.fuertes, ...c.claves.flat()].some((y) => parecido(x, y) >= 0.8)));
  const desde = Math.max(0, en - 8), cita = partes.slice(desde, desde + 26).join('').trim();
  return (desde > 0 ? '…' : '') + cita + (desde + 26 < partes.length ? '…' : '');
}

/**
 * @param {string[]} textos lo que escribió el cliente, del mensaje más antiguo al más nuevo
 * @returns {{curso: object, puntos: number, cita: string}[]} hasta 3, del más probable al menos
 */
export function sugerir(textos, cursos) {
  const preparados = cursos.map(preparar), dichas = new Set(textos.flatMap(palabras)), r = new Map();
  let edad = 0;
  // Se empieza por lo último que escribió. Cada mensaje anterior que nombra un curso pesa menos.
  for (const texto of [...textos].reverse()) {
    const mensaje = palabras(texto);
    let nombra = false;
    for (const c of preparados) {
      const puntos = coincidencia(c, mensaje, dichas) / (1 + 0.5 * edad);
      if (!puntos) continue;
      nombra = true;
      if (puntos > (r.get(c)?.puntos ?? 0)) r.set(c, { curso: c.curso, puntos, cita: citar(texto, c) });
    }
    if (nombra) edad++;
  }
  const lista = [...r.values()].sort((a, b) => b.puntos - a.puntos);
  return lista.filter((x) => x.puntos >= lista[0].puntos * 0.6).slice(0, 3);
}

/** El curso sugerido cuando no hay duda, o null. */
export const sinDuda = (sugeridos) => (sugeridos[0]?.puntos >= 0.55 && !(sugeridos[1]?.puntos > sugeridos[0].puntos - 0.12) ? sugeridos[0].curso : null);
