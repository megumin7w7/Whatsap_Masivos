// Ejecuta los envíos paso a paso: el del chat abierto o, uno tras otro, los de la cola. Ante cualquier duda se
// detiene y avisa; nunca reenvía solo.
(() => {
  if (globalThis.ECW_ACTIVO) return;
  globalThis.ECW_ACTIVO = true;
  const P = globalThis.ECW_PAGINA, capa = globalThis.ECW_CAPA, mismo = globalThis.ECW_MISMO_CHAT, seguro = globalThis.ECW_CHAT_SEGURO;
  document.getElementById('ecw-capa')?.remove();

  const TIEMPOS = { caja: 8000, previa: 25000, prepararMin: 60000, texto: 3000, enlace: 2500, salir: 10000, sinMensaje: 15000, sinCheck: 8000, confirmarTexto: 45000, confirmarMin: 90000, respiro: 600 };
  let activo = false, detener = false, trabajo = null, ultimoEnvio = 0;

  class Detenido extends Error {}
  // dudoso: puede que el mensaje sí haya salido. delChat: el problema es solo de este chat y la cola puede seguir con otro.
  class Fallo extends Error { constructor(m, { dudoso = false, delChat = false } = {}) { super(m); Object.assign(this, { dudoso, delChat }); } }

  // ---- Esperas ----
  // Se vuelve a mirar en cuanto la página cambia, sin esperar al reloj. Es más rápido y, si WhatsApp queda en otra
  // pestaña, Chrome atrasa los relojes pero no estos avisos.
  const cambios = (() => {
    const esperan = new Set();
    let ultimo = 0, reloj = 0;
    const avisar = () => {
      clearTimeout(reloj);
      reloj = 0; ultimo = performance.now();
      for (const listo of [...esperan]) listo();
    };
    const vigia = new MutationObserver(() => {
      if (!esperan.size) return;
      if (performance.now() - ultimo > 50) avisar();
      else reloj ||= setTimeout(avisar, 50);
    });
    return {
      empezar: () => vigia.observe(document.body, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ['aria-disabled', 'aria-busy', 'aria-label', 'disabled', 'data-icon', 'data-id'] }),
      parar: () => { vigia.disconnect(); avisar(); },
      siguiente: (ms) => new Promise((ok) => {
        const listo = () => { clearTimeout(t); esperan.delete(listo); ok(); };
        const t = setTimeout(listo, ms);
        esperan.add(listo);
      }),
    };
  })();
  const dormir = (ms) => new Promise((r) => setTimeout(r, ms));
  async function esperar(fn, ms, cada = 150) {
    const fin = Date.now() + ms;
    for (;;) {
      if (detener) throw new Detenido();
      const v = await fn();
      if (v) return v;
      const falta = fin - Date.now();
      if (falta < 0) return null;
      await cambios.siguiente(Math.min(cada, falta + 1));
    }
  }
  const pausa = (ms) => esperar(() => false, ms);
  // Desde que se pulsa Enviar, detener ya no significa "no salió".
  async function yaEnviado(fn) {
    try { return await fn(); } catch (e) { if (e instanceof Detenido) e.yaSalio = true; throw e; }
  }

  // ---- Avance ----
  const alDetener = () => { detener = true; };
  const conCola = (texto) => (trabajo.cola ? `Cliente ${trabajo.cola.n} de ${trabajo.cola.de}. ${texto}` : texto);
  async function guardar() {
    trabajo.latido = Date.now();
    await chrome.storage.local.set({ trabajo });
    if (!activo) return;
    const total = trabajo.pasos.length, n = Math.min(trabajo.indice + 1, total);
    capa.pintar({
      titulo: `${trabajo.chat.titulo} · ${trabajo.cursoNombre}`,
      detalle: conCola(`Enviando ${trabajo.pasos[n - 1]?.titulo ?? ''} (${n} de ${total}). No cambies de chat.`),
      avance: Math.max(0.04, trabajo.indice / total),
    }, alDetener);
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
  const PROBLEMAS = {
    'sin-sesion': () => 'WhatsApp Web no tiene la sesión iniciada. Escanea el código QR y presiona Reintentar.',
    cargando: () => 'WhatsApp Web todavía está cargando. Espera y presiona Reintentar.',
    'sin-chat': () => `No hay un chat abierto. Abre el de ${trabajo.chat.titulo} y presiona Reintentar.`,
    'previa-abierta': () => 'Hay un archivo a medio enviar en WhatsApp. Ciérralo o envíalo, y presiona Reintentar.',
    tapado: () => 'Hay una ventana de WhatsApp abierta encima del chat. Ciérrala y presiona Reintentar.',
    'no-escribible': () => 'En este chat no se puede escribir. Puede estar bloqueado, ser un grupo solo para administradores o tener mensajes seleccionados.',
  };
  function exigirInternet() {
    if (!navigator.onLine) throw new Fallo('No hay internet. Cuando vuelva, presiona Reintentar.');
  }
  // Espera a que la página quede en una de las situaciones pedidas.
  async function exigirSituacion(...buenas) {
    if (await esperar(() => buenas.includes(P.situacion()), TIEMPOS.caja)) return;
    const s = P.situacion();
    throw new Fallo(PROBLEMAS[s]?.() ?? 'WhatsApp Web no respondió a tiempo.', { delChat: s === 'no-escribible' });
  }
  async function exigirListo() {
    exigirInternet();
    await exigirSituacion('listo');
    // Si la persona estaba leyendo mensajes antiguos, los de antes no están a la vista: se comparan abajo.
    if (!mismoChat(true) && P.identidad().titulo === trabajo.chat.titulo) await P.irAlFinal();
    exigirChat();
    if (P.contenidoCaja(P.cajaTexto())) throw new Fallo('Hay un mensaje a medio escribir en este chat. Envíalo o bórralo, y presiona Reintentar.', { delChat: true });
    await P.irAlFinal();
    const ahora = P.identidad();
    if (ahora.titulo === trabajo.chat.titulo) trabajo.chat.huella = ahora.huella;
    exigirChat();
  }
  // Solo para la cola: abre el chat del cliente y confirma que es el suyo antes de escribir nada.
  async function abrirSuChat() {
    exigirInternet();
    await exigirSituacion('listo', 'sin-chat', 'no-escribible');
    const { titulo } = trabajo.chat;
    capa.pintar({ titulo: `${titulo} · ${trabajo.cursoNombre}`, detalle: conCola('Abriendo su chat.') }, alDetener);
    const abierto = await P.abrirChat(titulo, () => seguro(P.identidad(), trabajo.chat), () => !detener);
    if (detener) throw new Detenido();
    if (!abierto) throw new Fallo(`No se encontró el chat de ${titulo} en la lista de WhatsApp. Ábrelo tú y presiona Reintentar.`, { delChat: true });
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
      // Deja que WhatsApp arme la vista previa del enlace. Si no aparece, se envía igual.
      if (/https?:\/\//i.test(paso.texto)) await esperar(P.enlaceListo, TIEMPOS.enlace);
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
    ultimoEnvio = Date.now();
    adelantar();
    return yaEnviado(async () => {
      if (!(await esperar(() => { const c = P.cajaTexto(); return c && !P.contenidoCaja(c); }, TIEMPOS.salir))) {
        throw new Fallo('WhatsApp no aceptó el mensaje. Mira si quedó en la caja de texto antes de reintentar.', { dudoso: true });
      }
      return confirmar(antes, TIEMPOS.confirmarTexto);
    });
  }

  // ---- Envío de archivos ----
  const aBytes = (base64) => {
    if (Uint8Array.fromBase64) return Uint8Array.fromBase64(base64);
    const bin = atob(base64), bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    return bytes;
  };
  async function descargar(id) {
    const partes = [];
    let datos, n = 0;
    do {
      datos = await chrome.runtime.sendMessage({ t: 'trozo', id, n });
      if (!datos || datos.error) throw new Fallo(datos?.error ?? 'No se pudo leer el archivo guardado.');
      partes.push(aBytes(datos.datos));
    } while (++n < datos.total);
    const blob = new Blob(partes);
    if (blob.size !== datos.tamano) throw new Fallo('El archivo guardado llegó incompleto. Presiona Reintentar.');
    return { blob, nombre: datos.nombre, tipo: datos.tipo };
  }
  // Lo traído se guarda hasta terminar: en una cola, el mismo brochure sirve para varios clientes.
  const traidos = new Map(), MEMORIA = 96 * 1024 * 1024;
  function traer(id) {
    const p = traidos.get(id) ?? descargar(id);
    traidos.delete(id);
    traidos.set(id, p); // el último en usarse queda al final
    p.then(async () => {
      let suma = 0;
      for (const [otro, q] of [...traidos].reverse()) {
        suma += (await q.catch(() => null))?.blob.size ?? 0;
        if (suma > MEMORIA && otro !== id) traidos.delete(otro);
      }
    }, () => traidos.delete(id)); // si falla, la próxima vez se pide de nuevo
    return p;
  }
  // Mientras sale un mensaje se va trayendo el archivo del siguiente.
  function adelantar() {
    const sigue = trabajo.pasos[trabajo.indice + 1];
    if (sigue?.archivoId && sigue.estado === 'pendiente') traer(sigue.archivoId).catch(() => {});
  }
  async function traerArchivo(paso) {
    let r = null;
    const p = traer(paso.archivoId).then((a) => { r = { a }; }, (e) => { r = { e }; });
    while (!r) {
      if (detener) throw new Detenido();
      await Promise.race([p, dormir(150)]);
    }
    if (r.e) throw r.e;
    const { blob, nombre, tipo } = r.a;
    return new File([blob], nombre, { type: paso.como === 'documento' && /^(video|audio|image)\//.test(tipo) ? 'application/octet-stream' : tipo });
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
        if (detener) capa.pintar({ titulo: 'Deteniendo…', detalle: 'WhatsApp está terminando de leer el archivo. No se va a enviar.' }, alDetener);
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
    ultimoEnvio = Date.now();
    adelantar();
    return yaEnviado(async () => {
      if (!(await esperar(() => cerrada(abierta), 30000))) {
        throw new Fallo('La vista previa no se cerró al enviar. Mira en el chat si el archivo salió antes de reintentar.', { dudoso: true });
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
    if (r === 'fallo') throw new Fallo('WhatsApp marcó el mensaje con error. Tócalo en el chat para que WhatsApp lo reintente.', { dudoso: true });
    if (!r) throw new Fallo(`Sigue subiendo después de ${Math.round((Date.now() - inicio) / 1000)} segundos. Revisa tu internet y mira si ya apareció el check en el chat.`, { dudoso: true });
    return r;
  }

  // ---- Un envío ----
  const salio = (p) => ['enviado', 'sin-confirmar', 'dudoso'].includes(p.estado);
  // Lo lleva hasta el final o hasta que algo lo detiene.
  async function hacer() {
    const inicio = Date.now();
    trabajo.estado = 'enviando'; trabajo.error = null; trabajo.saltar = false;
    try {
      await guardar();
      if (trabajo.espera) await descansar();
      if (trabajo.abrir) await abrirSuChat();
      while (trabajo.indice < trabajo.pasos.length) {
        const paso = trabajo.pasos[trabajo.indice];
        if (paso.estado === 'omitido') { trabajo.indice++; continue; }
        await exigirListo();
        paso.estado = 'enviando';
        await guardar();
        paso.estado = await (paso.tipo === 'texto' ? enviarTexto(paso) : enviarArchivo(paso));
        trabajo.indice++;
        await guardar();
        // La pausa se cuenta desde que se pulsó Enviar: lo que demoró en salir un video ya es espera.
        if (trabajo.indice < trabajo.pasos.length) await pausa(Math.max(TIEMPOS.respiro, trabajo.pausaMs - (Date.now() - ultimoEnvio)));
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
        trabajo.saltar = !!e.delChat && !trabajo.pasos.some(salio);
      }
    } finally {
      trabajo.ms = (trabajo.ms ?? 0) + Date.now() - inicio;
      if (!trabajo.cola) soltar();
      await guardar().catch(() => {});
      await anotar().catch(() => {});
    }
  }
  function soltar() {
    activo = false;
    capa.quitar();
  }

  async function anotar() {
    const enviados = trabajo.pasos.filter((p) => p.estado === 'enviado' || p.estado === 'sin-confirmar').length;
    if (!enviados) return;
    const { historial = [] } = await chrome.storage.local.get('historial');
    const hace30 = Date.now() - 30 * 864e5;
    const resto = historial.filter((h) => h.id !== trabajo.id && h.fecha > hace30).slice(-1999);
    resto.push({
      id: trabajo.id, chat: { titulo: trabajo.chat.titulo, ids: trabajo.chat.ids }, cursoId: trabajo.cursoId, cursoNombre: trabajo.cursoNombre,
      fecha: Date.now(), enviados, total: trabajo.pasos.length, segundos: Math.round(trabajo.ms / 1000),
    });
    await chrome.storage.local.set({ historial: resto });
  }

  // ---- Cola de clientes ----
  // La lista la guarda el servicio de la extensión (fondo.js); aquí se atiende a un cliente a la vez.
  const alFondo = (op, datos) => chrome.runtime.sendMessage({ t: 'cola', op, ...datos });
  let saltados = 0;
  async function descansar() {
    capa.pintar({
      titulo: `Sigue ${trabajo.chat.titulo}`, detalle: conCola(`${trabajo.cursoNombre}, después de una pausa corta.`),
      avance: (trabajo.cola.n - 1) / trabajo.cola.de, cuenta: trabajo.espera,
    }, alDetener);
    await pausa(trabajo.espera);
    trabajo.espera = 0;
  }
  // Cierra el turno de este cliente y trae al que sigue. Devuelve null si la cola terminó o si hay que parar.
  async function siguienteCliente() {
    const fallo = trabajo.estado === 'pausado';
    saltados = fallo ? saltados + 1 : 0;
    if (fallo && (!trabajo.saltar || saltados > 1)) {
      // Con dos seguidos, lo más probable es que el problema sea de la página y no de los chats.
      if (trabajo.saltar) trabajo.error = `La cola se detuvo porque dos chats seguidos dieron problemas. ${trabajo.error}`;
      trabajo.saltar = false;
      soltar();
      await guardar();
      return null; // el cliente queda en turno hasta que la persona decida qué hacer con él
    }
    const anterior = { id: trabajo.cola.id, n: trabajo.cola.n, estado: fallo ? 'fallo' : 'listo', detalle: trabajo.error };
    const r = await alFondo(detener ? 'cerrar' : 'siguiente', { anterior });
    if (r?.trabajo) return r.trabajo;
    Object.assign(trabajo, { estado: 'terminado', finCola: true });
    soltar();
    await guardar();
    return null;
  }

  async function correr() {
    activo = true; detener = false; saltados = 0;
    avisarPaneles();
    cambios.empezar();
    try {
      await hacer();
      while (trabajo.cola) {
        const sigue = await siguienteCliente();
        if (!sigue) break;
        trabajo = sigue;
        await hacer();
      }
    } catch (e) {
      console.error('[Envío de cursos]', e);
    } finally {
      soltar();
      cambios.parar();
      traidos.clear();
      avisarPaneles();
    }
  }

  // ---- Paneles abiertos ----
  // El panel no pregunta a cada rato: se le avisa cuando cambia algo de lo que muestra. Sin paneles no se mira nada.
  const paneles = new Set();
  let avisado = '', mirar = 0, respaldo = 0;
  const vigiaPanel = new MutationObserver(() => { mirar ||= setTimeout(avisarPaneles, 250); });
  function leerEstado() {
    const situacion = activo ? 'ocupado' : P.situacion(), listo = situacion === 'listo';
    return { situacion, activo, chat: listo ? P.identidad() : null, escribio: listo ? P.loQueEscribio() : [] };
  }
  function avisarPaneles() {
    clearTimeout(mirar);
    mirar = 0;
    if (!paneles.size) return;
    const estado = leerEstado(), firma = JSON.stringify(estado);
    if (firma === avisado) return;
    avisado = firma;
    for (const p of paneles) { try { p.postMessage(estado); } catch { paneles.delete(p); } }
  }
  chrome.runtime.onConnect.addListener((p) => {
    if (p.name !== 'panel') return;
    if (!paneles.size) {
      vigiaPanel.observe(document.body, { childList: true, subtree: true, characterData: true });
      respaldo = setInterval(avisarPaneles, 3000); // por si algo cambió sin tocar la página, como una animación que termina
    }
    paneles.add(p);
    p.onDisconnect.addListener(() => {
      paneles.delete(p);
      if (!paneles.size) { vigiaPanel.disconnect(); clearInterval(respaldo); }
    });
    avisado = '';
    avisarPaneles();
  });

  // ---- Revisión de compatibilidad ----
  // No envía nada. Además de buscar las piezas de la página, abre y cierra la vista previa de un archivo de prueba.
  async function revisar() {
    activo = true; detener = false;
    capa.pintar({ titulo: 'Revisando WhatsApp Web', detalle: 'Se comprueba que la extensión lo reconoce. No se envía nada.' }, alDetener);
    avisarPaneles();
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
      soltar();
      avisarPaneles();
    }
  }

  async function atender(m) {
    if (m.t === 'detener') { detener = true; return { ok: true }; }
    if (activo) return { error: 'Ya hay un envío en curso.' };
    if (m.t === 'diagnostico') return revisar();
    if (m.t === 'abrir') {
      const conHuella = m.chat.huella?.length || m.chat.ids?.length;
      const abierto = await P.abrirChat(m.chat.titulo, () => !conHuella || seguro(P.identidad(), m.chat), () => !activo);
      return abierto ? { ok: true } : { error: `No se encontró el chat de ${m.chat.titulo} en la lista de WhatsApp.` };
    }
    if (m.t === 'iniciar') {
      const a = P.identidad();
      if (P.situacion() !== 'listo') return { error: 'Abre primero el chat del cliente.' };
      if (!mismo(a, m.trabajo.chat)) return { error: 'Cambiaste de chat. Revisa el nombre y vuelve a enviar.' };
      trabajo = m.trabajo;
    } else if (m.t === 'continuar') {
      const guardado = (await chrome.storage.local.get('trabajo')).trabajo;
      if (activo) return { error: 'Ya hay un envío en curso.' };
      if (!guardado || guardado.indice >= guardado.pasos.length) return { error: 'No hay nada pendiente.' };
      trabajo = guardado;
      if (m.saltar) { trabajo.pasos[trabajo.indice].estado = m.saltar; trabajo.indice++; }
    } else if (m.t === 'cola') {
      activo = true; // desde ya: dos clics seguidos no deben empezar dos veces
      const r = await alFondo('empezar').catch(() => null);
      if (!r?.trabajo) { activo = false; return { error: r?.error ?? 'No hay clientes esperando en la cola.' }; }
      trabajo = r.trabajo;
    } else return { error: 'Orden desconocida.' };
    correr();
    return { ok: true };
  }
  chrome.runtime.onMessage.addListener((m, origen, responder) => {
    if (origen.id !== chrome.runtime.id || !m?.t || m.t === 'trozo') return;
    atender(m).then(responder, (e) => responder({ error: String(e?.message ?? e) }));
    return true;
  });
})();
