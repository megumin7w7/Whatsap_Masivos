// Todo lo que depende de cómo está hecha la página de WhatsApp Web vive en este archivo.
// Si WhatsApp cambia algo, se corrige aquí. Cada lista va de lo más confiable a lo menos y conserva los
// nombres anteriores: WhatsApp cambia la página por partes y no a todas las personas el mismo día.
//
// Cada entrada es un selector CSS o una de estas formas:
//   icono:nombre     icono con ese nombre, en data-icon o en el <title> del dibujo (los iconos nuevos solo tienen el título)
//   etiqueta:texto   elemento cuyo aria-label o title es ese texto, sin contar mayúsculas ni espacios de los extremos
globalThis.ECW_SELECTORES = {
  listaChats: ['#pane-side', '[data-testid="chat-list"]', '#side [role="grid"]'],
  // El nombre del cliente en cada fila de esa lista, para abrir los chats de la cola.
  filaChat: '[role="row"], [role="listitem"]',
  nombreEnLista: ['[data-testid="cell-frame-title"]', 'span[dir="auto"][title]', 'span[dir="auto"]'],
  filtroTodos: ['[data-testid="all-filter"]', '#all-filter'],
  qr: ['canvas[aria-label*="QR" i]', '[data-ref] canvas', 'canvas[aria-label*="Scan" i]', 'canvas[aria-label*="Escanea" i]'],
  chat: ['#main', '[data-testid="conversation-panel-wrapper"]'],
  tituloChat: ['header [data-testid~="conversation-info-header-chat-title"]', 'header span[dir="auto"]', 'header span[title]'],
  // Chats que leen varias personas. El panel lo advierte antes de enviar.
  colectivos: {
    'un grupo': ['etiqueta:Información del grupo', 'etiqueta:Group info'],
    'una lista de difusión': ['etiqueta:Información de la lista de difusión', 'etiqueta:Broadcast list info'],
  },
  cajaTexto: [
    'footer [contenteditable="true"][data-lexical-editor="true"]',
    'footer [contenteditable="true"][role="textbox"]',
    'footer [contenteditable="true"][data-tab]',
    'footer [contenteditable="true"]',
  ],
  // La vista previa de un enlace, sobre la caja de escribir. Mientras carga, el mensaje saldría sin ella.
  previaEnlace: ['[data-testid="compose-box-link-preview"]'],
  // Botón enviar, en el chat y en la vista previa de archivos. Mientras la vista previa prepara
  // el archivo, el icono es una rueda y solo queda la etiqueta "Enviar 1 seleccionado".
  enviar: [
    'icono:ic-send-filled', 'icono:wds-ic-send-filled', 'icono:send', '[data-icon^="wds-ic-send"]', '[data-testid="send"]',
    'button[aria-label="Enviar"]', '[role="button"][aria-label="Enviar"]', 'button[aria-label="Send"]', '[role="button"][aria-label="Send"]',
    '[role="button"][aria-label^="Enviar "][aria-label*="seleccionado"]', '[role="button"][aria-label^="Send "][aria-label*="selected"]',
  ],
  // Con un documento, la vista previa es al inicio solo esta rueda: sin Enviar y sin Cerrar.
  preparando: ['[data-testid="loading-spinner"]', '[data-visualcompletion="loading-state"]'],
  cerrarPrevia: [
    '[data-testid="media-editor-preview-close"]', '[data-testid="close-button"]',
    'icono:x-viewer', 'icono:ic-close', 'icono:wds-ic-close', 'icono:x', 'icono:x-alt',
    'button[aria-label="Cerrar"]', '[role="button"][aria-label="Cerrar"]', 'button[aria-label="Close"]', '[role="button"][aria-label="Close"]',
  ],
  // Al cerrar la vista previa, WhatsApp pregunta si se descarta el archivo.
  descartar: /^(descartar|discard)$/i,
  adjuntar: [
    'button[aria-label="Adjuntar"]', '[role="button"][aria-label="Adjuntar"]', 'button[aria-label="Attach"]', '[role="button"][aria-label="Attach"]',
    '[title="Adjuntar"]', '[title="Attach"]',
    'icono:ic-add', 'icono:ic-attach-file', 'icono:plus-rounded', 'icono:attach-menu-plus', 'icono:clip', 'icono:plus', '[data-icon^="wds-ic-plus"]',
  ],
  menu: {
    documento: { texto: /^document(o|os|s)?$/i, iconos: ['icono:ic-description-filled'] },
    multimedia: { texto: /^(fotos y v[ií]deos|photos (&|and) videos)$/i, iconos: ['icono:ic-filter-filled'] },
  },
  mensajes: '[data-id]',
  mensajeSaliente: '.message-out, [data-icon="tail-out"]',
  estado: {
    pendiente: ['icono:wds-ic-status-pending', 'icono:msg-time', '[data-icon*="status-time"]', '[data-icon*="clock"]', 'etiqueta:Pendiente', 'etiqueta:Pending'],
    enviado: [
      'icono:wds-ic-delivered', 'icono:wds-ic-read', '[data-icon*="check"]',
      'etiqueta:Enviado', 'etiqueta:Entregado', 'etiqueta:Leído', 'etiqueta:Sent', 'etiqueta:Delivered', 'etiqueta:Read',
    ],
    fallo: ['[data-testid="fail-container"]', 'icono:ic-error', '[data-icon*="error"]', '[data-icon*="alert"]', '[data-icon*="failed"]'],
    subiendo: ['[role="progressbar"]'],
  },
  avisos: '[role="dialog"], [role="alertdialog"], [role="alert"], [role="status"], [data-animate-modal-popup="true"], [data-testid="popup-contents"]',
  textoDeRechazo: /no (es|está|son|están) (compatible|admitid)|no tienen? contenido|error al (cargar|subir|añadir)|no se (pudo|pudieron|puede|pueden|admite)|demasiado (grande|pesad)|supera|excede|límite|not supported|unsupported|too (large|big)|exceed|limit|couldn.t|can.t (be )?(add|send)|is empty/i,
};
