// Respaldo: guardar todo en un ZIP, compartir algunos cursos y volver a cargarlos.
import { leerAjustes, guardarAjustes } from '../comun/almacen.js';
import { exportar, leerRespaldo, importar } from '../comun/respaldo.js';
import { bajar, fechaDeArchivo } from '../comun/excel.js';
import { pesoLegible, cuantos } from '../comun/textos.js';
import { $ } from '../comun/dom.js';
import { S, recargar, decir, preguntar } from './estado.js';
import { permitirSalir, reabrir } from './editor.js';

export const elegirCopia = () => $('f-importar').click();
export function pintarRespaldo() {
  const { ultimoRespaldo: t, ultimoCambio } = S.ajustes, pendiente = ultimoCambio > t, fecha = t && new Date(t).toLocaleDateString('es-PE', { day: 'numeric', month: 'short' });
  $('respaldo-estado').textContent = !S.cursos.length ? '' : !t ? 'Aún no guardas un respaldo' : pendiente ? `Hay cambios después del respaldo del ${fecha}` : `Respaldo al día (${fecha})`;
  $('respaldo-estado').classList.toggle('pendiente', pendiente && !!S.cursos.length);
}
/** Con `ids` guarda solo esos cursos, para compartirlos. */
export async function guardarCopia(ids = null) {
  if (S.sucio) return decir('Guarda o descarta los cambios del curso antes de hacer el respaldo.', 'mal');
  $('exportar').disabled = true;
  decir('Preparando el archivo…', '', { ms: 60000 });
  try {
    const zip = await exportar(ids), n = ids?.length ?? S.cursos.length;
    bajar(zip, `${ids ? 'cursos' : 'respaldo-cursos'}-${fechaDeArchivo()}.zip`);
    decir(`${ids ? '' : 'Respaldo de '}${cuantos(n, 'curso', 'cursos')} (${pesoLegible(zip.size)}) en tu carpeta de descargas.${ids ? '' : ' Guárdalo también fuera de esta PC.'}`, '', { ms: 8000 });
  } catch (e) { decir(e.message || 'No se pudo crear el archivo.', 'mal'); }
  $('exportar').disabled = false;
  S.ajustes = await leerAjustes();
  pintarRespaldo();
}
export async function cargarCopia(file) {
  if (!(await permitirSalir())) return;
  decir('Leyendo el respaldo…', '', { ms: 60000 });
  try {
    const r = await leerRespaldo(file), igual = (a, b) => a.trim().toLowerCase() === b.trim().toLowerCase(), repetidos = r.cursos.filter((c) => S.cursos.some((x) => igual(x.nombre, c.nombre))).length;
    let modo = 'agregar';
    if (S.cursos.length) {
      modo = await preguntar(`El respaldo tiene ${cuantos(r.cursos.length, 'curso', 'cursos')}`, `Ahora tienes ${S.cursos.length} en este Chrome.${repetidos ? ` ${repetidos === 1 ? 'Uno se llama' : `${repetidos} se llaman`} igual.` : ''}`, [
        ...(repetidos ? [['actualizar', 'Actualizar los que se llaman igual', 'principal']] : []), ['agregar', 'Agregar a los que tengo', repetidos ? '' : 'principal'], ['reemplazar', 'Reemplazar todo', 'peligro'], ['no', 'Cancelar']]);
    }
    if (!['agregar', 'actualizar', 'reemplazar'].includes(modo)) return decir('');
    if (modo === 'agregar') for (const c of r.cursos) { const base = c.nombre; for (let n = 2; S.cursos.some((x) => igual(x.nombre, c.nombre)); n++) c.nombre = `${base} (${n})`; }
    await importar(r, modo);
    const { asesor, centro } = r.ajustes;
    await guardarAjustes({ asesor: S.ajustes.asesor || String(asesor ?? ''), centro: S.ajustes.centro || String(centro ?? '') });
    await reabrir(); // suelta lo que no se guardó
    await recargar();
    decir(modo === 'actualizar' && repetidos ? `Se actualizaron ${repetidos} y se agregaron ${r.cursos.length - repetidos} cursos.` : `Se cargaron ${cuantos(r.cursos.length, 'curso', 'cursos')}.`);
  } catch (e) { decir(e.message || 'No se pudo leer el respaldo.', 'mal'); }
}
