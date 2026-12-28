export const VARIABLES = {
  nombre: 'Nombre del cliente',
  saludo: 'Buenos días, buenas tardes o buenas noches según la hora',
  curso: 'Nombre del curso',
  asesor: 'Tu nombre (se define en Ajustes)',
  centro: 'Nombre del centro (se define en Ajustes)',
};

// Sin tildes ni mayúsculas, para comparar y buscar.
export const plano = (t) => (t ?? '').normalize('NFD').replace(/\p{M}/gu, '').toLowerCase().trim();
// {Duración}, {duracion} y {DURACION} son el mismo dato.
export const claveDe = (nombre) => plano(nombre).replace(/[\s_]+/g, ' ');

export function saludoSegunHora(fecha = new Date()) {
  const h = fecha.getHours();
  return h >= 5 && h < 12 ? 'Buenos días' : h >= 12 && h < 19 ? 'Buenas tardes' : 'Buenas noches';
}

const NOMBRE = '[\\p{L}_][\\p{L}\\p{N}_ ]{0,29}?';
const PATRON = new RegExp(`\\{\\s*(${NOMBRE})\\s*\\}`, 'gu');
export const esNombreDeDato = (t) => new RegExp(`^${NOMBRE}$`, 'u').test(t.trim()) && !(claveDe(t) in VARIABLES);

const usadas = (texto) => [...new Set([...texto.matchAll(PATRON)].map((m) => m[1].trim()))];
/** Lo que está entre llaves y no es una variable ni uno de los `datos` definidos ({precio}, {inicio}…). */
export const variablesDesconocidas = (texto, datos = []) => {
  const claves = new Set([...Object.keys(VARIABLES), ...datos.map(claveDe)]);
  return usadas(texto).filter((v) => !claves.has(claveDe(v)));
};
/** Variables que el texto usa y para las que `valores` no tiene nada escrito. */
export const variablesVacias = (texto, valores) => usadas(texto).filter((v) => claveDe(v) in valores && !valores[claveDe(v)]?.trim());

/** `valores` va por clave (ver claveDe) e incluye los datos del curso. */
export function completar(texto, valores) {
  return texto
    .replace(/\r\n?/g, '\n')
    // Si falta el dato, se quita también el espacio de antes: "Hola {nombre}," queda "Hola,".
    .replace(new RegExp(`([ \\t]*)${PATRON.source}`, 'gu'), (todo, espacio, v, en, entero) => {
      if (!(claveDe(v) in valores)) return todo;
      const valor = valores[claveDe(v)]?.trim();
      if (!valor) return '';
      // "Hola Rosa, buenas tardes": el saludo lleva mayúscula solo si empieza la frase.
      return espacio + (claveDe(v) === 'saludo' && /[\p{L}\p{N},;})]$/u.test(entero.slice(0, en)) ? valor[0].toLocaleLowerCase('es') + valor.slice(1) : valor);
    })
    .replace(/^[ \t]*,[ \t]*/gm, '')
    .trim();
}

const capitalizar = (t) => t[0].toLocaleUpperCase('es') + (t === t.toLocaleUpperCase('es') ? t.slice(1).toLocaleLowerCase('es') : t.slice(1));
// Del título del chat saca un nombre de pila; un número de teléfono no es un nombre.
export function nombreDesdeChat(titulo) {
  const t = (titulo ?? '').trim();
  if (!t || /^[+\d\s()~-]+$/.test(t)) return '';
  const primera = t.replace(/^~\s*/, '').split(/\s+/)[0].replace(/[^\p{L}'’-]/gu, '');
  return primera.length < 2 ? '' : capitalizar(primera);
}
// Si el chat es solo un número, el cliente puede haberse presentado: "Hola, soy Rosa".
const PRESENTACION = /(?:^|[^\p{L}])(?:(?:mi nombre es|me llamo)\s+(\p{L}[\p{L}'’-]+)|(?:soy|le saluda|te saluda|saluda)\s+(\p{Lu}[\p{L}'’-]+))/iu;
export function nombreDesdeMensajes(textos) {
  for (const t of [...textos].reverse()) {
    const m = PRESENTACION.exec(t);
    // "soy" también empieza "soy de Lima": ahí solo vale si el nombre va con mayúscula.
    const nombre = m && (m[1] ?? (/^\p{Lu}/u.test(m[2]) ? m[2] : null));
    if (nombre) return capitalizar(nombre);
  }
  return '';
}

export function pesoLegible(bytes) {
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  return `${(bytes / 1024 / 1024).toLocaleString('es-PE', { maximumFractionDigits: 1 })} MB`;
}
export const duracionLegible = (s) => `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, '0')}`;
export const cuantos = (n, uno, varios) => `${n} ${n === 1 ? uno : varios}`;
