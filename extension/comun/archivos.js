// Revisa cada archivo ANTES de guardarlo, para que el problema aparezca al cargarlo y no frente al cliente.
import { Input, Output, Conversion, BlobSource, BufferTarget, Mp4OutputFormat, ALL_FORMATS, canEncodeAudio, registerAacEncoder } from '../vendor/conversor.js';
import { pesoLegible } from './textos.js';

const MB = 1024 * 1024;
export const TOPE_MB = 200;

globalThis[Symbol.for('mediabunny:workerUrl')] = chrome.runtime.getURL('vendor/mediabunny.worker.js');
globalThis[Symbol.for('@mediabunny/aac-encoder:workerUrl')] = chrome.runtime.getURL('vendor/aac.worker.js');

const TIPOS = {
  pdf: ['documento', 'application/pdf'],
  doc: ['documento', 'application/msword'],
  docx: ['documento', 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'],
  ppt: ['documento', 'application/vnd.ms-powerpoint'],
  pptx: ['documento', 'application/vnd.openxmlformats-officedocument.presentationml.presentation'],
  xls: ['documento', 'application/vnd.ms-excel'],
  xlsx: ['documento', 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'],
  zip: ['documento', 'application/zip'],
  jpg: ['imagen', 'image/jpeg'], jpeg: ['imagen', 'image/jpeg'], jfif: ['imagen', 'image/jpeg'],
  png: ['imagen', 'image/png'],
  webp: ['imagen', 'image/webp'],
  mp4: ['video', 'video/mp4'], m4v: ['video', 'video/mp4'], '3gp': ['video', 'video/3gpp'],
  mov: ['video', 'video/quicktime'], webm: ['video', 'video/webm'], mkv: ['video', 'video/x-matroska'],
  avi: ['video', 'video/x-msvideo'], wmv: ['video', 'video/x-ms-wmv'], ts: ['video', 'video/mp2t'],
  mp3: ['audio', 'audio/mpeg'], m4a: ['audio', 'audio/mp4'], ogg: ['audio', 'audio/ogg'], opus: ['audio', 'audio/ogg'],
  aac: ['audio', 'audio/aac'], wav: ['audio', 'audio/wav'],
};
export const ACEPTADOS = Object.keys(TIPOS).map((e) => '.' + e).join(',');

const empieza = (b, texto, en = 0) => [...texto].every((c, i) => b[en + i] === c.charCodeAt(0));
function firmaValida(ext, b) {
  switch (ext) {
    case 'pdf': return new TextDecoder('latin1').decode(b).includes('%PDF-');
    case 'png': return b[0] === 0x89 && empieza(b, 'PNG', 1);
    case 'jpg': case 'jpeg': case 'jfif': return b[0] === 0xff && b[1] === 0xd8;
    case 'webp': return empieza(b, 'RIFF') && empieza(b, 'WEBP', 8);
    case 'docx': case 'pptx': case 'xlsx': case 'zip': return empieza(b, 'PK');
    default: return true;
  }
}

const NOMBRE_CODEC = { avc: 'H.264', hevc: 'H.265/HEVC', vp8: 'VP8', vp9: 'VP9', av1: 'AV1', aac: 'AAC', mp3: 'MP3', opus: 'Opus', vorbis: 'Vorbis' };

export function limpiarNombre(nombre) {
  return nombre.normalize('NFC').replace(/[\\/:*?"<>|\u0000-\u001f]/g, '-').replace(/\s+/g, ' ').trim().slice(-120) || 'archivo';
}

async function datosVideo(blob) {
  const entrada = new Input({ formats: ALL_FORMATS, source: new BlobSource(blob) });
  try {
    const v = await entrada.getPrimaryVideoTrack();
    if (!v) return null;
    const a = await entrada.getPrimaryAudioTrack();
    return {
      contenedor: (await entrada.getMimeType()).split(';')[0],
      codecVideo: (await v.getCodec()) ?? 'desconocido',
      parametro: (await v.getCodecParameterString()) ?? '',
      codecAudio: a ? ((await a.getCodec()) ?? 'desconocido') : null,
      ancho: await v.getDisplayWidth(),
      alto: await v.getDisplayHeight(),
      duracion: await entrada.computeDuration(),
    };
  } finally {
    entrada.dispose();
  }
}

// H.264 de 10 bits o 4:2:2 no se reproduce en la mayoría de celulares.
const perfilRaro = (p) => /^avc[13]\.(6e|7a|f4)/i.test(p);

/**
 * @returns {{nivel:'ok'|'aviso'|'error', mensajes:string[], clase?:string, tipo?:string, video?:object, convertible:boolean, como:'auto'|'documento'}}
 */
export async function revisarArchivo(file, limiteVideoMB) {
  const ext = (file.name.split('.').pop() || '').toLowerCase();
  const error = (m) => ({ nivel: 'error', mensajes: [m], convertible: false, como: 'auto' });

  if (!file.size) return error('El archivo está vacío. Si está en OneDrive o Google Drive, descárgalo primero a la PC.');
  if (ext === 'heic' || ext === 'heif') return error('WhatsApp Web no muestra fotos HEIC de iPhone. Guárdala como JPG y vuelve a subirla.');
  if (!TIPOS[ext]) return error(`No se admite el formato .${ext}. Usa PDF, JPG, PNG, MP4 o MP3.`);
  let [clase, tipo] = TIPOS[ext];
  if (file.size > TOPE_MB * MB && clase !== 'video') return error(`Pesa ${pesoLegible(file.size)} y el máximo es ${TOPE_MB} MB. Comprímelo antes de subirlo.`);

  let cabecera;
  try {
    cabecera = new Uint8Array(await file.slice(0, 1024).arrayBuffer());
  } catch {
    return error('No se pudo leer el archivo. Puede estar abierto en otro programa o haberse movido.');
  }
  if (!firmaValida(ext, cabecera)) return error(`El archivo dice ser .${ext} pero su contenido no lo es, o está dañado. Ábrelo en tu PC para comprobarlo.`);

  const r = { nivel: 'ok', mensajes: [], clase, tipo, convertible: false, como: 'auto' };
  const aviso = (m) => { r.nivel = 'aviso'; r.mensajes.push(m); };

  if (clase === 'imagen' && file.size > 16 * MB) { aviso('Imagen muy pesada (más de 16 MB). Se enviará como documento.'); r.como = 'documento'; }
  if (clase === 'audio' && (ext === 'wav' || file.size > 16 * MB)) { aviso('Este audio se enviará como documento. Para que suene en el chat, usa MP3 de menos de 16 MB.'); r.como = 'documento'; }
  if (clase !== 'video') return r;

  try {
    r.video = await datosVideo(file);
  } catch {
    r.video = null;
  }
  if (!r.video) {
    return error(ext === 'avi' || ext === 'wmv'
      ? `Los videos .${ext} no se pueden leer aquí. Conviértelo a MP4 (H.264) con HandBrake, que es gratis, y vuelve a subirlo.`
      : 'No se pudo leer el video. Puede estar dañado o incompleto. Reprodúcelo en tu PC para comprobarlo.');
  }
  const v = r.video;
  if (v.contenedor !== 'video/mp4') aviso(`El formato .${ext} puede fallar en algunos celulares.`);
  if (v.codecVideo !== 'avc' || perfilRaro(v.parametro)) aviso(`El video está en ${perfilRaro(v.parametro) ? 'H.264 de 10 bits' : NOMBRE_CODEC[v.codecVideo] ?? v.codecVideo}. WhatsApp necesita H.264 para que se vea en todos los celulares.`);
  if (v.codecAudio && v.codecAudio !== 'aac') aviso(`El sonido está en ${NOMBRE_CODEC[v.codecAudio] ?? v.codecAudio}. Debe ser AAC o el cliente podría verlo sin sonido.`);
  if (file.size > limiteVideoMB * MB) aviso(`Pesa ${pesoLegible(file.size)} y el límite configurado para video es ${limiteVideoMB} MB.`);
  if (r.nivel === 'aviso') {
    r.convertible = true;
    r.como = 'documento';
    if (file.size > TOPE_MB * MB) { r.nivel = 'error'; r.mensajes.push(`Hay que convertirlo: el máximo para guardarlo es ${TOPE_MB} MB.`); }
    else r.mensajes.push('Conviértelo aquí mismo. Si no, se enviará como documento.');
  }
  return r;
}

/** Con esto se reconoce un archivo si se vuelve a cargar la carpeta, aunque el guardado sea el video ya convertido. */
export const origenDe = (file) => ({ nombre: file.name, tamano: file.size, fecha: file.lastModified });
/** El registro que se guarda. Copia el contenido: si después mueven o borran el original, el curso no se rompe. */
export async function prepararArchivo(file, revision, origen = origenDe(file)) {
  let blob;
  try {
    blob = new Blob([await file.arrayBuffer()], { type: revision.tipo });
  } catch {
    throw new Error('No se pudo leer. Si está en la nube, descárgalo primero a la PC.');
  }
  return {
    id: crypto.randomUUID(), nombre: limpiarNombre(file.name), tipo: revision.tipo, clase: revision.clase, tamano: blob.size, video: revision.video ?? null,
    mensajes: revision.mensajes, convertible: revision.convertible, origen, blob,
  };
}

export function planConversion(video, bytes, limiteMB) {
  const audio = video.codecAudio ? 96_000 : 0;
  const disponible = (limiteMB * MB * 8 * 0.9) / Math.max(1, video.duracion) - audio;
  const actual = (bytes * 8) / Math.max(1, video.duracion);
  const tasa = Math.floor(Math.min(2_500_000, disponible, Math.max(actual * 1.3, 600_000)));
  if (disponible < 200_000) return { imposible: true };
  const ladoMayor = tasa < 450_000 ? 640 : tasa < 900_000 ? 854 : 1280;
  const escala = Math.min(1, ladoMayor / Math.max(video.ancho, video.alto));
  const par = (n) => Math.max(2, Math.round((n * escala) / 2) * 2);
  return { tasa, audio, ancho: par(video.ancho), alto: par(video.alto) };
}

/** Convierte a MP4 H.264 + AAC dentro de la PC. No sube nada a internet. */
export async function convertirVideo(file, video, limiteMB, alAvanzar, senal) {
  const plan = planConversion(video, file.size, limiteMB);
  if (plan.imposible) {
    throw new Error(`El video dura demasiado para quedar en ${limiteMB} MB con calidad aceptable. Recórtalo, o envíalo como documento.`);
  }
  if (video.codecAudio && !(await canEncodeAudio('aac'))) registerAacEncoder();

  // Si solo falla el contenedor (por ejemplo .MOV con H.264), se copia sin perder calidad.
  const soloContenedor = video.codecVideo === 'avc' && !perfilRaro(video.parametro) && file.size <= limiteMB * MB * 0.98;
  let factor = 1, escala = 1;
  const par = (n) => Math.max(2, Math.round((n * escala) / 2) * 2);
  for (let intento = 0; intento < 3; intento++) {
    const entrada = new Input({ formats: ALL_FORMATS, source: new BlobSource(file) });
    try {
      const salida = new Output({ format: new Mp4OutputFormat({ fastStart: 'in-memory' }), target: new BufferTarget() });
      const conv = await Conversion.init({
        input: entrada, output: salida, tracks: 'primary', showWarnings: false,
        video: soloContenedor ? { codec: 'avc' } : { codec: 'avc', width: par(plan.ancho), height: par(plan.alto), fit: 'contain', bitrate: Math.floor(plan.tasa * factor), forceTranscode: true, allowTransformationMetadata: false },
        audio: soloContenedor && video.codecAudio === 'aac' ? { codec: 'aac' } : { codec: 'aac', bitrate: plan.audio || 96_000, numberOfChannels: 2, sampleRate: 44100, forceTranscode: true },
      });
      const perdidas = conv.discardedTracks.filter((d) => d.reason !== 'discarded_by_user');
      if (!conv.isValid || perdidas.length) {
        throw new Error('Este Chrome no puede convertir este video. Conviértelo a MP4 (H.264) con HandBrake, que es gratis, y vuelve a subirlo.');
      }
      conv.onProgress = (p) => alAvanzar?.(p);
      const cortar = () => conv.cancel();
      senal?.addEventListener('abort', cortar, { once: true });
      try { await conv.execute(); } finally { senal?.removeEventListener('abort', cortar); }
      if (senal?.aborted) throw new DOMException('Conversión cancelada.', 'AbortError');
      const bytes = salida.target.buffer;
      if (bytes.byteLength <= limiteMB * MB) {
        return new File([bytes], limpiarNombre(file.name.replace(/\.[^.]+$/, '')) + '.mp4', { type: 'video/mp4' });
      }
      // Videos con mucho movimiento se pasan del peso pedido: se baja la calidad y también el tamaño de imagen.
      factor *= (limiteMB * MB * 0.88) / bytes.byteLength;
      escala *= 0.7;
    } catch (e) {
      if (senal?.aborted) throw new DOMException('Conversión cancelada.', 'AbortError');
      throw e;
    } finally {
      entrada.dispose();
    }
  }
  throw new Error(`No se logró bajar el video a ${limiteMB} MB. Recórtalo, o envíalo como documento.`);
}
