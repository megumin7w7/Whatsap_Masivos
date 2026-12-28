// Lectura y manejo de la página de WhatsApp Web. No sabe nada de cursos.
globalThis.ECW_PAGINA = (() => {
  const S = globalThis.ECW_SELECTORES;
  const espera = (ms) => new Promise((r) => setTimeout(r, ms));
  const visible = (el) => {
    if (!el?.isConnected) return false;
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0 && getComputedStyle(el).visibility !== 'hidden';
  };
  const etiquetas = (el) => [el.getAttribute('aria-label'), el.getAttribute('title')].map((t) => (t ?? '').trim().toLowerCase());

  // Entiende las tres formas de escribir una entrada en selectores.js.
  function buscar(s, raiz = document) {
    const [, forma, valor] = /^(icono|etiqueta):(.+)$/.exec(s) ?? [];
    if (forma === 'icono') {
      const dibujos = [...raiz.querySelectorAll('svg > title')].filter((t) => t.textContent.trim() === valor).map((t) => t.parentElement);
      return [...raiz.querySelectorAll(`[data-icon="${valor}"]`), ...dibujos];
    }
    if (forma === 'etiqueta') return [...raiz.querySelectorAll('[aria-label], [title]')].filter((el) => etiquetas(el).includes(valor.toLowerCase()));
    return [...raiz.querySelectorAll(s)];
  }
  const hay = (lista, raiz) => lista.some((s) => buscar(s, raiz).length > 0);
  const primero = (lista, raiz = document) => {
    for (const s of lista) {
      const el = buscar(s, raiz).find(visible);
      if (el) return el;
    }
    return null;
  };
  const boton = (el) => el?.closest('button, [role="button"]') ?? el;
  const habilitado = (el) => el && !el.disabled && el.getAttribute('aria-disabled') !== 'true' && el.getAttribute('aria-busy') !== 'true';

  // Los emojis son imágenes en WhatsApp; su texto está en alt. Los dibujos traen el nombre del icono, que no es texto.
  function textoDe(el) {
    let t = '';
    for (const n of el.childNodes) {
      if (n.nodeType === 3) t += n.data;
      else if (n.nodeType === 1) t += n.tagName === 'IMG' ? n.alt : n.tagName === 'BR' ? '\n' : n.tagName === 'svg' ? '' : textoDe(n);
    }
    return t;
  }

  const limpio = (t) => t.replace(/\s+/g, ' ').trim();

  const chat = () => primero(S.chat);
  const pieChat = () => chat()?.querySelector('footer') ?? null;
  const cajaTexto = () => { const c = chat(); return c && primero(S.cajaTexto, c); };
  const filas = () => [...(chat()?.querySelectorAll(S.mensajes) ?? [])];
  // El identificador puede venir junto al del chat (true_519…@c.us_ABC) o solo (ABC). Interesa el del mensaje.
  const idMensaje = (f) => /^(?:true|false)_[^_]+_([^_]+)/.exec(f.dataset.id)?.[1] ?? f.dataset.id;

  function titulo() {
    const c = chat();
    if (!c) return null;
    for (const s of S.tituloChat) {
      for (const el of c.querySelectorAll(s)) {
        const t = limpio(textoDe(el) || el.getAttribute('title') || '');
        if (t && visible(el)) return t;
      }
    }
    return null;
  }
  // Identificadores internos del chat, si la página los muestra. Distinguen a dos clientes con el mismo nombre.
  function ids() {
    const vistos = new Set();
    for (const el of filas()) {
      const m = /^(?:true|false)_([\w.-]+@[\w.]+)_/.exec(el.dataset.id);
      if (m) vistos.add(m[1]);
    }
    return [...vistos];
  }
  // Si lo que se envía aquí lo leen varias personas, dice qué es: "un grupo" o "una lista de difusión".
  function colectivo(ids) {
    const cabecera = chat()?.querySelector('header');
    const tipo = cabecera && Object.keys(S.colectivos).find((k) => hay(S.colectivos[k], cabecera));
    return tipo ?? (ids.some((x) => x.endsWith('@g.us')) ? 'un grupo' : null);
  }
  function identidad() {
    const i = ids();
    return { titulo: titulo(), ids: i, colectivo: colectivo(i), huella: filas().slice(-40).map(idMensaje) };
  }

  // Lo que tapa la caja de escribir. Una vista previa o una ventana de WhatsApp la cubre sin quitarla de la página.
  function encima() {
    const caja = cajaTexto();
    if (!caja) return null;
    const pie = caja.closest('footer') ?? caja, r = caja.getBoundingClientRect(), y = r.top + r.height / 2;
    const vistos = [0.2, 0.5, 0.8].map((f) => document.elementsFromPoint(r.left + r.width * f, y).find((el) => el.id !== 'ecw-capa'));
    return vistos.every((el) => el && !pie.contains(el) && !el.contains(pie)) ? vistos[1] : null;
  }
  // WhatsApp abrió la vista previa, pero todavía está leyendo el archivo.
  const preparando = () => !!encima() && S.preparando.some((s) => buscar(s).some((el) => visible(el) && !el.closest('#side, footer, [data-id]')));
  function situacion() {
    // La lista puede estar tapada en ventanas angostas; basta con que exista.
    if (!chat() && !S.listaChats.some((s) => document.querySelector(s))) return primero(S.qr) ? 'sin-sesion' : 'cargando';
    if (!chat() || !titulo()) return 'sin-chat';
    const caja = cajaTexto();
    if (caja && !encima()) return 'listo';
    return botonesPrevia().length ? 'previa-abierta' : caja ? 'tapado' : 'no-escribible';
  }

  function botonEnviarTexto() {
    const pie = pieChat();
    return pie ? boton(primero(S.enviar, pie)) : null;
  }
  // La vista previa de un archivo tiene su propio botón enviar, fuera de la barra de escribir del chat.
  function botonesPrevia(pie = null) {
    const barras = [pie, pieChat()], r = new Set();
    for (const s of S.enviar) {
      for (const el of buscar(s)) {
        if (visible(el) && !barras.some((b) => b?.contains(el)) && !el.closest('[data-id], #side, #ecw-capa')) r.add(boton(el));
      }
    }
    return [...r];
  }
  // El botón de cerrar más cercano a `desde`, que es una pieza de la vista previa: puede haber otros
  // en la página, como el de la información del contacto.
  function botonCerrarPrevia(desde) {
    for (const s of S.cerrarPrevia) {
      for (let raiz = desde; raiz; raiz = raiz.parentElement) {
        const el = buscar(s, raiz).find((x) => visible(x) && !x.closest('#side, #ecw-capa, footer, [data-id], [role="tab"]'));
        if (el) return boton(el);
      }
    }
    return null;
  }
  const botonDescartar = () => [...document.querySelectorAll('[role="dialog"] button, [role="alertdialog"] button, [role="dialog"] [role="button"]')]
    .find((b) => visible(b) && (S.descartar.test(textoDe(b).trim()) || S.descartar.test(b.getAttribute('aria-label') ?? ''))) ?? null;

  const contenidoCaja = (caja) => textoDe(caja).replace(/[\u200b\ufeff]/g, '').trim();
  function seleccionar(caja, todo) {
    caja.focus();
    const sel = getSelection();
    sel.selectAllChildren(caja);
    if (!todo) sel.collapseToEnd();
  }
  function pegar(caja, datos) {
    return caja.dispatchEvent(new ClipboardEvent('paste', { clipboardData: datos, bubbles: true, cancelable: true, composed: true }));
  }
  // Borra lo que la extensión escribió. El editor de WhatsApp ignora algunas formas, por eso se prueban varias.
  async function vaciar() {
    const formas = [
      (c) => c.dispatchEvent(new InputEvent('beforeinput', { inputType: 'deleteContentBackward', bubbles: true, cancelable: true })),
      (c) => c.dispatchEvent(new ClipboardEvent('cut', { clipboardData: new DataTransfer(), bubbles: true, cancelable: true })),
      () => document.execCommand('delete'),
    ];
    const vacia = () => { const c = cajaTexto(); return !c || !contenidoCaja(c); };
    for (const forma of formas) {
      if (vacia()) return true;
      const caja = cajaTexto();
      seleccionar(caja, true);
      await espera(60); // el editor se entera de la selección un instante después
      forma(caja);
      for (let i = 0; i < 8 && !vacia(); i++) await espera(50);
    }
    return vacia();
  }

  function estadoMensaje(f) {
    if (hay(S.estado.fallo, f)) return 'fallo';
    if (hay(S.estado.pendiente, f) || hay(S.estado.subiendo, f)) return 'pendiente';
    if (hay(S.estado.enviado, f)) return 'enviado';
    return 'desconocido';
  }
  // La página nueva no marca los mensajes propios: se reconocen porque llevan reloj, check o el aviso de que no salieron.
  // Solo valen los nombres exactos; un patrón amplio como "check" también puede estar en un mensaje del cliente.
  const marcasPropias = ['[data-testid="fail-container"]', ...[...S.estado.pendiente, ...S.estado.enviado].filter((s) => /^(icono|etiqueta):/.test(s))];
  const esSaliente = (f) => /^true_/.test(f.dataset.id) || !!f.closest(S.mensajeSaliente) || !!f.querySelector(S.mensajeSaliente) || hay(marcasPropias, f);

  // Los últimos mensajes del cliente, del más antiguo al más nuevo. Si llegó desde un anuncio, el primero trae también su título.
  function loQueEscribio(max = 12) {
    const textos = [], todas = filas();
    for (let i = todas.length - 1; i >= 0 && textos.length < max; i--) {
      const t = esSaliente(todas[i]) ? '' : limpio(textoDe(todas[i])).slice(0, 500);
      if (t) textos.unshift(t);
    }
    return textos;
  }

  // La foto se toma justo antes de enviar; después, `nuevaSaliente` dice cuál es el mensaje que salió.
  const foto = () => { const f = filas().map(idMensaje); return { ids: new Set(f), ultima: f.at(-1), propia: null }; };
  function nuevaSaliente(antes) {
    const todas = filas(), propia = antes.propia && todas.find((f) => idMensaje(f) === antes.propia);
    if (propia) return propia;
    // WhatsApp puede cargar mensajes antiguos en ese momento. El nuevo está después del último que había o, si el
    // reloj de la PC está mal y quedó más arriba, tiene el reloj de pendiente.
    const corte = todas.findIndex((f) => idMensaje(f) === antes.ultima);
    const f = todas.filter((x, i) => !antes.ids.has(idMensaje(x)) && esSaliente(x) && (i > corte || estadoMensaje(x) === 'pendiente')).at(-1) ?? null;
    antes.propia = f && idMensaje(f);
    return f;
  }

  // Baja hasta el último mensaje, donde aparecerá el nuevo, y espera a que la lista deje de cargar.
  async function irAlFinal(ms = 3000) {
    const fin = Date.now() + ms;
    let ultima = null, quieta = 0;
    while (Date.now() < fin && quieta < 2) {
      let el = filas().at(-1)?.parentElement;
      while (el && el !== chat() && !(el.scrollHeight > el.clientHeight + 4 && /auto|scroll/.test(getComputedStyle(el).overflowY))) el = el.parentElement;
      if (el && el !== chat()) el.scrollTop = el.scrollHeight;
      await espera(100);
      const actual = filas().at(-1)?.dataset.id;
      quieta = actual === ultima ? quieta + 1 : 0;
      ultima = actual;
    }
  }

  // ---- Lista de chats ----
  // WhatsApp abre un chat al bajar el botón del mouse o al soltarlo, según la versión: se hace el clic completo.
  function pulsar(el) {
    const r = el.getBoundingClientRect();
    const datos = { bubbles: true, cancelable: true, composed: true, view: window, button: 0, clientX: r.left + r.width / 2, clientY: r.top + r.height / 2 };
    const puntero = { ...datos, pointerId: 1, pointerType: 'mouse', isPrimary: true };
    el.dispatchEvent(new PointerEvent('pointerdown', { ...puntero, buttons: 1 }));
    el.dispatchEvent(new MouseEvent('mousedown', { ...datos, buttons: 1 }));
    el.dispatchEvent(new PointerEvent('pointerup', puntero));
    el.dispatchEvent(new MouseEvent('mouseup', datos));
    el.dispatchEvent(new MouseEvent('click', datos));
  }
  // Espera a que el chat abierto sea el buscado. Se rinde cuando sus mensajes ya cargaron y no es él.
  async function llego(buscado, esEl, seguir) {
    const fin = Date.now() + 8000;
    let antes = '', quietoDesde = Date.now();
    while (Date.now() < fin && seguir()) {
      if (titulo() === buscado && esEl()) return true;
      const ahora = titulo() + filas().map(idMensaje).join();
      if (ahora !== antes) { antes = ahora; quietoDesde = Date.now(); }
      // En una PC lenta, el nombre aparece antes que los mensajes.
      const cargando = titulo() === buscado && !filas().length;
      if (!cargando && Date.now() - quietoDesde > 2500) return false;
      await espera(100);
    }
    return false;
  }
  // Abre un chat desde la lista de la izquierda. Dos clientes pueden llamarse igual: se prueba cada uno hasta que
  // `esEl` lo confirma. `seguir` permite cortar la búsqueda.
  async function abrirChat(buscado, esEl, seguir = () => true) {
    if (titulo() === buscado && esEl()) return true;
    const lista = S.listaChats.map((s) => document.querySelector(s)).find(Boolean);
    if (!lista) return false;
    const probadas = new Set(), fin = Date.now() + 40000;
    const recorrer = async () => {
      lista.scrollTop = 0;
      for (let vuelta = 0; vuelta < 60 && Date.now() < fin && seguir(); vuelta++) {
        await espera(120); // la lista solo dibuja las filas que están a la vista
        for (const fila of lista.querySelectorAll(S.filaChat)) {
          const el = S.nombreEnLista.map((s) => fila.querySelector(s)).find(Boolean);
          if (!el || limpio(textoDe(el) || el.getAttribute('title') || '') !== buscado) continue;
          // Las filas se reutilizan al desplazar la lista: se distinguen por su posición.
          const lugar = Math.round(el.getBoundingClientRect().top + lista.scrollTop);
          if (probadas.has(lugar)) continue;
          probadas.add(lugar);
          pulsar(el);
          if (await llego(buscado, esEl, seguir)) return true;
          if (!seguir()) return false;
        }
        if (lista.scrollTop + lista.clientHeight >= lista.scrollHeight - 4) break;
        lista.scrollTop += lista.clientHeight * 0.8;
      }
      return false;
    };
    if (await recorrer()) return true;
    // Con el filtro "No leídos" u otro, el chat puede no estar en la lista.
    const todos = boton(primero(S.filtroTodos));
    if (!todos || !seguir() || ['aria-selected', 'aria-pressed', 'aria-checked'].some((a) => todos.getAttribute(a) === 'true')) return false;
    pulsar(todos);
    await espera(300);
    probadas.clear();
    return recorrer();
  }

  // La vista previa del enlace que se está escribiendo ya terminó de cargar.
  const enlaceListo = () => { const e = primero(S.previaEnlace); return !!e && !hay([...S.preparando, ...S.estado.subiendo], e); };

  // Avisos a la vista. La vista previa también puede ser un "dialog" y mostrar el nombre del archivo:
  // lo que tiene caja de texto o botón enviar no es un aviso.
  const avisos = () => [...document.querySelectorAll(S.avisos)]
    .filter((el) => visible(el) && !el.closest('#ecw-capa') && !el.querySelector('[contenteditable="true"]') && !hay(S.enviar, el))
    .map((el) => ({ el, texto: (el.innerText ?? '').replace(/\s+/g, ' ').trim() })); // los dibujos (svg) no tienen innerText
  // Un rechazo que no estaba entre los avisos `previos`.
  const rechazo = (previos = []) => avisos()
    .find((a) => a.texto.length < 400 && S.textoDeRechazo.test(a.texto) && !previos.some((p) => p.el === a.el && p.texto === a.texto))
    ?.texto.slice(0, 180) ?? null;

  function entradas() {
    const todas = [...document.querySelectorAll('input[type="file"]')];
    const acepta = (i) => i.accept || '';
    return {
      // Solo image/* sería el selector de stickers; por eso se exige que también acepte video.
      multimedia: todas.find((i) => /image/.test(acepta(i)) && /video/.test(acepta(i))) ?? null,
      documento: todas.find((i) => acepta(i) === '*' || acepta(i) === '*/*' || acepta(i) === '') ?? null,
    };
  }
  const botonAdjuntar = () => { const c = chat(); return c && boton(primero(S.adjuntar, pieChat() ?? c)); };
  const opcionMenu = (cual) => [...document.querySelectorAll('[role="menuitem"]')].find((o) => visible(o)
    && (S.menu[cual].texto.test((o.getAttribute('aria-label') ?? textoDe(o)).trim()) || hay(S.menu[cual].iconos, o))) ?? null;
  const menuAbierto = () => botonAdjuntar()?.getAttribute('aria-expanded') === 'true';
  function cerrarMenu() {
    const b = botonAdjuntar();
    if (b?.getAttribute('aria-expanded') === 'false') return;
    if (b) b.click();
    else (document.activeElement ?? document.body).dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', code: 'Escape', keyCode: 27, which: 27, bubbles: true }));
  }
  // Al tocar una opción del menú, WhatsApp crea un campo de archivo y lo abre. Se toma ese campo y se evita
  // que salga la ventana de Windows para elegir archivos.
  async function campoDeOpcion(opcion) {
    let campo = null;
    const tomar = (e) => { if (e.target.matches?.('input[type="file"]')) { campo = e.target; e.preventDefault(); } };
    window.addEventListener('click', tomar, true);
    opcion.click();
    for (let i = 0; i < 20 && !campo; i++) await espera(50);
    window.removeEventListener('click', tomar, true);
    return campo;
  }
  // Devuelve el campo de archivo pedido. Si hace falta, abre el menú de adjuntar.
  async function campoArchivo(cual, ms = 2500) {
    if (entradas()[cual]) return entradas()[cual];
    const b = botonAdjuntar();
    if (!b) return null;
    b.click();
    const fin = Date.now() + ms;
    while (Date.now() < fin) {
      await espera(100);
      if (entradas()[cual]) return entradas()[cual];
      const opcion = opcionMenu(cual), campo = opcion && (await campoDeOpcion(opcion));
      if (campo) return campo;
      if (opcion) break;
    }
    cerrarMenu();
    return null;
  }

  // Nombres técnicos que muestra la página en este momento, sin textos ni datos de clientes.
  function nombres() {
    const orden = (lista) => [...new Set(lista)].filter((x) => /^[a-z][\w-]*$/i.test(x) && !/\d{4}/.test(x)).sort().slice(0, 200);
    return {
      iconos: orden([...[...document.querySelectorAll('[data-icon]')].map((e) => e.dataset.icon), ...[...document.querySelectorAll('svg > title')].map((e) => e.textContent.trim()).filter((t) => t.includes('-'))]),
      marcas: orden([...document.querySelectorAll('[data-testid]')].flatMap((e) => e.dataset.testid.split(/\s+/)).filter((x) => !x.startsWith('conv-msg'))),
      campos: [...document.querySelectorAll('input[type="file"]')].map((i) => i.accept),
    };
  }
  // Abre el menú de adjuntar, mira qué opciones trae y lo cierra. No toca ninguna.
  async function revisarMenu() {
    const ver = () => { const e = entradas(); return { documento: !!(e.documento ?? opcionMenu('documento')), multimedia: !!(e.multimedia ?? opcionMenu('multimedia')) }; };
    let menu = ver();
    const abrir = situacion() === 'listo' && !(menu.documento && menu.multimedia);
    if (abrir) {
      botonAdjuntar()?.click();
      for (let i = 0; i < 20 && !(menu.documento && menu.multimedia); i++) { await espera(100); menu = ver(); }
    }
    const vistos = nombres();
    if (abrir) cerrarMenu();
    return { menu, vistos };
  }
  // Revisión que no envía nada: dice qué piezas de la página se encuentran.
  async function diagnostico() {
    const f = filas(), salientes = f.filter(esSaliente), caja = cajaTexto(), antes = situacion();
    const { menu, vistos } = await revisarMenu();
    return {
      situacion: antes,
      piezas: {
        'Lista de chats': !!primero(S.listaChats)?.querySelector(S.nombreEnLista.join()),
        'Chat abierto': !!chat(),
        'Nombre del chat': !!titulo(),
        'Caja para escribir': !!cajaTexto(),
        'Botón adjuntar': !!botonAdjuntar(),
        'Mensajes del chat': f.length > 0,
        'Mensajes enviados por ti': salientes.length > 0,
        'Estado de envío (checks)': salientes.some((x) => estadoMensaje(x) === 'enviado'),
        'Menú adjuntar, documento': menu.documento,
        'Menú adjuntar, fotos y videos': menu.multimedia,
      },
      ...vistos,
      atributosCaja: caja ? caja.getAttributeNames() : [],
      idioma: document.documentElement.lang,
      navegador: navigator.userAgent.match(/(Edg|Chrome)\/[\d.]+/g)?.join(' '),
    };
  }

  return {
    habilitado, cajaTexto, identidad, encima, preparando, situacion, botonEnviarTexto, botonesPrevia, botonCerrarPrevia, botonDescartar,
    contenidoCaja, seleccionar, pegar, vaciar, loQueEscribio, abrirChat, enlaceListo, foto, nuevaSaliente, estadoMensaje, irAlFinal, avisos, rechazo,
    campoArchivo, menuAbierto, cerrarMenu, nombres, diagnostico,
  };
})();
