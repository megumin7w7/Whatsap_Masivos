export const VARIABLES = {
  nombre: 'Nombre del cliente',
  saludo: 'Buenos días, buenas tardes o buenas noches según la hora',
  curso: 'Nombre del curso',
  asesor: 'Tu nombre (se define en Ajustes)',
  centro: 'Nombre del centro (se define en Ajustes)',
};

export function saludoSegunHora(fecha = new Date()) {
  const h = fecha.getHours();
  return h >= 5 && h < 12 ? 'Buenos días' : h >= 12 && h < 19 ? 'Buenas tardes' : 'Buenas noches';
}

const PATRON = /\{\s*([\p{L}_]+)\s*\}/gu;

export const variablesDesconocidas = (texto) =>
  [...new Set([...texto.matchAll(PATRON)].map((m) => m[1]).filter((v) => !(v.toLowerCase() in VARIABLES)))];

// Variables que el texto usa y para las que no hay dato.
export const variablesVacias = (texto, valores) =>
  [...new Set([...texto.matchAll(PATRON)].map((m) => m[1].toLowerCase()).filter((v) => v in VARIABLES && !valores[v]?.trim()))];

export function completar(texto, valores) {
  return texto
    .replace(/\r\n?/g, '\n')
    // Si falta el dato, se quita también el espacio de antes: "Hola {nombre}," queda "Hola,".
    .replace(/([ \t]*)\{\s*([\p{L}_]+)\s*\}/gu, (todo, espacio, v) => {
      const clave = v.toLowerCase();
      if (!(clave in VARIABLES)) return todo;
      const valor = valores[clave]?.trim();
      return valor ? espacio + valor : '';
    })
    .replace(/^[ \t]*,[ \t]*/gm, '')
    .trim();
}

// Del título del chat saca un nombre de pila; un número de teléfono no es un nombre.
export function nombreDesdeChat(titulo) {
  const t = (titulo ?? '').trim();
  if (!t || /^[+\d\s()~-]+$/.test(t)) return '';
  const primera = t.replace(/^~\s*/, '').split(/\s+/)[0].replace(/[^\p{L}'’-]/gu, '');
  if (primera.length < 2) return '';
  return primera[0].toLocaleUpperCase('es') + (primera === primera.toLocaleUpperCase('es') ? primera.slice(1).toLocaleLowerCase('es') : primera.slice(1));
}

export function pesoLegible(bytes) {
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  return `${(bytes / 1024 / 1024).toLocaleString('es-PE', { maximumFractionDigits: 1 })} MB`;
}
export const duracionLegible = (s) => `${Math.floor(s / 60)}:${String(Math.round(s % 60)).padStart(2, '0')}`;
