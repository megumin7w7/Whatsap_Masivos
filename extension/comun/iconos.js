// Dibujos de los botones. Van dentro de la extensión: nada se pide a internet.
const TRAZOS = {
  abajo: 'M12 5v14M6 13l6 6 6-6',
  abrir: 'M14 4h6v6M20 4l-9 9M18 14v4a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4',
  ajustes: 'M4 7h9M17 7h3M4 17h3M11 17h9M15 4.8v4.4M9 14.8v4.4',
  alerta: 'M12 4 2.8 19.5h18.4zM12 10v4.2M12 17v.1',
  archivo: 'M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8zM14 3v5h5M9 13h6M9 17h4',
  arriba: 'M12 19V5M6 11l6-6 6 6',
  audio: 'M9 18V6l10-2v12M9 18a2.5 2.5 0 1 1-5 0 2.5 2.5 0 0 1 5 0ZM19 16a2.5 2.5 0 1 1-5 0 2.5 2.5 0 0 1 5 0Z',
  borrar: 'M4 7h16M9 7V4h6v3M6.5 7l1 13h9l1-13M10 11v5M14 11v5',
  buscar: 'M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14ZM20 20l-4-4',
  carpeta: 'M3 7a2 2 0 0 1 2-2h4l2 2.5h8a2 2 0 0 1 2 2V17a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z',
  cerrar: 'M6 6l12 12M18 6 6 18',
  cola: 'M4 6h11M4 12h7M4 18h7M18 11v8M14 15h8',
  copiar: 'M9 9h11v11H9zM5 15H4V4h11v1',
  curso: 'M12 5 2.5 9.5 12 14l9.5-4.5zM6.5 11.6V16c0 1.4 2.5 2.6 5.5 2.6s5.5-1.2 5.5-2.6v-4.4M21.5 9.5V15',
  deshacer: 'M8 5 4 9l4 4M4 9h9.5a5.5 5.5 0 0 1 0 11H9',
  editar: 'M4 20h4L19 9l-4-4L4 16zM13 7l4 4',
  enviar: 'M4 12 20.5 4.5 14 20.5l-3-7zM11 13.5l9.5-9',
  etiqueta: 'M4 4h8l8.5 8.5-8 8L4 12zM8.3 8.3v.1',
  grupo: 'M9 11.5a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7ZM2.5 20c.4-3.4 3-5.5 6.5-5.5s6.1 2.1 6.5 5.5M16 4.8a3.5 3.5 0 0 1 0 6.5M18 15c2 .8 3.2 2.5 3.5 5',
  guardar: 'M12 4v11M7 10.5l5 5 5-5M4 19.5h16',
  hora: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18ZM12 7v5.3l3.5 2',
  imagen: 'M4 5h16v14H4zM4 16l4.5-4.5 4 4 2.5-2.5L20 18M15.5 9v.1',
  mas: 'M12 5v14M5 12h14',
  mover: 'M9 6v.1M15 6v.1M9 12v.1M15 12v.1M9 18v.1M15 18v.1',
  ocultar: 'M4 4l16 16M9.5 5.9A9.7 9.7 0 0 1 12 5.5c5 0 8.3 4.2 9.5 6.5a15 15 0 0 1-2.6 3.5M6.3 7.7A14.5 14.5 0 0 0 2.5 12c1.2 2.3 4.5 6.5 9.5 6.5 1.5 0 2.9-.4 4.1-1M10 10.2a2.7 2.7 0 0 0 3.7 3.8',
  persona: 'M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8ZM4.5 20.5c.5-4 3.5-6.3 7.5-6.3s7 2.3 7.5 6.3',
  reemplazar: 'M4 8h13M13 4l4 4-4 4M20 16H7M11 12l-4 4 4 4',
  subir: 'M12 15.5V4.5M7 9.5l5-5 5 5M4 19.5h16',
  tabla: 'M4 5h16v14H4zM4 10h16M10 10v9',
  texto: 'M4 5h16v11h-9l-5 4v-4H4zM8 9h8M8 12.5h5',
  todo: 'M4 7l2 2 3-3.5M4 16.5l2 2 3-3.5M13 7.5h7M13 17h7',
  ver: 'M2.5 12C3.7 9.7 7 5.5 12 5.5s8.3 4.2 9.5 6.5c-1.2 2.3-4.5 6.5-9.5 6.5S3.7 14.3 2.5 12ZM12 14.7a2.7 2.7 0 1 0 0-5.4 2.7 2.7 0 0 0 0 5.4Z',
  video: 'M4 6h11v12H4zM15 10.5l5.5-3v9l-5.5-3',
  visto: 'M5 12.5l4.5 4.5L19 7.5',
  volver: 'M14.5 5.5 8 12l6.5 6.5',
};

export function icono(nombre) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg'), p = document.createElementNS('http://www.w3.org/2000/svg', 'path');
  svg.setAttribute('viewBox', '0 0 24 24');
  svg.setAttribute('class', 'ico');
  svg.setAttribute('aria-hidden', 'true');
  p.setAttribute('d', TRAZOS[nombre]);
  p.setAttribute('pathLength', '1'); // permite animar el trazo sin conocer su largo
  svg.append(p);
  return svg;
}
export const ICONO_DE = { documento: 'archivo', imagen: 'imagen', video: 'video', audio: 'audio' };
