// Pone el tema claro u oscuro antes de que se dibuje la página, para que no parpadee.
(() => {
  const sistema = matchMedia('(prefers-color-scheme: dark)');
  const poner = () => {
    const elegido = localStorage.getItem('tema');
    document.documentElement.dataset.tema = elegido === 'claro' || elegido === 'oscuro' ? elegido : sistema.matches ? 'oscuro' : 'claro';
  };
  poner();
  sistema.addEventListener('change', poner);
  addEventListener('storage', poner); // se cambió en otra pestaña
  globalThis.ECW_TEMA = poner;
})();
