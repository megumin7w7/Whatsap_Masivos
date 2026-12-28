// Libro de Excel mínimo: una hoja con encabezados. Un .csv se abre distinto según la configuración de Windows; esto no.
import { crearZip } from './zip.js';

const CABECERA = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n';
const HOJA = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main', REL = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships';
const escapar = (t) => String(t).replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f]/g, '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
const letra = (i) => (i >= 26 ? letra(Math.floor(i / 26) - 1) : '') + String.fromCharCode(65 + (i % 26));
// Excel cuenta los días desde el 30 de diciembre de 1899, en hora local.
const aNumero = (d) => (d.getTime() - d.getTimezoneOffset() * 60000) / 864e5 + 25569;

function celda(v, donde, titulo) {
  if (v === null || v === undefined || v === '') return '';
  if (v instanceof Date) return `<c r="${donde}" s="2"><v>${aNumero(v)}</v></c>`;
  if (typeof v === 'number') return `<c r="${donde}"><v>${v}</v></c>`;
  return `<c r="${donde}" t="inlineStr"${titulo ? ' s="1"' : ''}><is><t xml:space="preserve">${escapar(v)}</t></is></c>`;
}

/** @param {{titulo: string, ancho: number}[]} columnas @param {(string|number|Date)[][]} filas */
export function crearExcel(nombreHoja, columnas, filas) {
  const todas = [columnas.map((c) => c.titulo), ...filas];
  const datos = todas.map((f, i) => `<row r="${i + 1}">${f.map((v, j) => celda(v, letra(j) + (i + 1), i === 0)).join('')}</row>`).join('');
  const partes = {
    '[Content_Types].xml': '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/><Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/></Types>',
    '_rels/.rels': `<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="${REL}/officeDocument" Target="xl/workbook.xml"/></Relationships>`,
    'xl/workbook.xml': `<workbook xmlns="${HOJA}" xmlns:r="${REL}"><sheets><sheet name="${escapar(nombreHoja)}" sheetId="1" r:id="rId1"/></sheets></workbook>`,
    'xl/_rels/workbook.xml.rels': `<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="${REL}/worksheet" Target="worksheets/sheet1.xml"/><Relationship Id="rId2" Type="${REL}/styles" Target="styles.xml"/></Relationships>`,
    'xl/styles.xml': `<styleSheet xmlns="${HOJA}"><numFmts count="1"><numFmt numFmtId="164" formatCode="dd/mm/yyyy hh:mm"/></numFmts><fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts><fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills><borders count="1"><border/></borders><cellStyleXfs count="1"><xf/></cellStyleXfs><cellXfs count="3"><xf/><xf fontId="1" applyFont="1"/><xf numFmtId="164" applyNumberFormat="1"/></cellXfs><cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>`,
    'xl/worksheets/sheet1.xml': `<worksheet xmlns="${HOJA}"><sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews><cols>${columnas.map((c, i) => `<col min="${i + 1}" max="${i + 1}" width="${c.ancho}" customWidth="1"/>`).join('')}</cols><sheetData>${datos}</sheetData><autoFilter ref="A1:${letra(columnas.length - 1)}${todas.length}"/></worksheet>`,
  };
  return crearZip(Object.entries(partes).map(([nombre, xml]) => ({ nombre, blob: new Blob([CABECERA + xml]) })));
}
/** Baja un archivo a la carpeta de descargas. */
export function bajar(blob, nombre) {
  const url = URL.createObjectURL(blob), a = document.createElement('a');
  a.href = url;
  a.download = nombre;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 60000);
}
export const fechaDeArchivo = (d = new Date()) => [d.getFullYear(), d.getMonth() + 1, d.getDate()].map((n) => String(n).padStart(2, '0')).join('-');
