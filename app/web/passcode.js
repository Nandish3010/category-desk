'use strict';
/* Public dashboard: the saved demo passcode (set once in the Start here bar, kept in localStorage) is sent on every read of /api/*
   and on the /ws/events stream, so the server can show the playbook limits to someone who has it and "within / outside policy"
   to everyone else. Loaded before the other scripts; it only wraps fetch and WebSocket. */
(function () {
  const KEY = 'cd_passcode';
  const saved = () => { try { return localStorage.getItem(KEY) || ''; } catch (_) { return ''; } };
  const origFetch = window.fetch.bind(window);
  window.fetch = function (input, init) {
    let apiRead = false;
    try {
      const u = new URL(typeof input === 'string' ? input : input.url, location.href);
      apiRead = u.origin === location.origin && u.pathname.startsWith('/api/') && u.pathname !== '/api/auth';
    } catch (_) { /* leave the request alone */ }
    const p = apiRead ? saved() : '';
    if (p) {
      const headers = new Headers((init && init.headers) || (typeof input !== 'string' && input.headers) || undefined);
      if (!headers.has('X-Demo-Passcode')) headers.set('X-Demo-Passcode', p);
      init = { ...(init || {}), headers };
    }
    return origFetch(input, init).then((res) => {
      if (p && res.headers.get('X-Passcode-Invalid')) { try { localStorage.removeItem(KEY); } catch (_) { /* ignore */ } }  // a stale passcode: forget it
      return res;
    });
  };
  const OrigWS = window.WebSocket;
  function CdWebSocket(url, protocols) {
    const ws = protocols === undefined ? new OrigWS(url) : new OrigWS(url, protocols);
    if (/\/ws\/events(\?|$)/.test(String(url))) {
      ws.addEventListener('open', () => { const p = saved(); if (p) { try { ws.send(JSON.stringify({ type: 'auth', passcode: p })); } catch (_) { /* closed */ } } });
    }
    return ws;
  }
  CdWebSocket.prototype = OrigWS.prototype;
  for (const k of ['CONNECTING', 'OPEN', 'CLOSING', 'CLOSED']) CdWebSocket[k] = OrigWS[k];
  window.WebSocket = CdWebSocket;
})();
