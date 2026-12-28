// Ejecuta un envío paso a paso en el chat abierto. Ante cualquier duda se detiene y avisa; nunca reenvía solo.
(() => {
  if (globalThis.ECW_ACTIVO) return;
  globalThis.ECW_ACTIVO = true;
  const P = globalThis.ECW_PAGINA, mismo = globalThis.ECW_MISMO_CHAT;
  document.getElementById('ecw-capa')?.remove();

  const TIEMPOS = { caja: 8000, previa: 25000, prepararMin: 60000, texto: 3000, salir: 10000, sinMensaje: 15000, sinCheck: 8000, confirmarTexto: 45000, confirmarMin: 90000 };
  let activo = false, detener = false, trabajo = null;

  class Detenido extends Error {}
  class Fallo extends Error { constructor(m, dudoso = false) { super(m); this.dudoso = dudoso; } }

  const dormir = (ms) => new Promise((r) => setTimeout(r, ms));
  async function esperar(fn, ms, cada = 150) {
    const fin = Date.now() + ms;
    for (;;) {
      if (detener) throw new Detenido();
      const v = await fn();
      if (v) return v;
      if (Date.now() > fin) return null;
      await dormir(cada);
    }
  }
  const pausa = (ms) => esperar(() => false, ms);
  // Desde que se pulsa Enviar, detener ya no significa "no salió".
  async function yaEnviado(fn) {
    try { return await fn(); } catch (e) { if (e instanceof Detenido) e.yaSalio = true; throw e; }
  }

  async function guardar() {
    trabajo.latido = Date.now();
    await chrome.storage.local.set({ trabajo });
    if (!activo) return pintarCapa(null);
    const n = Math.min(trabajo.indice + 1, trabajo.pasos.length);
    pintarCapa(`Enviando ${trabajo.cursoNombre} a ${trabajo.chat.titulo}: ${trabajo.pasos[n - 1]?.titulo ?? ''} (${n} de ${trabajo.pasos.length}). No cambies de chat.`);
  }

  // ---- Capa que evita cambiar de chat a mitad del envío ----
  function pintarCapa(texto) {
    let capa = document.getElementById('ecw-capa');
    if (!texto) { capa?.remove(); return; }
    if (!capa) {
      capa = document.createElement('div');
      capa.id = 'ecw-capa';
      const raiz = capa.attachShadow({ mode: 'closed' });
      raiz.innerHTML = `<style>
        :host{position:fixed!important;inset:0;z-index:2147483646;cursor:progress;background:rgba(15,40,33,.12)}
        .b{position:absolute;top:14px;left:50%;transform:translateX(-50%);display:flex;gap:14px;align-items:center;max-width:90vw;padding:10px 12px 10px 18px;border-radius:12px;background:#0f3d32;color:#fff;font:500 14px/1.35 system-ui,sans-serif;box-shadow:0 6px 24px rgba(0,0,0,.3);cursor:default}
        button{font:600 14px system-ui,sans-serif;border:0;border-radius:8px;padding:8px 14px;background:#ffc94d;color:#2b2000;cursor:pointer}
        button:focus-visible{outline:3px solid #fff}</style>
        <div class="b" role="status"><span></span><button type="button">Detener</button></div>`;
      raiz.querySelector('button').addEventListener('click', () => { detener = true; });
      capa.texto = raiz.querySelector('span');
      document.documentElement.append(capa);
    }
    capa.texto.textContent = texto;
  }
  for (const tipo of ['keydown', 'keypress', 'paste', 'drop']) {
    window.addEventListener(tipo, (e) => {
      // Solo se frena lo que teclea la persona; los eventos de la extensión no son "trusted".
      if (!activo || !e.isTrusted || e.target?.id === 'ecw-capa') return;
      if (e.key === 'Escape') detener = true;
      e.preventDefault(); e.stopImmediatePropagation();
    }, true);
  }
  window.addEventListener('beforeunload', (e) => { if (activo) e.preventDefault(); });

  // ---- Verificaciones ----
  function mismoChat(estricto) {
    const a = P.identidad();
    return a.titulo ? mismo(a, trabajo.chat) : !estricto;
  }
  function exigirChat(estricto = true) {
    if (mismoChat(estricto)) return;
    throw new Fallo(P.identidad().titulo === trabajo.chat.titulo
      ? `Este chat también se llama ${trabajo.chat.titulo}, pero no tiene los mensajes de antes. Abre el correcto y presiona Reintentar. Si sí es este, cancela el envío y manda solo lo que falta.`
      : `El chat abierto ya no es ${trabajo.chat.titulo}. Ábrelo de nuevo y presiona Reintentar.`);
  }
  async function exigirListo() {
    if (!navigator.onLine) throw new Fallo('No hay internet. Cuando vuelva, presiona Reintentar.');
    const s = await esperar(() => (P.situacion() === 'listo' ? 'listo' : null), TIEMPOS.caja);
    if (!s) {
      throw new Fallo({
        'sin-sesion': 'WhatsApp Web no tiene la sesión iniciada. Escanea el código QR y presiona Reintentar.',
        cargando: 'WhatsApp Web todavía está cargando. Espera y presiona Reintentar.',
        'sin-chat': `No hay un chat abierto. Abre el de ${trabajo.chat.titulo} y presiona Reintentar.`,
        'previa-abierta': 'Hay un archivo a medio enviar en WhatsApp. Ciérralo o envíalo, y presiona Reintentar.',
        tapado: 'Hay una ventana de WhatsApp abierta encima del chat. Ciérrala y presiona Reintentar.',
        'no-escribible': 'En este chat no se puede escribir. Puede estar bloqueado, ser un grupo solo para administradores o tener mensajes seleccionados.',
      }[P.situacion()] ?? 'WhatsApp Web no respondió a tiempo.');
    }
    // Si la persona estaba leyendo mensajes antiguos, los de antes no están a la vista: se comparan abajo.
    if (!mismoChat(true) && P.identidad().titulo === trabajo.chat.titulo) await P.irAlFinal();
    exigirChat();
    if (P.contenidoCaja(P.cajaTexto())) throw new Fallo('Hay un mensaje a medio escribir en este chat. Envíalo o bórralo, y presiona Reintentar.');
    await P.irAlFinal();
    const ahora = P.identidad();
    if (ahora.titulo === trabajo.chat.titulo) trabajo.chat.huella = ahora.huella;
    exigirChat();
  }

  // ---- Envío de texto ----
  const letras = (t) => t.replace(/[^\p{L}]/gu, '');
  const renglones = (t) => t.split('\n').filter((l) => letras(l)).length;
  const coincide = (caja, texto) => {
    const hay = P.contenidoCaja(caja);
    if (!letras(texto)) return hay.length > 0;
    // También se cuentan los renglones: un texto pegado en un solo bloque no sirve.
    return letras(hay) === letras(texto) && renglones(caja.innerText) >= renglones(texto);
  };
  async function escribir(texto) {
    const formas = [
      (caja) => { const d = new DataTransfer(); d.setData('text/plain', texto); P.pegar(caja, d); },
      // Escribe renglón por renglón, con Mayús+Enter entre ellos como haría una persona.
      async (caja) => {
        for (const [i, linea] of texto.split('\n').entries()) {
          if (i) {
            caja.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', code: 'Enter', keyCode: 13, which: 13, shiftKey: true, bubbles: true, cancelable: true }));
            await dormir(30);
          }
          if (linea) { document.execCommand('insertText', false, linea); await dormir(30); }
        }
      },
    ];
    for (const forma of formas) {
      exigirChat();
      const caja = P.cajaTexto();
      P.seleccionar(caja, false);
      await forma(caja);
      if (await esperar(() => { const c = P.cajaTexto(); return c && coincide(c, texto); }, TIEMPOS.texto)) return;
      exigirChat(); // antes de borrar: en otro chat podría haber un borrador de la persona
      if (!(await P.vaciar())) throw new Fallo('El texto no se escribió bien. Borra lo que quedó en la caja de mensaje y presiona Reintentar.');
    }
    throw new Fallo('No se pudo escribir en WhatsApp. Haz clic en la caja de mensaje y presiona Reintentar. Si sigue igual, usa "Revisar compatibilidad".');
  }

  async function enviarTexto(paso) {
    let antes, b;
    try {
      await escribir(paso.texto);
      if (/https?:\/\//i.test(paso.texto)) await pausa(2500); // deja que WhatsApp arme la vista previa del enlace
      b = await esperar(() => { const x = P.botonEnviarTexto(); return P.habilitado(x) ? x : null; }, 5000);
      if (!b) throw new Fallo('No se encontró el botón Enviar de WhatsApp. Usa "Revisar compatibilidad" en el panel.');
      if (detener) throw new Detenido();
      exigirChat();
      antes = P.foto();
    } catch (e) {
      // La caja estaba vacía al empezar: lo que haya ahora lo escribió la extensión.
      if (mismoChat(true)) await P.vaciar();
      throw e;
    }
    b.click();
    return yaEnviado(async () => {
      if (!(await esperar(() => { const c = P.cajaTexto(); return c && !P.contenidoCaja(c); }, TIEMPOS.salir))) {
        throw new Fallo('WhatsApp no aceptó el mensaje. Mira si quedó en la caja de texto antes de reintentar.', true);
      }
      return confirmar(antes, TIEMPOS.confirmarTexto);
    });
  }

  // ---- Envío de archivos ----
  async function traerArchivo(paso) {
    const partes = [];
    let datos, n = 0;
    do {
      if (detener) throw new Detenido();
      datos = await chrome.runtime.sendMessage({ t: 'trozo', id: paso.archivoId, n });
      if (!datos || datos.error) throw new Fallo(datos?.error ?? 'No se pudo leer el archivo guardado.');
      const bin = atob(datos.datos);
      const bytes = new Uint8Array(bin.length);
      for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
      partes.push(bytes);
    } while (++n < datos.total);
    const tipo = paso.como === 'documento' && /^(video|audio|image)\//.test(datos.tipo) ? 'application/octet-stream' : datos.tipo;
    const file = new File(partes, datos.nombre, { type: tipo });
    if (file.size !== datos.tamano) throw new Fallo('El archivo guardado llegó incompleto. Presiona Reintentar.');
    return file;
  }

  // Desde aquí se sabe si se abrió una vista previa: lo que ya estaba en la página no cuenta,
  // solo un botón Enviar que aparezca después.
  function vigilarPrevia() {
    const pie = P.cajaTexto().closest('footer'), previos = new Set(P.botonesPrevia(pie));
    return () => P.botonesPrevia(pie).find((b) => !previos.has(b)) ?? null;
  }
  // No basta con que falte el botón Enviar: al pulsarlo cambia por una rueda mientras el archivo sale.
  const cerrada = (abierta) => !abierta() && P.situacion() === 'listo';
  async function cerrarPrevia(abierta) {
    // Recién adjuntado el archivo, la vista previa puede tardar un instante en aparecer.
    const limite = Date.now() + 1000;
    while (cerrada(abierta) && Date.now() < limite) await dormir(100);
    // Mientras lee el archivo, WhatsApp no deja cerrarla: se espera a que termine.
    const tope = Date.now() + 60000;
    let fin = Date.now() + 5000, pulsado = 0;
    while (!cerrada(abierta) && Date.now() < fin) {
      const descartar = P.botonDescartar();
      if (P.preparando()) {
        if (detener) pintarCapa('Deteniendo. Espera a que WhatsApp termine de leer el archivo para cerrarlo; no se va a enviar.');
        fin = Math.min(Date.now() + 5000, tope);
      } else if (descartar) descartar.click();
      else if (Date.now() - pulsado > 1500) {
        const cerrar = P.botonCerrarPrevia(abierta() ?? P.encima());
        if (cerrar) { cerrar.click(); pulsado = Date.now(); }
      }
      await dormir(150);
    }
    return cerrada(abierta);
  }

  async function adjuntarPorMenu(file, documento) {
    const entrada = await P.campoArchivo(documento ? 'documento' : 'multimedia');
    if (!entrada) return false;
    const d = new DataTransfer();
    d.items.add(file);
    entrada.files = d.files;
    entrada.dispatchEvent(new Event('change', { bubbles: true }));
    await dormir(200);
    if (P.menuAbierto()) P.cerrarMenu();
    return true;
  }
  function adjuntarPegando(file) {
    const caja = P.cajaTexto();
    if (!caja) return false;
    const d = new DataTransfer();
    d.items.add(file);
    P.seleccionar(caja, false);
    P.pegar(caja, d);
    return true;
  }

  async function enviarArchivo(paso) {
    const file = await traerArchivo(paso);
    exigirChat();
    const abierta = vigilarPrevia(), avisosPrevios = P.avisos();
    // A los archivos pesados se les da más tiempo para que WhatsApp los prepare.
    const preparar = Math.max(TIEMPOS.prepararMin, file.size / 500);
    const documento = paso.como === 'documento' || !/^(video|image)\//.test(file.type);
    // WhatsApp no siempre acepta documentos pegados: para ellos va primero el menú. Fotos y videos se pegan.
    const vias = documento
      ? [() => adjuntarPorMenu(file, true), () => adjuntarPegando(file)]
      : [() => adjuntarPegando(file), () => adjuntarPorMenu(file, false)];

    let adjuntado = false;
    try {
      let previa = null, motivo = null;
      for (const via of vias) {
        exigirChat();
        if (!(await via())) continue;
        adjuntado = true;
        const inicio = Date.now();
        await esperar(() => {
          motivo = P.rechazo(avisosPrevios);
          previa = abierta();
          return motivo || previa || (!P.preparando() && Date.now() - inicio > TIEMPOS.previa);
        }, preparar);
        if (motivo) throw new Fallo(`WhatsApp rechazó el archivo: "${motivo}"`);
        if (previa) break;
        if (P.preparando()) throw new Fallo('WhatsApp no terminó de preparar el archivo.');
        // Algo se abrió, pero sin un botón Enviar conocido. No se adjunta otra vez: quedaría repetido.
        if (P.encima()) throw new Fallo('WhatsApp abrió una ventana que la extensión no reconoce. Usa "Revisar compatibilidad" en el panel.');
      }
      if (!previa) throw new Fallo('WhatsApp no abrió la vista previa del archivo. Presiona Reintentar. Si sigue igual, usa "Revisar compatibilidad".');

      const b = await esperar(() => { const x = abierta(); return P.habilitado(x) ? x : null; }, preparar);
      motivo = P.rechazo(avisosPrevios);
      if (motivo) throw new Fallo(`WhatsApp rechazó el archivo: "${motivo}"`);
      if (!b) throw new Fallo('WhatsApp no terminó de preparar el archivo.');
      await pausa(400);
      exigirChat(false);
    } catch (e) {
      if (adjuntado && !(await cerrarPrevia(abierta))) e.message = `${e.message || 'Lo detuviste.'} Cierra tú la vista previa del archivo en WhatsApp.`;
      throw e;
    }
    const antes = P.foto();
    abierta().click();
    return yaEnviado(async () => {
      if (!(await esperar(() => cerrada(abierta), 30000))) {
        throw new Fallo('La vista previa no se cerró al enviar. Mira en el chat si el archivo salió antes de reintentar.', true);
      }
      // Se da más tiempo a archivos pesados: calcula una subida lenta de 1 Mbps.
      return confirmar(antes, Math.max(TIEMPOS.confirmarMin, (file.size * 8) / 1000), TIEMPOS.sinMensaje + file.size / 2000);
    });
  }

  // Espera el check. Así el texto siguiente no le llega al cliente antes que el video.
  async function confirmar(antes, ms, sinMensaje = TIEMPOS.sinMensaje) {
    let desconocidoDesde = 0;
    const inicio = Date.now();
    const r = await esperar(() => {
      const f = P.nuevaSaliente(antes);
      const e = f ? P.estadoMensaje(f) : 'desconocido';
      if (e === 'enviado') return 'enviado';
      if (e === 'fallo') return 'fallo';
      if (e === 'pendiente') { desconocidoDesde = 0; return null; }
      desconocidoDesde ||= Date.now();
      return Date.now() - desconocidoDesde > (f ? TIEMPOS.sinCheck : sinMensaje) ? 'sin-confirmar' : null;
    }, ms, 250);
    if (r === 'fallo') throw new Fallo('WhatsApp marcó el mensaje con error. Tócalo en el chat para que WhatsApp lo reintente.', true);
    if (!r) throw new Fallo(`Sigue subiendo después de ${Math.round((Date.now() - inicio) / 1000)} segundos. Revisa tu internet y mira si ya apareció el check en el chat.`, true);
    return r;
  }

  // ---- Bucle principal ----
  async function correr() {
    activo = true; detener = false;
    trabajo.estado = 'enviando'; trabajo.error = null;
    try {
      await guardar();
      while (trabajo.indice < trabajo.pasos.length) {
        const paso = trabajo.pasos[trabajo.indice];
        if (paso.estado === 'omitido') { trabajo.indice++; continue; }
        await exigirListo();
        paso.estado = 'enviando';
        await guardar();
        paso.estado = await (paso.tipo === 'texto' ? enviarTexto(paso) : enviarArchivo(paso));
        trabajo.indice++;
        await guardar();
        if (trabajo.indice < trabajo.pasos.length) await pausa(trabajo.pausaMs);
      }
      trabajo.estado = 'terminado';
    } catch (e) {
      const paso = trabajo.pasos[trabajo.indice];
      if (e instanceof Detenido) {
        if (e.yaSalio) { paso.estado = 'sin-confirmar'; trabajo.indice++; }
        else if (paso?.estado === 'enviando') paso.estado = 'pendiente';
        trabajo.estado = trabajo.indice >= trabajo.pasos.length ? 'terminado' : 'pausado';
        trabajo.error = e.message || 'Lo detuviste.';
      } else {
        if (!(e instanceof Fallo)) console.error('[Envío de cursos]', e);
        if (paso) paso.estado = e.dudoso ? 'dudoso' : 'error';
        trabajo.estado = 'pausado';
        trabajo.error = e instanceof Fallo ? e.message
          : /Extension context invalidated/i.test(e?.message) ? 'La extensión se actualizó. Recarga WhatsApp Web (F5).'
          : 'Ocurrió un error inesperado. Mira el chat y presiona Reintentar.';
      }
    } finally {
      activo = false;
      pintarCapa(null);
      await guardar().catch(() => {});
      await anotar().catch(() => {});
    }
  }

  async function anotar() {
    const enviados = trabajo.pasos.filter((p) => p.estado === 'enviado' || p.estado === 'sin-confirmar').length;
    if (!enviados) return;
    const { historial = [] } = await chrome.storage.local.get('historial');
    const hace30 = Date.now() - 30 * 864e5;
    const resto = historial.filter((h) => h.id !== trabajo.id && h.fecha > hace30).slice(-999);
    resto.push({ id: trabajo.id, chat: { titulo: trabajo.chat.titulo, ids: trabajo.chat.ids }, cursoId: trabajo.cursoId, cursoNombre: trabajo.cursoNombre, fecha: Date.now(), enviados, total: trabajo.pasos.length });
    await chrome.storage.local.set({ historial: resto });
  }

  // ---- Revisión de compatibilidad ----
  // No envía nada. Además de buscar las piezas de la página, abre y cierra la vista previa de un archivo de prueba.
  async function revisar() {
    activo = true; detener = false;
    pintarCapa('Revisando si la extensión reconoce WhatsApp Web. No se envía nada.');
    try {
      const r = await P.diagnostico();
      let abre = null, cierra = null;
      if (r.situacion === 'listo' && !P.contenidoCaja(P.cajaTexto())) {
        const abierta = vigilarPrevia();
        try {
          const prueba = new File(['Prueba de la extensión Envío de cursos. No se envía.'], 'prueba-no-enviar.txt', { type: 'text/plain' });
          abre = (await adjuntarPorMenu(prueba, true)) && !!(await esperar(() => P.habilitado(abierta()), 10000));
          r.previa = { situacion: P.situacion(), ...P.nombres() };
        } catch (e) {
          if (!(e instanceof Detenido)) throw e;
        } finally {
          cierra = await cerrarPrevia(abierta);
        }
      }
      Object.assign(r.piezas, { 'Vista previa de archivos': abre, 'Cierre de la vista previa': abre ? cierra : null });
      return r;
    } finally {
      activo = false;
      pintarCapa(null);
    }
  }

  async function atender(m) {
    if (m.t === 'estado') {
      const s = P.situacion();
      return { situacion: s, chat: s === 'listo' ? P.identidad() : null, activo };
    }
    if (m.t === 'detener') { detener = true; return { ok: true }; }
    if (activo) return { error: 'Ya hay un envío en curso.' };
    if (m.t === 'diagnostico') return revisar();
    if (m.t === 'iniciar') {
      const a = P.identidad();
      if (P.situacion() !== 'listo') return { error: 'Abre primero el chat del cliente.' };
      if (!mismo(a, m.trabajo.chat)) return { error: 'Cambiaste de chat. Revisa el nombre y vuelve a enviar.' };
      trabajo = m.trabajo;
    } else if (m.t === 'continuar') {
      trabajo = (await chrome.storage.local.get('trabajo')).trabajo;
      if (!trabajo || trabajo.indice >= trabajo.pasos.length) return { error: 'No hay nada pendiente.' };
      if (activo) return { error: 'Ya hay un envío en curso.' };
      if (m.saltar) { trabajo.pasos[trabajo.indice].estado = m.saltar; trabajo.indice++; }
    } else return { error: 'Orden desconocida.' };
    activo = true;
    correr();
    return { ok: true };
  }
  chrome.runtime.onMessage.addListener((m, origen, responder) => {
    if (origen.id !== chrome.runtime.id || !m?.t || m.t === 'trozo') return;
    atender(m).then(responder, (e) => responder({ error: String(e?.message ?? e) }));
    return true;
  });
})();
