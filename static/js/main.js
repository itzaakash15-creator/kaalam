'use strict';
/* Start-up: wire events and route. */
(() => {
  document.addEventListener('click', K.onClick);
  document.addEventListener('submit', K.onSubmit);
  document.addEventListener('change', K.onChange);
  document.addEventListener('input', K.onInput);
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') { const pop = document.getElementById('pop'); if (pop && pop.innerHTML) pop.innerHTML = ''; }
  });
  document.getElementById('dlg').addEventListener('click', (e) => { if (e.target.id === 'dlg') K.closeModal(); });
  window.addEventListener('hashchange', () => K.route());
  window.addEventListener('online', () => { K.state.conn = 'reconnecting'; K.paintConn(); if (K.state.token) { K.connect(); K.refresh(); } });
  window.addEventListener('offline', () => { K.state.conn = 'offline'; K.paintConn(); });
  K.route();
})();
