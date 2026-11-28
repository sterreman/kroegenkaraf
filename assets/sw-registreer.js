/* Registreert de service worker (sw.js), zodat Kroeg & Karaf als app op het
   startscherm kan en eerder bekeken pagina's ook zonder verbinding openen. */
if ('serviceWorker' in navigator) {
  window.addEventListener('load', function () {
    navigator.serviceWorker.register('/sw.js').catch(function () {});
  });
}
