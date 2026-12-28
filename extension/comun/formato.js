// Muestra un texto como lo verá el cliente: *negrita*, _cursiva_, ~tachado~, `código` y enlaces.
const ETIQUETA = { '*': 'strong', _: 'em', '~': 's', '`': 'code' };
// La marca vale si está pegada al texto y no en medio de una palabra, igual que en WhatsApp.
const MARCA = /```([\s\S]+?)```|(?<![\p{L}\p{N}])([*_~`])(?=\S)([^\n]*?\S)\2(?![\p{L}\p{N}])|(https?:\/\/[^\s]+)/u;

export function formatear(texto) {
  const f = document.createDocumentFragment();
  let resto = texto, m;
  while ((m = MARCA.exec(resto))) {
    const [todo, bloque, marca, dentro, enlace] = m;
    const e = document.createElement(bloque ? 'code' : enlace ? 'span' : ETIQUETA[marca]);
    if (enlace) e.className = 'enlace-wa';
    e.append(bloque ?? enlace ?? (marca === '`' ? dentro : formatear(dentro)));
    f.append(resto.slice(0, m.index), e);
    resto = resto.slice(m.index + todo.length);
  }
  f.append(resto);
  return f;
}
