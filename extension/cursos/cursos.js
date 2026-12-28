// Arranque de la pantalla de cursos, ajustes, teclado y archivos soltados en la página.
import { canal, guardarAjustes } from '../comun/almacen.js';
import { pesoLegible, cuantos } from '../comun/textos.js';
import { icono } from '../comun/iconos.js';
import { $ } from '../comun/dom.js';
import { S, cursoDe, alRecargar, recargar, decir, abrirDialogo } from './estado.js';
import { abrir, sincronizar, pintarEditor, pintarDatos, pintarPasos, iniciarEditor } from './editor.js';
import { pintarLista, elegirVarios, iniciarLista } from './lista.js';
import { abrirTabla, iniciarDatos } from './datos.js';
import { abrirReemplazo, iniciarReemplazo } from './reemplazar.js';
import { guardarCopia, elegirCopia, cargarCopia, pintarRespaldo } from './copias.js';
import { elegirCarpeta, leerSoltado, cargarCarpeta } from './carpeta.js';
import { pintarConversion, convirtiendo } from './conversion.js';

// ---- Ajustes ----
const acotar = (v, min, max, def) => (Number.isFinite(+v) && v !== '' ? Math.min(max, Math.max(min, Math.round(+v))) : def);
async function abrirAjustes() {
  const a = S.ajustes, total = [...S.archivos.values()].reduce((s, x) => s + x.tamano, 0);
  $('a-asesor').value = a.asesor;
  $('a-centro').value = a.centro;
  $('a-pausa').value = a.pausaSeg;
  $('a-limite').value = a.limiteVideoMB;
  $('a-avisar').checked = a.avisar;
  $('a-tema').value = localStorage.getItem('tema') ?? '';
  $('a-espacio').textContent = `${cuantos(S.cursos.length, 'curso', 'cursos')} y ${cuantos(S.archivos.size, 'archivo', 'archivos')} ocupan ${pesoLegible(total)} en este Chrome.`;
  const ROTULO = { _execute_action: 'Abrir', enviar: 'Enviar el sugerido', encolar: 'A la cola' };
  $('a-atajos').textContent = (await chrome.commands.getAll()).map((c) => `${ROTULO[c.name] ?? c.name}: ${c.shortcut || 'sin atajo'}`).join(' · ');
  if ((await abrirDialogo($('d-ajustes'))) !== 'ok') return;
  if ($('a-tema').value) localStorage.setItem('tema', $('a-tema').value); else localStorage.removeItem('tema');
  globalThis.ECW_TEMA();
  await guardarAjustes({ asesor: $('a-asesor').value.trim(), centro: $('a-centro').value.trim(), pausaSeg: acotar($('a-pausa').value, 1, 30, 2), limiteVideoMB: acotar($('a-limite').value, 5, 100, 16), avisar: $('a-avisar').checked });
  await recargar();
  decir('Ajustes guardados.');
}

// ---- Archivos soltados ----
// Una carpeta se revisa para cargarla y un ZIP se toma como respaldo. Los archivos de un paso los recibe su recuadro.
const conArchivos = (ev) => ev.dataTransfer?.types.includes('Files');
let saliendo = 0;
addEventListener('dragover', (ev) => {
  if (!conArchivos(ev)) return;
  ev.preventDefault(); // sin esto, Chrome abriría el archivo y se perdería lo que se estaba editando
  clearTimeout(saliendo);
  saliendo = setTimeout(() => document.body.classList.remove('soltando'), 500);
  document.body.classList.toggle('soltando', !document.querySelector('dialog[open]') && !ev.target.closest?.('.paso .zona'));
});
addEventListener('dragleave', (ev) => { if (!ev.relatedTarget) document.body.classList.remove('soltando'); }); // salió de la ventana
addEventListener('drop', async (ev) => {
  if (!conArchivos(ev)) return;
  ev.preventDefault();
  document.body.classList.remove('soltando');
  if (document.querySelector('dialog[open]') || ev.target.closest?.('.paso .zona')) return;
  const entradas = [...ev.dataTransfer.items].map((i) => i.webkitGetAsEntry()).filter(Boolean), [solo] = entradas;
  if (entradas.length === 1 && solo.isFile) {
    if (/\.zip$/i.test(solo.name)) return cargarCopia(ev.dataTransfer.files[0]);
    return decir(S.borrador ? 'Suelta el archivo dentro del recuadro de su paso.' : 'Abre un curso y suelta el archivo en su recuadro, o arrastra la carpeta completa.');
  }
  if (entradas.length) await cargarCarpeta(await leerSoltado(entradas));
});

// ---- Teclado ----
addEventListener('keydown', (ev) => {
  if (document.querySelector('dialog[open]')) return;
  if ((ev.ctrlKey || ev.metaKey) && !ev.altKey && ev.key.toLowerCase() === 's') {
    ev.preventDefault();
    if (S.borrador && !$('guardar').disabled) $('editor').requestSubmit();
  } else if (ev.key === 'Escape' && S.elegidos) elegirVarios(false);
});
addEventListener('beforeunload', (ev) => { if (S.sucio || S.tareas.size || convirtiendo()) ev.preventDefault(); });

// ---- Arranque ----
for (const [id, dibujo] of Object.entries({ tabla: 'tabla', textos: 'reemplazar', exportar: 'guardar', importar: 'subir', ajustes: 'ajustes', nuevo: 'mas', carpeta: 'carpeta', 'mas-texto': 'texto', 'mas-archivo': 'archivo', duplicar: 'copiar', eliminar: 'borrar', 't-agregar': 'mas' })) $(id).prepend(icono(dibujo));
$('buscar').before(icono('buscar'));
iniciarLista();
iniciarEditor();
iniciarDatos();
iniciarReemplazo();
$('tabla').onclick = abrirTabla;
$('textos').onclick = () => abrirReemplazo();
$('exportar').onclick = () => guardarCopia();
$('importar').onclick = elegirCopia;
$('carpeta').onclick = elegirCarpeta;
$('f-importar').onchange = async () => { const f = $('f-importar').files[0]; $('f-importar').value = ''; if (f) await cargarCopia(f); };
$('ajustes').onclick = abrirAjustes;
$('a-cambiar').onclick = () => chrome.tabs.create({ url: 'chrome://extensions/shortcuts' });
$('a-historial').onclick = async () => { await chrome.storage.local.remove('historial'); $('a-espacio').textContent = 'Historial de envíos borrado.'; };

for (const fn of [pintarLista, pintarRespaldo, pintarConversion, pintarDatos, pintarPasos, sincronizar]) alRecargar(fn);
canal.addEventListener('message', recargar);
// El botón "Editar" del panel pide abrir un curso.
async function abrirPedido(id) {
  if (!id) return;
  await chrome.storage.session.remove('editar');
  if (cursoDe(id)) { if (S.elegidos) await elegirVarios(false); await abrir(id); }
}
chrome.storage.session.onChanged.addListener((c) => abrirPedido(c.editar?.newValue));

navigator.storage?.persist?.();
await recargar();
pintarEditor();
pintarLista();
abrirPedido((await chrome.storage.session.get('editar')).editar);
