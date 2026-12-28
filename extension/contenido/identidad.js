// Decide si dos lecturas corresponden al mismo chat. La usan la página de WhatsApp y el panel.
globalThis.ECW_MISMO_CHAT = (a, b) => {
  if (!a?.titulo || a.titulo !== b?.titulo) return false;
  // `ids` son los identificadores internos que muestra la página (…@c.us, …@lid, …@g.us). WhatsApp está
  // cambiando de unos a otros y un mismo chat puede mostrar los dos: solo se comparan los del mismo tipo.
  const tipo = (id) => id.split('@')[1];
  const otroId = (a.ids ?? []).some((x) => {
    const comparables = (b.ids ?? []).filter((y) => tipo(y) === tipo(x));
    return comparables.length > 0 && !comparables.includes(x);
  });
  // `huella` son los últimos mensajes a la vista. La página nueva ya no muestra identificadores del chat:
  // si las dos lecturas traen mensajes y ninguno coincide, son dos clientes con el mismo nombre.
  const otraHuella = a.huella?.length > 0 && b.huella?.length > 0 && !a.huella.some((x) => b.huella.includes(x));
  return !otroId && !otraHuella;
};
// Para enviar en un chat que abrió la extensión, y no la persona, no basta con que nada lo contradiga:
// además del nombre, tiene que coincidir algún mensaje o el identificador.
globalThis.ECW_CHAT_SEGURO = (a, b) => globalThis.ECW_MISMO_CHAT(a, b)
  && ((a.huella ?? []).some((x) => b.huella?.includes(x)) || (a.ids ?? []).some((x) => b.ids?.includes(x)));
