// De un curso guardado a los mensajes que se van a enviar. Lo usan el panel y la cola.
import { completar, variablesDesconocidas, variablesVacias, saludoSegunHora, claveDe } from './textos.js';

export const tieneContenido = (p) => (p.tipo === 'texto' ? !!p.texto.trim() : !!p.archivoId);
export const loQueFalta = (curso) => curso.pasos.filter((p) => p.activo && !tieneContenido(p)).map((p) => p.titulo);

/** Valores para completar los textos. `ajustes.datos` son los nombres de los datos propios: precio, inicio… */
export function valoresDe(curso, nombre, ajustes) {
  const datos = Object.fromEntries((ajustes.datos ?? []).map((d) => [claveDe(d), curso.datos?.[claveDe(d)] ?? '']));
  return { ...datos, nombre, saludo: saludoSegunHora(), curso: curso.nombre, asesor: ajustes.asesor, centro: ajustes.centro };
}

/** `archivos` puede ser un Map u otro objeto con get(id). */
export function armarPasos(curso, archivos, valores, { apagados = [], extra = '' } = {}) {
  const pasos = [], sin = new Set(apagados);
  const texto = (id, titulo, t) => {
    const listo = completar(t, valores);
    if (listo) pasos.push({ id, tipo: 'texto', titulo, texto: listo, original: t });
  };
  for (const p of curso.pasos) {
    if (!p.activo || sin.has(p.id)) continue;
    if (p.tipo === 'texto') texto(p.id, p.titulo, p.texto);
    else {
      const a = archivos.get(p.archivoId);
      if (a) pasos.push({ id: p.id, tipo: 'archivo', titulo: p.titulo, archivoId: a.id, nombre: a.nombre, como: p.como });
    }
  }
  texto('extra', 'Mensaje extra', extra);
  return pasos.map((p) => ({ ...p, estado: 'pendiente' }));
}

/** Datos propios ({precio}, {inicio}…) que el texto usa y el curso no tiene. Sin el nombre del cliente un texto se entiende; sin el precio, no. */
export function datosQueFaltan(texto, valores, ajustes) {
  const propios = new Set((ajustes.datos ?? []).map(claveDe));
  return variablesVacias(texto, valores).filter((v) => propios.has(claveDe(v)));
}
/** Por qué estos mensajes todavía no se pueden enviar, o null. */
export function problemaDe(pasos, valores, ajustes) {
  if (!pasos.length) return 'No hay nada para enviar en este curso.';
  for (const p of pasos) {
    if (p.tipo !== 'texto') continue;
    const [rara] = variablesDesconocidas(p.original, ajustes.datos), [falta] = datosQueFaltan(p.original, valores, ajustes);
    if (rara) return `El texto tiene la variable {${rara}}, que no existe. Corrígela antes de enviar.`;
    if (falta) return `Falta escribir {${falta}} en este curso.`;
  }
  return null;
}
/** Lo que conviene completar en un curso, en pocas palabras, o ''. */
export function porCompletar(curso, ajustes) {
  const falta = loQueFalta(curso), textos = curso.pasos.filter((p) => p.activo && p.tipo === 'texto').map((p) => p.texto).join('\n'), valores = valoresDe(curso, 'x', ajustes);
  const [rara] = variablesDesconocidas(textos, ajustes.datos), sin = datosQueFaltan(textos, valores, ajustes);
  if (rara) return `{${rara}} no existe`;
  if (sin.length) return `Falta el dato {${sin.join('}, {')}}`;
  return falta.length ? `Falta: ${falta.join(', ')}` : '';
}
