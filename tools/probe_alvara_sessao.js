/**
 * probe_alvara_sessao.js
 *
 * Probe específico para capturar tokens, storage e headers da sessão ativa em
 * https://alvaraeletronico.trt2.jus.br para reutilização no driver Playwright (pw.py).
 *
 * Uso:
 *   1. Abra a aba já autenticada em https://alvaraeletronico.trt2.jus.br
 *   2. Cole este script no DevTools Console (F12 -> Console) ou rode como bookmarklet
 *   3. Clique em qualquer ação/lista na tela (o hook de fetch/XHR captura Authorization/XSRF)
 *   4. Clique em "Copiar JSON" ou "Baixar JSON" e passe para:
 *        py tools/probe_alvara_sessao.py --clipboard
 *      (ou --storage-json <caminho_baixado>)
 *      O script Python mescla isso com os cookies HttpOnly do perfil Firefox.
 */
(function probeAlvaraSessao() {
  'use strict';

  if (window.__alvaraSessaoProbe) {
    window.__alvaraSessaoProbe.toggle();
    return;
  }

  var BG = '#181825', SURFACE = '#11111b', TEXT = '#cdd6f4', BORDER = '#313244';
  var ACCENT = '#89b4fa', OK = '#a6e3a1', WARN = '#f9e2af', ERR = '#f38ba8', MUTED = '#6c7086';

  var capturedHeaders = {};
  var capturedRequests = [];
  var MAX_REQS = 40;

  var HEADER_INTERESSE = /^(authorization|x-xsrf-token|x-csrf-token|x-auth-token|x-access-token|x-jwt|jwt|token|x-requested-with|x-session|cookie)$/i;

  function lerStorage(st) {
    var out = {};
    try {
      for (var i = 0; i < st.length; i++) {
        var k = st.key(i);
        out[k] = st.getItem(k);
      }
    } catch (e) {
      out.__erro = String(e);
    }
    return out;
  }

  function pareceJwt(v) {
    return typeof v === 'string' && /^[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}$/.test(v.replace(/^Bearer\s+/i, '').trim());
  }

  function decodificarJwtPayload(token) {
    try {
      var raw = String(token).replace(/^Bearer\s+/i, '').trim();
      var parts = raw.split('.');
      if (parts.length !== 3) return null;
      var b64 = parts[1].replace(/-/g, '+').replace(/_/g, '/');
      while (b64.length % 4) b64 += '=';
      return JSON.parse(atob(b64));
    } catch (e) {
      return null;
    }
  }

  function detectarTokens(ls, ss) {
    var achados = [];
    function scan(origem, obj) {
      Object.keys(obj).forEach(function (k) {
        var v = obj[k];
        if (typeof v !== 'string') return;
        var chaveInteresse = /token|jwt|auth|bearer|sess|csrf|xsrf|keycloak|oidc|user|perfil/i.test(k);
        if (chaveInteresse || pareceJwt(v)) {
          var item = { origem: origem, chave: k, tamanho: v.length, jwt: pareceJwt(v) };
          if (item.jwt) {
            var p = decodificarJwtPayload(v);
            if (p && p.exp) item.exp_iso = new Date(p.exp * 1000).toISOString();
          }
          achados.push(item);
        }
      });
    }
    scan('localStorage', ls);
    scan('sessionStorage', ss);
    return achados;
  }

  function registrarHeader(nome, valor, url, metodo) {
    if (!nome || valor == null) return;
    var k = String(nome).trim();
    var v = String(valor).trim();
    if (!HEADER_INTERESSE.test(k)) return;
    capturedHeaders[k] = v;
    capturedRequests.unshift({
      ts: new Date().toISOString(),
      metodo: metodo || 'GET',
      url: String(url || ''),
      header: k,
      preview: v.length > 48 ? v.slice(0, 32) + '...' + v.slice(-10) : v
    });
    if (capturedRequests.length > MAX_REQS) capturedRequests.length = MAX_REQS;
    atualizarUI();
  }

  // Hook fetch
  var origFetch = window.fetch;
  if (typeof origFetch === 'function' && !origFetch.__alvaraHooked) {
    window.fetch = function (input, init) {
      try {
        var url = typeof input === 'string' ? input : (input && input.url) || '';
        var metodo = (init && init.method) || (input && input.method) || 'GET';
        var hdrs = (init && init.headers) || (input && input.headers);
        if (hdrs) {
          if (typeof hdrs.forEach === 'function') {
            hdrs.forEach(function (val, key) { registrarHeader(key, val, url, metodo); });
          } else if (Array.isArray(hdrs)) {
            hdrs.forEach(function (par) { registrarHeader(par[0], par[1], url, metodo); });
          } else if (typeof hdrs === 'object') {
            Object.keys(hdrs).forEach(function (key) { registrarHeader(key, hdrs[key], url, metodo); });
          }
        }
      } catch (e) {}
      return origFetch.apply(this, arguments);
    };
    window.fetch.__alvaraHooked = true;
  }

  // Hook XMLHttpRequest
  var origOpen = XMLHttpRequest.prototype.open;
  var origSetHeader = XMLHttpRequest.prototype.setRequestHeader;
  if (!origSetHeader.__alvaraHooked) {
    XMLHttpRequest.prototype.open = function (metodo, url) {
      this.__alvaraMetodo = metodo;
      this.__alvaraUrl = url;
      return origOpen.apply(this, arguments);
    };
    XMLHttpRequest.prototype.setRequestHeader = function (nome, valor) {
      try {
        registrarHeader(nome, valor, this.__alvaraUrl, this.__alvaraMetodo);
      } catch (e) {}
      return origSetHeader.apply(this, arguments);
    };
    XMLHttpRequest.prototype.setRequestHeader.__alvaraHooked = true;
  }

  function montarSnapshot() {
    var ls = lerStorage(window.localStorage);
    var ss = lerStorage(window.sessionStorage);
    var cookiesJs = [];
    if (document.cookie) {
      document.cookie.split(';').forEach(function (par) {
        var idx = par.indexOf('=');
        if (idx > 0) {
          cookiesJs.push({
            name: par.slice(0, idx).trim(),
            value: par.slice(idx + 1).trim(),
            domain: location.hostname,
            path: '/'
          });
        }
      });
    }
    return {
      captured_at: new Date().toISOString(),
      url: location.href,
      origin: location.origin,
      hostname: location.hostname,
      user_agent: navigator.userAgent,
      cookies_js: cookiesJs,
      localStorage: ls,
      sessionStorage: ss,
      headers: Object.assign({}, capturedHeaders),
      tokens_detectados: detectarTokens(ls, ss),
      requests_com_auth: capturedRequests.slice(0, 15)
    };
  }

  function copiarTexto(texto) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      return navigator.clipboard.writeText(texto).catch(function () { fallbackCopy(texto); });
    }
    fallbackCopy(texto);
    return Promise.resolve();
  }

  function fallbackCopy(texto) {
    var ta = document.createElement('textarea');
    ta.value = texto;
    ta.style.cssText = 'position:fixed;left:-9999px;top:0;';
    document.body.appendChild(ta);
    ta.focus();
    ta.select();
    try { document.execCommand('copy'); } catch (e) {}
    document.body.removeChild(ta);
  }

  var panel = document.createElement('div');
  panel.setAttribute('data-alvara-probe', '1');
  panel.style.cssText =
    'position:fixed;top:16px;right:16px;z-index:2147483647;width:440px;max-height:84vh;' +
    'background:' + BG + ';color:' + TEXT + ';border:1px solid ' + BORDER + ';border-radius:10px;' +
    'padding:14px;font:12px ui-monospace,Consolas,monospace;box-shadow:0 8px 30px rgba(0,0,0,.55);' +
    'display:flex;flex-direction:column;gap:8px;overflow:hidden;';

  panel.innerHTML =
    '<div style="display:flex;justify-content:space-between;align-items:center;">' +
      '<b style="color:' + ACCENT + ';">Alvará Eletrônico — Probe de Sessão</b>' +
      '<button id="__alvClose" style="background:' + ERR + ';color:' + SURFACE + ';border:none;border-radius:4px;padding:2px 8px;cursor:pointer;font-weight:700;">✕</button>' +
    '</div>' +
    '<div style="color:' + MUTED + ';font-size:11px;">Hooks ativos em fetch() e XHR. Navegue/clique em algo na tela para capturar Authorization/XSRF.</div>' +
    '<div id="__alvResumo" style="background:' + SURFACE + ';border:1px solid ' + BORDER + ';border-radius:6px;padding:8px;font-size:11px;line-height:1.5;"></div>' +
    '<div style="display:flex;gap:6px;">' +
      '<button id="__alvRefresh" style="flex:1;padding:6px;background:' + BORDER + ';color:' + TEXT + ';border:none;border-radius:4px;cursor:pointer;">Atualizar</button>' +
      '<button id="__alvCopy" style="flex:1;padding:6px;background:' + ACCENT + ';color:' + SURFACE + ';border:none;border-radius:4px;font-weight:700;cursor:pointer;">Copiar JSON</button>' +
      '<button id="__alvDownload" style="flex:1;padding:6px;background:' + OK + ';color:' + SURFACE + ';border:none;border-radius:4px;font-weight:700;cursor:pointer;">Baixar JSON</button>' +
    '</div>' +
    '<div id="__alvStatus" style="color:' + WARN + ';font-size:11px;"></div>' +
    '<pre id="__alvPre" style="margin:0;background:' + SURFACE + ';border:1px solid ' + BORDER + ';border-radius:6px;padding:8px;overflow:auto;max-height:42vh;white-space:pre-wrap;word-break:break-all;font-size:11px;"></pre>';

  document.body.appendChild(panel);

  var elResumo = panel.querySelector('#__alvResumo');
  var elStatus = panel.querySelector('#__alvStatus');
  var elPre = panel.querySelector('#__alvPre');

  function atualizarUI() {
    var snap = montarSnapshot();
    var nLs = Object.keys(snap.localStorage).length;
    var nSs = Object.keys(snap.sessionStorage).length;
    var nCk = snap.cookies_js.length;
    var hdrKeys = Object.keys(snap.headers);
    elResumo.innerHTML =
      '<div><b>Origin:</b> ' + snap.origin + '</div>' +
      '<div><b>Cookies (JS):</b> ' + nCk + ' <span style="color:' + MUTED + ';">(HttpOnly vem via probe_alvara_sessao.py)</span></div>' +
      '<div><b>localStorage:</b> ' + nLs + ' chaves | <b>sessionStorage:</b> ' + nSs + ' chaves</div>' +
      '<div><b>Headers capturados:</b> ' + (hdrKeys.length ? '<span style="color:' + OK + ';">' + hdrKeys.join(', ') + '</span>' : '<span style="color:' + WARN + ';">nenhum ainda (interaja na tela)</span>') + '</div>' +
      '<div><b>Tokens detectados:</b> ' + snap.tokens_detectados.length + '</div>';

    var preview = {
      origin: snap.origin,
      cookies_js_nomes: snap.cookies_js.map(function (c) { return c.name; }),
      headers: Object.keys(snap.headers).reduce(function (acc, k) {
        var v = snap.headers[k];
        acc[k] = v.length > 48 ? v.slice(0, 32) + '...' + v.slice(-10) : v;
        return acc;
      }, {}),
      tokens_detectados: snap.tokens_detectados,
      localStorage_chaves: Object.keys(snap.localStorage),
      sessionStorage_chaves: Object.keys(snap.sessionStorage)
    };
    elPre.textContent = JSON.stringify(preview, null, 2);
  }

  panel.querySelector('#__alvClose').onclick = function () {
    panel.style.display = 'none';
  };
  panel.querySelector('#__alvRefresh').onclick = function () {
    atualizarUI();
    elStatus.textContent = 'Snapshot atualizado.';
  };
  panel.querySelector('#__alvCopy').onclick = function () {
    var json = JSON.stringify(montarSnapshot(), null, 2);
    copiarTexto(json).then(function () {
      elStatus.style.color = OK;
      elStatus.textContent = 'JSON completo copiado! Rode: py tools/probe_alvara_sessao.py --clipboard';
    });
  };
  panel.querySelector('#__alvDownload').onclick = function () {
    var json = JSON.stringify(montarSnapshot(), null, 2);
    var blob = new Blob([json], { type: 'application/json' });
    var a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = 'alvara_browser_snapshot.json';
    a.click();
    setTimeout(function () { URL.revokeObjectURL(a.href); }, 2000);
    elStatus.style.color = OK;
    elStatus.textContent = 'Baixado alvara_browser_snapshot.json! Passe via --storage-json.';
  };

  window.__alvaraSessaoProbe = {
    snapshot: montarSnapshot,
    toggle: function () {
      panel.style.display = panel.style.display === 'none' ? 'flex' : 'none';
      if (panel.style.display !== 'none') atualizarUI();
    }
  };

  atualizarUI();
})();
