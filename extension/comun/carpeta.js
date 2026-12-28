// De una carpeta con archivos a una lista de cursos: de qué curso es cada archivo y qué papel cumple.
import { plano } from './textos.js';

const CLASES = {
  texto: ['txt', 'docx'],
  documento: ['pdf', 'doc', 'docx', 'ppt', 'pptx', 'xls', 'xlsx', 'zip'],
  imagen: ['jpg', 'jpeg', 'jfif', 'png', 'webp'],
  video: ['mp4', 'm4v', '3gp', 'mov', 'webm', 'mkv', 'avi', 'wmv', 'ts'],
  audio: ['mp3', 'm4a', 'ogg', 'opus', 'aac', 'wav'],
};
const TITULO = { speech: 'Speech', documento: 'Brochure', imagen: 'Afiche', video: 'Video', audio: 'Audio', cierre: 'Mensaje adicional' };
const ORDEN = Object.keys(TITULO);
const BASURA = /^(\.|~\$|thumbs\.db$|desktop\.ini$)/i;
// Palabras que dicen qué es un archivo, no de qué curso es. También sirven para carpetas como "Videos" o "Brochures".
const CIERRE = /\b(adicional|adicionales|cierre|cierres|final|finales|despedida|seguimiento)\b/, HABLADO = /\b(speech|speechs|speach|speachs|spech|guion|guiones|saludo|saludos|texto|textos|mensaje|mensajes|bienvenida)\b/;
const DE_PAPEL = 'brochure brochures broucher brouchers brochur folleto folletos temario temarios silabo silabos malla mallas pdf pdfs documento documentos video videos vid clip clips speech speechs speach speachs spech guion guiones saludo saludos texto textos mensaje mensajes adicional adicionales cierre cierres final finales despedida seguimiento bienvenida flyer flyers afiche afiches imagen imagenes foto fotos audio audios presentacion material materiales archivo archivos recurso recursos multimedia media'.split(' ');
const NEUTRAS = 'curso cursos taller talleres de del el la los las y para'.split(' ');

const partir = (nombre) => { const i = nombre.lastIndexOf('.'); return i > 0 ? [nombre.slice(0, i), nombre.slice(i + 1).toLowerCase()] : [nombre, '']; };
const palabras = (t) => plano(t).match(/[\p{L}\p{N}+#]+/gu) ?? [];
const sinPapel = (t) => palabras(t).filter((p) => !DE_PAPEL.includes(p) && !NEUTRAS.includes(p));
/** "Videos" o "02 - Brochures": una carpeta que ordena por tipo de archivo y no por curso. */
const esDePapel = (carpeta) => !sinPapel(carpeta).some((p) => !/^\d+$/.test(p));
/** "01 - excel_avanzado" se muestra como "Excel avanzado". */
function presentable(t) {
  const s = t.replace(/_+/g, ' ').replace(/^\s*\d{1,3}\s*[-.)]\s*/, '').replace(/\s+/g, ' ').trim() || t;
  return s === s.toLocaleLowerCase('es') ? s[0].toLocaleUpperCase('es') + s.slice(1) : s;
}

function papelDe(nombre, carpetas) {
  const [base, ext] = partir(nombre), t = palabras([...carpetas, base].join(' ')).join(' '), hablado = CIERRE.test(t) || HABLADO.test(t);
  if (hablado && ['doc', 'rtf', 'odt'].includes(ext)) return { motivo: 'ese formato no se puede leer; guárdalo como .docx o .txt' };
  if (ext === 'txt' || (ext === 'docx' && hablado)) return { papel: CIERRE.test(t) ? 'cierre' : 'speech' };
  const papel = Object.keys(CLASES).find((c) => c !== 'texto' && CLASES[c].includes(ext));
  return papel ? { papel } : { motivo: ext ? `no se admite el formato .${ext}` : 'no tiene extensión' };
}
// "video_excel_avanzado.mp4" y "Brochure Excel Avanzado.pdf" son del mismo curso.
function cursoSegunNombre(nombre) {
  const base = partir(nombre)[0].replace(/_+/g, ' '), utiles = sinPapel(base).filter((p, i) => i || !/^\d{1,3}$/.test(p));
  const visible = base.split(/[\s]+/).filter((x) => palabras(x).some((p) => utiles.includes(p))).join(' ');
  return { clave: utiles.join(' '), nombre: presentable(visible || base) };
}

/**
 * Entiende una carpeta por curso, carpetas de cursos dentro de una categoría, carpetas por tipo ("Videos", "Brochures") y
 * todo junto en una sola, con el curso en el nombre de cada archivo.
 * @param {{ruta: string, file: File}[]} archivos ruta desde la carpeta elegida, como "Cursos 2026/Excel/brochure.pdf"
 * @returns {{cursos: {nombre: string, categoria: string, piezas: {papel: string, titulo: string, file: File}[]}[], ignorados: {nombre: string, motivo: string}[]}}
 */
export function agrupar(archivos) {
  const ignorados = [], piezas = [];
  for (const { ruta, file } of archivos) {
    const tramos = ruta.split('/').filter(Boolean), nombre = tramos.at(-1);
    if (tramos.some((t) => BASURA.test(t) || t === '__MACOSX')) continue;
    const carpetas = tramos.slice(1, -1), { papel, motivo } = papelDe(nombre, carpetas.filter(esDePapel));
    if (motivo) ignorados.push({ nombre: ruta, motivo });
    else piezas.push({ papel, file, nombre, raiz: tramos.length > 1 ? tramos[0] : '', donde: carpetas.filter((c) => !esDePapel(c)) });
  }
  // Una carpeta que solo tiene carpetas de cursos es una categoría. Con una sola adentro no se sabe, salvo que otras sí lo sean.
  const dentro = new Map();
  for (const { donde: [a, b = ''] } of piezas) if (a) dentro.set(a, (dentro.get(a) ?? new Set()).add(b));
  const soloCarpetas = (c) => !dentro.get(c).has(''), hayCategorias = [...dentro.keys()].some((c) => soloCarpetas(c) && dentro.get(c).size > 1);
  const esCategoria = (c) => hayCategorias && soloCarpetas(c);

  const grupos = new Map(), sueltas = [];
  const poner = (clave, datos, pieza) => { if (!grupos.has(clave)) grupos.set(clave, { categoria: '', piezas: [], ...datos }); grupos.get(clave).piezas.push(pieza); };
  for (const p of piezas) {
    const [a, b] = p.donde;
    if (!a) sueltas.push(p);
    else if (esCategoria(a)) poner(palabras(b).join(' '), { nombre: presentable(b), categoria: presentable(a) }, p);
    else poner(palabras(presentable(a)).join(' '), { nombre: presentable(a) }, p);
  }
  if (sueltas.length) {
    const nombres = sueltas.map((p) => cursoSegunNombre(p.nombre)), veces = (c) => nombres.filter((n) => n.clave === c).length;
    // Si ningún nombre se repite y no hay varios archivos del mismo tipo, la carpeta entera es un solo curso.
    const comparten = nombres.some((n) => n.clave && veces(n.clave) > 1), muchos = ORDEN.some((t) => sueltas.filter((p) => p.papel === t).length > 2);
    const raiz = sueltas[0].raiz, uno = !grupos.size && !comparten && !muchos && raiz && !esDePapel(raiz) && sinPapel(raiz).length > 0;
    for (const [i, p] of sueltas.entries()) {
      if (uno) poner('', { nombre: presentable(raiz) }, p);
      else if (nombres[i].clave) poner(nombres[i].clave, { nombre: nombres[i].nombre }, p);
      else ignorados.push({ nombre: p.nombre, motivo: 'su nombre no dice de qué curso es' });
    }
  }
  const natural = (a, b) => a.nombre.localeCompare(b.nombre, 'es', { numeric: true });
  return { ignorados, cursos: [...grupos.values()].sort(natural).map((g) => ({ ...g, piezas: ordenar(g.piezas.sort(natural)) })) };
}
function ordenar(piezas) {
  // Dos textos sin decir cuál es cuál: el primero es el speech y el segundo, el mensaje adicional.
  const textos = piezas.filter((p) => p.papel === 'speech');
  if (textos.length > 1 && !piezas.some((p) => p.papel === 'cierre')) textos[1].papel = 'cierre';
  const vistos = new Set();
  return piezas.sort((a, b) => ORDEN.indexOf(a.papel) - ORDEN.indexOf(b.papel)).map(({ papel, file, nombre }) => {
    const otro = vistos.has(papel);
    vistos.add(papel);
    return { papel, file, titulo: (otro ? presentable(partir(nombre)[0]) : TITULO[papel]).slice(0, 40) };
  });
}
export const esTexto = (papel) => papel === 'speech' || papel === 'cierre';

// ---- Texto de un .txt o de un Word ----
const limpiar = (t) => t.replace(/^\ufeff/, '').replace(/\r\n?/g, '\n').replace(/\u00a0/g, ' ').replace(/[ \t]+$/gm, '').replace(/\n{3,}/g, '\n\n').trim();
const WORD = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main';

export async function leerTexto(file) {
  if (partir(file.name)[1] === 'docx') return leerWord(file);
  const bytes = new Uint8Array(await file.arrayBuffer());
  if (bytes[0] === 0xff && bytes[1] === 0xfe) return limpiar(new TextDecoder('utf-16le').decode(bytes));
  // El Bloc de notas de antes guardaba en ANSI: si no es UTF-8 válido, es eso.
  try { return limpiar(new TextDecoder('utf-8', { fatal: true }).decode(bytes)); } catch { return limpiar(new TextDecoder('windows-1252').decode(bytes)); }
}
async function leerWord(file) {
  const { leerZip } = await import('./zip.js');
  let xml;
  try { xml = await (await leerZip(file)).get('word/document.xml').text(); } catch { throw new Error('No se pudo leer ese Word. Ábrelo y guárdalo otra vez como .docx o .txt.'); }
  const doc = new DOMParser().parseFromString(xml, 'application/xml'), hijos = (e, n) => [...e.getElementsByTagNameNS(WORD, n)];
  return limpiar(hijos(doc, 'p').map((p) => {
    const texto = hijos(p, 'r').map((r) => [...r.children].map((n) => (n.localName === 't' ? n.textContent : n.localName === 'br' ? '\n' : n.localName === 'tab' ? ' ' : '')).join('')).join('');
    return texto && hijos(p, 'numPr').length ? `- ${texto}` : texto;
  }).join('\n'));
}
