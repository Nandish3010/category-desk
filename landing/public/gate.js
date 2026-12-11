/* Runs before first paint: picks the 3D film or the static layout, so CSS and JS never flash the wrong one.
   "Phone" means a touch device with a small screen, not a narrow window: a narrow desktop window still gets the film. */
(function () {
  var d = document.documentElement, c = d.className ? d.className + ' ' : '', film = true, gl = false, force = false;
  try { force = localStorage.getItem('cd-film') === '1'; } catch (e) {}
  try {
    var phone = matchMedia('(pointer: coarse)').matches && Math.min(screen.width, screen.height) < 768;
    var reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
    var save = !!(navigator.connection && navigator.connection.saveData);
    if (reduce || save) c += 'reduce ';
    if (phone) c += 'mobile ';
    if (!force && (reduce || save || phone)) film = false;
    var k = document.createElement('canvas'), x = k.getContext('webgl2') || k.getContext('webgl');
    if (x) { gl = true; var e = x.getExtension('WEBGL_lose_context'); if (e) e.loseContext(); } else film = false;
  } catch (e) { film = false; }
  d.className = c + 'js ' + (film ? 'film-on' : 'nofilm') + (gl ? ' gl-ok' : '');
})();
