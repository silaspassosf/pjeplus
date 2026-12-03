// ==UserScript==
// @name         PJe Probe
// @namespace    pjeplus.probe
// @version      2.3
// @description  Botao PROBE v2.2: grava seletores estaveis, endpoints API completos (fetch/XHR/form-submit, payload + headers sanitizados + shape JSON ou content-type, incluindo iframes same-origin) e hovers maisPJe. Compativel com *.jus.br, cav.receita.fazenda.gov.br e *.acesso.gov.br. Sobrevive a navegacao/origens diferentes via GM_setValue.
// @updateURL    https://raw.githubusercontent.com/silaspassosf/pjeplus/main/tools/pje_probe.user.js
// @downloadURL  https://raw.githubusercontent.com/silaspassosf/pjeplus/main/tools/pje_probe.user.js
// @match        *://*.jus.br/*
// @match        https://cav.receita.fazenda.gov.br/*
// @match        *://*.receita.fazenda.gov.br/*
// @match        *://*.acesso.gov.br/*
// @run-at       document-end
// @noframes
// @grant        GM_setValue
// @grant        GM_getValue
// @grant        GM_deleteValue
// ==/UserScript==
(function pjeProbeBootstrap() {
  'use strict';

  function pjeProbe() {
  'use strict';

  var hostWin = (typeof unsafeWindow !== 'undefined') ? unsafeWindow : window;
  if (hostWin.__pjeProbe) return;

  var STORAGE_KEY = '__pjeProbeState_v2__';
  var SENSIVEIS_RE = /(senha|chave|password|passwd|secret|token|authorization|cookie|otp|totp|pin)/i;
  var DYNAMIC_ID_RE = /^(ng-|mat-|cdk-)|^\d/;
  var DYNAMIC_ARIA_RE = /^(mat-form-field-label|mat-input|mat-select|mat-option|cdk-|ng-)/i;
  var STATIC_EXT_RE = /\.(js|mjs|css|png|jpe?g|gif|svg|ico|woff2?|ttf|eot|map|webp)(\?|$)/i;

  var state = {
    recording: false,
    startTime: 0,
    selectors: [],
    selectorIndex: {},
    endpoints: {},
    hovers: {},
    patchedWindows: [],
    iframeTimer: null,
  };
  hostWin.__pjeProbe = state;

  // ── Persistencia cross-origin (GM_setValue) ───────────────────────────

  function salvarEstado() {
    try {
      GM_setValue(STORAGE_KEY, JSON.stringify({
        recording: state.recording,
        startTime: state.startTime,
        selectors: state.selectors,
        selectorIndex: state.selectorIndex,
        endpoints: state.endpoints,
        hovers: state.hovers,
      }));
    } catch (e) {}
  }

  function carregarEstadoSalvo() {
    try {
      var raw = GM_getValue(STORAGE_KEY, null);
      return raw ? JSON.parse(raw) : null;
    } catch (e) {
      return null;
    }
  }

  function limparEstadoSalvo() {
    try { GM_deleteValue(STORAGE_KEY); } catch (e) {}
  }

  // ── Seletores (otimizado para Angular Material / PJe / SISBAJUD) ──────

  function closestBounded(el, selector, maxLevels) {
    var node = el, level = 0;
    while (node && node.nodeType === 1 && level <= maxLevels) {
      if (node.matches && node.matches(selector)) return node;
      node = node.parentElement;
      level++;
    }
    return null;
  }

  function candidatoTimelinePje(el) {
    var matCheckbox = closestBounded(el, 'mat-checkbox', 4);
    var itemContainer = el.closest('[id^="doc_"], .tl-item-container, .tl-item-desc');
    if (!matCheckbox && !itemContainer) return null;

    var scope = matCheckbox || itemContainer;
    var idEl = closestBounded(scope, '[id^="doc_"]', 12) || itemContainer;
    if (!idEl || !idEl.id) return null;

    var labelEl = idEl.querySelector('mat-label.sr-only, .sr-only');
    var texto = labelEl ? (labelEl.innerText || labelEl.textContent || '') : '';
    if (!texto.trim()) {
      var linkEl = idEl.querySelector('a.tl-documento, .tl-documento');
      if (linkEl) texto = linkEl.innerText || linkEl.textContent || '';
    }
    texto = texto.trim().replace(/\s+/g, ' ').slice(0, 80);

    return {
      selector: '#' + CSS.escape(idEl.id) + (matCheckbox ? ' (mat-checkbox)' : ''),
      stability: 'high', type: 'pje-timeline-doc', text: texto,
    };
  }

  function matFieldLabel(el) {
    var ff = closestBounded(el, 'mat-form-field', 6);
    if (!ff) return '';
    var lbl = ff.querySelector('mat-label, label.mat-form-field-label');
    return lbl ? (lbl.innerText || lbl.textContent || '').trim().replace(/\s+/g, ' ').slice(0, 40) : '';
  }

  function candidatos(el) {
    var tag = el.tagName.toLowerCase();
    var list = [];

    // 1. formcontrolname (ouro no Angular / PJe / SISBAJUD)
    var fcnEl = el.getAttribute('formcontrolname') ? el : closestBounded(el, '[formcontrolname]', 3);
    if (fcnEl) {
      var fcn = fcnEl.getAttribute('formcontrolname');
      if (fcn && fcn.length < 60) {
        list.push({
          selector: fcnEl.tagName.toLowerCase() + '[formcontrolname="' + fcn + '"]',
          stability: 'high', type: 'formcontrolname',
          text: matFieldLabel(fcnEl),
        });
      }
    }

    // 2. id estavel (exclui ng-/mat-/cdk- e numericos)
    if (el.id && !DYNAMIC_ID_RE.test(el.id) && el.id.length < 50) {
      list.push({ selector: '#' + CSS.escape(el.id), stability: 'high', type: 'id' });
    }

    // 3. data-* estavel
    for (var i = 0; i < el.attributes.length; i++) {
      var attr = el.attributes[i];
      if (attr.name.indexOf('data-') === 0 && attr.name !== 'data-pje-probe-ui' && attr.value && attr.value.length < 80) {
        list.push({ selector: '[' + attr.name + '="' + attr.value + '"]', stability: 'high', type: 'data-attr' });
        break;
      }
    }

    // 4. timeline PJe
    var pjeTimeline = candidatoTimelinePje(el);
    if (pjeTimeline) list.push(pjeTimeline);

    // 5. name / ng-reflect-name / routerlink / mattooltip / placeholder
    var nameAttr = el.getAttribute('name') || el.getAttribute('ng-reflect-name');
    if (nameAttr && nameAttr.length < 60) {
      var typeAttr = el.getAttribute('type');
      var base = typeAttr ? tag + '[name="' + nameAttr + '"][type="' + typeAttr + '"]' : tag + '[name="' + nameAttr + '"]';
      list.push({ selector: base, stability: 'high', type: 'name-attr' });
    }

    var tooltip = el.getAttribute('mattooltip') || el.getAttribute('title');
    if (tooltip && tooltip.length >= 2 && tooltip.length < 60) {
      var tAttr = el.getAttribute('mattooltip') ? 'mattooltip' : 'title';
      list.push({ selector: tag + '[' + tAttr + '="' + tooltip + '"]', stability: 'medium', type: tAttr });
    }

    var placeholder = el.getAttribute('placeholder');
    if (placeholder && placeholder.length >= 2 && placeholder.length < 60) {
      list.push({ selector: tag + '[placeholder="' + placeholder + '"]', stability: 'medium', type: 'placeholder' });
    }

    // 6. aria-label (somente se NAO for dinamico tipo mat-form-field-label-5)
    var aria = el.getAttribute('aria-label');
    if (aria && aria.length < 80 && !DYNAMIC_ARIA_RE.test(aria)) {
      list.push({ selector: tag + '[aria-label="' + aria + '"]', stability: 'medium', type: 'aria' });
    }

    // 7. role + mat-class
    var role = el.getAttribute('role');
    var matClasses = Array.prototype.filter.call(el.classList, function (c) {
      return c.indexOf('mat-') === 0 && !/\d{4,}/.test(c);
    });
    if (role && matClasses.length > 0) {
      list.push({ selector: tag + '[role="' + role + '"].' + matClasses[0], stability: 'medium', type: 'role-mat' });
    }

    // 8. classes estaveis
    var stableClasses = Array.prototype.filter.call(el.classList, function (c) {
      return !/^(ng-|_ng|cdk-|mat-ripple|mat-focus|ng-tns|ng-star)/.test(c) && !/\d{5,}/.test(c) && c.length > 2;
    });
    if (stableClasses.length > 0) {
      list.push({ selector: tag + '.' + stableClasses.slice(0, 3).join('.'), stability: 'low', type: 'tag-class' });
    }

    // 9. texto
    var txt = (el.innerText || el.textContent || '').trim().replace(/\s+/g, ' ').slice(0, 40);
    if (txt && txt.length >= 3 && txt.length <= 40 && !/\d{5,}/.test(txt)) {
      list.push({ selector: '//' + tag + '[normalize-space(.)="' + txt + '"]', stability: 'low', type: 'xpath-text' });
    }

    if (!list.length) list.push({ selector: tag, stability: 'low', type: 'tag' });
    return list;
  }

  function labelFor(el) {
    return (
      matFieldLabel(el) ||
      el.getAttribute('mattooltip') ||
      el.getAttribute('title') ||
      el.innerText ||
      el.value ||
      el.getAttribute('aria-label') ||
      el.textContent ||
      ''
    ).trim().replace(/\s+/g, ' ').slice(0, 45);
  }

  function registrarSeletor(el) {
    var best = candidatos(el)[0];
    var key = best.selector;
    if (state.selectorIndex.hasOwnProperty(key)) {
      state.selectors[state.selectorIndex[key]].count++;
    } else {
      state.selectorIndex[key] = state.selectors.length;
      state.selectors.push({
        selector: best.selector, stability: best.stability, type: best.type,
        tag: el.tagName.toLowerCase(), text: best.text || labelFor(el),
        rota: location.pathname, count: 1,
      });
    }
    salvarEstado();
  }

  function onInteraction(ev) {
    try {
      if (ev.target.closest && ev.target.closest('[data-pje-probe-ui]')) return;
      var el = (ev.target.closest && ev.target.closest(
        'button, a, input, select, textarea, mat-select, mat-option, mat-checkbox, [formcontrolname], [role="button"], [tabindex]'
      )) || ev.target;
      if (el && el.nodeType === 1) registrarSeletor(el);
    } catch (e) {}
  }

  // ── Hovers da maisPJe ──────────────────────────────────────────────────

  var MAISPJE_BASE = '#maisPJe_bt_detalhes_base';

  function iconeDoHover(ev) {
    var alvo = ev.target;
    if (!alvo || !alvo.closest) return null;
    return alvo.closest(MAISPJE_BASE + ' button[aria-label], ' + MAISPJE_BASE + ' a[aria-label]');
  }

  function descrever(el) {
    if (!el) return null;
    return {
      tag: el.tagName.toLowerCase(),
      id: el.id || '',
      name: el.getAttribute('name') || '',
      texto: (el.textContent || '').trim().slice(0, 60),
      ariaLabel: el.getAttribute('aria-label') || ''
    };
  }

  function registrarHoverMaisPje(iconeEl) {
    if (!state.recording) return;
    var rotulo = iconeEl.getAttribute('aria-label') || '';
    var chave = iconeEl.id || rotulo;
    var agora = Date.now();
    var h = state.hovers[chave];
    if (!h) {
      h = state.hovers[chave] = { id: iconeEl.id || '', rotulo: rotulo, vezes: 0, cliques: [], em: null };
    }
    h.vezes++;
    h.em = agora;
    state._janelaHover = { chave: chave, em: agora };
    salvarEstado();
  }

  function onHoverMaisPje(ev) {
    try {
      if (!state.recording) return;
      var icone = iconeDoHover(ev);
      if (icone) registrarHoverMaisPje(icone);
    } catch (e) {}
  }

  function onCliqueMaisPje(ev) {
    try {
      if (!state.recording) return;
      var janela = state._janelaHover;
      if (!janela || Date.now() - janela.em > 5000) return;
      if (ev.target.closest && ev.target.closest('[data-pje-probe-ui]')) return;
      var h = state.hovers[janela.chave];
      if (!h || !ev.target.closest) return;
      var botao = ev.target.closest('button, a');
      if (!botao) return;
      var d = descrever(botao);
      var igual = null;
      for (var i = 0; i < h.cliques.length; i++) {
        if (h.cliques[i].id === d.id && h.cliques[i].name === d.name && h.cliques[i].texto === d.texto) {
          igual = h.cliques[i]; break;
        }
      }
      if (igual) igual.vezes++;
      else { d.vezes = 1; h.cliques.push(d); }
      salvarEstado();
    } catch (e) {}
  }

  // ── Endpoints (com payload sanitizado + headers custom + shape JSON) ──

  function classificarServico(url) {
    var low = String(url || '').toLowerCase();
    if (low.indexOf('sisbajud') >= 0) return 'sisbajud';
    if (low.indexOf('/pje-gigs-api/') >= 0) return 'pje-gigs-api';
    if (low.indexOf('/pje-comum-api/') >= 0) return 'pje-comum-api';
    if (low.indexOf('/pje-seguranca/') >= 0) return 'pje-seguranca';
    if (low.indexOf('/pje-consulta-api/') >= 0) return 'pje-consulta-api';
    if (low.indexOf('ecarta') >= 0) return 'ecarta';
    if (low.indexOf('/decjuiz/') >= 0) return 'ecac-decjuiz';
    if (low.indexOf('acesso.gov.br') >= 0) return 'govbr-sso';
    if (low.indexOf('receita.fazenda.gov.br') >= 0 || location.host.toLowerCase().indexOf('receita.fazenda.gov.br') >= 0) return 'ecac';
    if (low.indexOf('sso.cloud') >= 0 || low.indexOf('/realms/') >= 0) return 'sso';
    return location.host || 'web';
  }

  function urlTemplate(url) {
    var clean = String(url).replace(/^https?:\/\/[^/]+/, '');
    var parts = clean.split('?');
    var path = parts[0]
      .replace(/\/\d{20}(?=\/|$)/g, '/{cnj}')
      .replace(/\/\d{5,}(?=\/|$)/g, '/{id}')
      .replace(/\/[0-9a-f]{8}-[0-9a-f-]{27,}(?=\/|$)/gi, '/{uuid}')
      .replace(/\/[0-9a-f]{16,}(?=\/|$)/gi, '/{hash}');
    var q = '';
    if (parts[1]) {
      var keys = parts[1].split('&').map(function (p) { return p.split('=')[0]; }).filter(Boolean);
      if (keys.length) q = '?' + keys.sort().map(function (k) { return k + '=...'; }).join('&');
    }
    return path + q;
  }

  function tryJson(text) {
    if (!text || typeof text !== 'string') return null;
    var s = text.trim();
    if (!s || (s[0] !== '{' && s[0] !== '[')) return null;
    try { return JSON.parse(s); } catch (e) { return null; }
  }

  function sanitizarObj(obj, depth) {
    depth = depth || 0;
    if (obj === null || obj === undefined) return obj;
    if (Array.isArray(obj)) {
      if (!obj.length) return [];
      if (depth >= 4) return '<Array[' + obj.length + ']>';
      var arr = [sanitizarObj(obj[0], depth + 1)];
      if (obj.length > 1) arr.push('...(' + obj.length + ' itens)');
      return arr;
    }
    if (typeof obj === 'object') {
      var keys = Object.keys(obj);
      if (depth >= 4) return '<Obj{' + keys.slice(0, 10).join(',') + (keys.length > 10 ? ',+' + (keys.length - 10) : '') + '}>';
      var out = {};
      var lim = depth === 0 ? 60 : 30;
      for (var i = 0; i < Math.min(keys.length, lim); i++) {
        var k = keys[i];
        out[k] = SENSIVEIS_RE.test(k) ? '<redacted>' : sanitizarObj(obj[k], depth + 1);
      }
      if (keys.length > lim) out['...'] = '+' + (keys.length - lim) + ' chaves';
      return out;
    }
    if (typeof obj === 'string') {
      if (obj.length > 120 && /^[A-Za-z0-9+/=]{100,}$/.test(obj.slice(0, 120))) {
        return '<base64 ' + obj.length + ' chars>';
      }
      if (obj.length > 80) return obj.slice(0, 60) + '...(' + obj.length + ' chars)';
    }
    return obj;
  }

  function sanitizarHeaders(hdrs) {
    if (!hdrs) return null;
    var out = {};
    var count = 0;
    var pairs = [];
    if (typeof Headers !== 'undefined' && hdrs instanceof Headers) {
      hdrs.forEach(function (v, k) { pairs.push([k, v]); });
    } else if (Array.isArray(hdrs)) {
      pairs = hdrs;
    } else if (typeof hdrs === 'object') {
      Object.keys(hdrs).forEach(function (k) { pairs.push([k, hdrs[k]]); });
    }
    pairs.forEach(function (p) {
      var k = String(p[0] || '');
      var kl = k.toLowerCase();
      if (kl === 'accept' || kl === 'user-agent') return;
      if (SENSIVEIS_RE.test(kl)) {
        var v = String(p[1] || '');
        out[k] = (kl === 'authorization' && /^bearer /i.test(v)) ? 'Bearer <redacted>' : '<redacted>';
        count++;
      } else if (kl === 'content-type' || kl === 'cpf' || kl.indexOf('x-') === 0) {
        out[k] = String(p[1] || '').slice(0, 80);
        count++;
      }
    });
    return count ? out : null;
  }

  function resumoResposta(body) {
    if (!body || typeof body !== 'object') return '';
    if (Array.isArray(body)) {
      return 'Array[' + body.length + ']' + (body[0] && typeof body[0] === 'object' ? '{' + Object.keys(body[0]).slice(0, 12).join(', ') + '}' : '');
    }
    var keys = Object.keys(body);
    var parts = keys.slice(0, 12).map(function (k) {
      var v = body[k];
      if (Array.isArray(v)) {
        var sub = (v[0] && typeof v[0] === 'object') ? '{' + Object.keys(v[0]).slice(0, 6).join(', ') + '}' : '';
        return k + ':Array[' + v.length + ']' + sub;
      }
      return k;
    });
    return '{' + parts.join(', ') + (keys.length > 12 ? ', +' + (keys.length - 12) : '') + '}';
  }

  function sanitizarCampoForm(k, v) {
    if (SENSIVEIS_RE.test(k)) return '<redacted>';
    var s = typeof v === 'string' ? v : String(v === null || v === undefined ? '' : v);
    if (/^__(VIEWSTATE|EVENTVALIDATION|PREVIOUSPAGE)/i.test(k) && s.length > 24) {
      return '<' + k + ':' + s.length + ' chars>';
    }
    return s.length > 80 ? s.slice(0, 80) + '...' : s;
  }

  function serializarPayload(rawBody) {
    if (rawBody === null || rawBody === undefined || rawBody === '') return null;
    if (typeof rawBody === 'string') {
      var j = tryJson(rawBody);
      if (j !== null) {
        var serialized = JSON.stringify(sanitizarObj(j, 0));
        if (serialized.length <= 2400) return serialized;
        var topoKeys = (j && typeof j === 'object' && !Array.isArray(j)) ? Object.keys(j) : [];
        return serialized.slice(0, 2200) + '... [chaves:' + topoKeys.join(',') + ']';
      }
      if (rawBody.indexOf('=') > 0 && rawBody.indexOf('<') !== 0) {
        try {
          var usp = new URLSearchParams(rawBody);
          var obj = {};
          var n = 0;
          usp.forEach(function (v, k) {
            if (n < 25) obj[k] = sanitizarCampoForm(k, v);
            n++;
          });
          if (n > 25) obj['...'] = '+' + (n - 25) + ' campos';
          if (n > 0) return 'Form:' + JSON.stringify(obj).slice(0, 480);
        } catch (e) {}
      }
      return rawBody.slice(0, 240);
    }
    if (typeof URLSearchParams !== 'undefined' && rawBody instanceof URLSearchParams) {
      var uo = {};
      var uc = 0;
      rawBody.forEach(function (v, k) {
        if (uc < 25) uo[k] = sanitizarCampoForm(k, v);
        uc++;
      });
      if (uc > 25) uo['...'] = '+' + (uc - 25) + ' campos';
      return 'URLSearchParams:' + JSON.stringify(uo).slice(0, 460);
    }
    if (typeof FormData !== 'undefined' && rawBody instanceof FormData) {
      var fd = {};
      rawBody.forEach(function (v, k) {
        fd[k] = typeof v === 'string' ? sanitizarCampoForm(k, v) : '<File>';
      });
      return 'FormData:' + JSON.stringify(fd).slice(0, 460);
    }
    return null;
  }

  function resumoRespostaRaw(contentType, text) {
    var ct = String(contentType || '').split(';')[0].trim().toLowerCase();
    var len = typeof text === 'string' ? text.length : 0;
    if (!ct && !len) return '';
    return (ct || 'text') + ' (' + len + ' chars)';
  }

  function serializarForm(formEl) {
    if (!formEl) return null;
    try {
      var fd = new FormData(formEl);
      var out = {};
      var n = 0;
      fd.forEach(function (v, k) {
        if (n < 25) out[k] = typeof v === 'string' ? sanitizarCampoForm(k, v) : '<File>';
        n++;
      });
      if (n > 25) out['...'] = '+' + (n - 25) + ' campos';
      return n ? 'FormSubmit:' + JSON.stringify(out).slice(0, 460) : null;
    } catch (e) {
      return null;
    }
  }

  function registrarFormSubmit(formEl) {
    try {
      if (!state.recording || !formEl) return;
      var action = formEl.getAttribute('action') || (formEl.ownerDocument && formEl.ownerDocument.location ? formEl.ownerDocument.location.href : location.href);
      var method = 'FORM-' + String(formEl.getAttribute('method') || 'GET').toUpperCase();
      registrarEndpoint(method, action, 0, null, serializarForm(formEl), null, 'form-submit');
    } catch (e) {}
  }

  function onFormSubmit(ev) {
    registrarFormSubmit(ev && ev.target);
  }

  function registrarEndpoint(method, url, status, resBody, reqBody, reqHeaders, resSummaryFallback) {
    if (!url || STATIC_EXT_RE.test(String(url))) return;
    var m = (method || 'GET').toUpperCase();
    var svc = classificarServico(url);
    var tpl = urlTemplate(url);
    var key = m + ' ' + svc + ' ' + tpl;
    var e = state.endpoints[key];
    if (!e) {
      e = state.endpoints[key] = {
        method: m, servico: svc, urlTemplate: tpl, count: 0, statuses: {},
        exampleUrl: String(url).slice(0, 220),
        reqHeaders: null, reqPayload: null, exampleRes: null,
        rota: location.pathname,
      };
    }
    e.count++;
    if (status !== null && status !== undefined && status > 0) {
      e.statuses[status] = (e.statuses[status] || 0) + 1;
    }
    if (reqHeaders && !e.reqHeaders) e.reqHeaders = reqHeaders;
    if (reqBody && !e.reqPayload) e.reqPayload = reqBody;
    if (resBody && !e.exampleRes) e.exampleRes = resumoResposta(resBody);
    else if (resSummaryFallback && !e.exampleRes) e.exampleRes = resSummaryFallback;
    salvarEstado();
  }

  function patchWindow(win, isTop) {
    if (!win) return;
    for (var i = 0; i < state.patchedWindows.length; i++) {
      if (state.patchedWindows[i].win === win) return;
    }
    try {
      var doc = win.document;
      if (!doc) return;
      var rec = {
        win: win,
        isTop: !!isTop,
        origFetch: win.fetch || null,
        origOpen: win.XMLHttpRequest ? win.XMLHttpRequest.prototype.open : null,
        origSetHeader: win.XMLHttpRequest ? win.XMLHttpRequest.prototype.setRequestHeader : null,
        origSend: win.XMLHttpRequest ? win.XMLHttpRequest.prototype.send : null,
        origFormSubmit: win.HTMLFormElement ? win.HTMLFormElement.prototype.submit : null,
      };

      if (rec.origFetch) {
        win.fetch = function (input, init) {
          var url = typeof input === 'string' ? input : (input && input.url) || String(input);
          var method = (init && init.method) || (input && input.method) || 'GET';
          var reqBody = (init && init.body !== undefined) ? serializarPayload(init.body) : null;
          var reqHeaders = sanitizarHeaders((init && init.headers) || (input && input.headers));
          var promise = rec.origFetch.apply(this, arguments);
          promise.then(function (resp) {
            var st = resp.status;
            var ct = '';
            try { ct = resp.headers ? (resp.headers.get('content-type') || '') : ''; } catch (e) {}
            resp.clone().text().then(function (text) {
              var parsed = tryJson(text);
              registrarEndpoint(method, url, st, parsed, reqBody, reqHeaders, parsed ? null : resumoRespostaRaw(ct, text));
            }).catch(function () {
              registrarEndpoint(method, url, st, null, reqBody, reqHeaders, resumoRespostaRaw(ct, ''));
            });
          }).catch(function () {
            registrarEndpoint(method, url, 0, null, reqBody, reqHeaders, null);
          });
          return promise;
        };
      }

      if (rec.origOpen && rec.origSetHeader && rec.origSend) {
        win.XMLHttpRequest.prototype.open = function (method, url) {
          this.__probe = { method: method, url: url, headers: {} };
          return rec.origOpen.apply(this, arguments);
        };
        win.XMLHttpRequest.prototype.setRequestHeader = function (k, v) {
          if (this.__probe && k) this.__probe.headers[k] = v;
          return rec.origSetHeader.apply(this, arguments);
        };
        win.XMLHttpRequest.prototype.send = function (body) {
          var xhr = this;
          var info = this.__probe;
          if (info) {
            var reqBody = serializarPayload(body);
            var reqHeaders = sanitizarHeaders(info.headers);
            this.addEventListener('loadend', function () {
              var resJson = null;
              var ct = '';
              var rawText = '';
              try { ct = xhr.getResponseHeader('content-type') || ''; } catch (e) {}
              try {
                if (!xhr.responseType || xhr.responseType === 'text') {
                  rawText = xhr.responseText || '';
                  resJson = tryJson(rawText);
                } else if (xhr.responseType === 'json' && xhr.response) {
                  resJson = xhr.response;
                }
              } catch (e) {}
              registrarEndpoint(
                info.method, info.url, xhr.status, resJson, reqBody, reqHeaders,
                resJson ? null : resumoRespostaRaw(ct, rawText)
              );
            });
          }
          return rec.origSend.apply(this, arguments);
        };
      }

      if (rec.origFormSubmit) {
        win.HTMLFormElement.prototype.submit = function () {
          registrarFormSubmit(this);
          return rec.origFormSubmit.apply(this, arguments);
        };
      }

      doc.addEventListener('submit', onFormSubmit, true);
      if (!isTop) {
        doc.addEventListener('click', onInteraction, true);
        doc.addEventListener('focusin', onInteraction, true);
      }
      state.patchedWindows.push(rec);
    } catch (e) {}
  }

  function patchIframesSameOrigin() {
    if (!state.recording) return;
    try {
      var frames = document.querySelectorAll('iframe, frame');
      for (var i = 0; i < frames.length; i++) {
        try {
          if (frames[i].contentWindow && frames[i].contentWindow.document) {
            patchWindow(frames[i].contentWindow, false);
          }
        } catch (e) {}
      }
    } catch (e) {}
  }

  function patchNetwork() {
    patchWindow(unsafeWindow, true);
    patchIframesSameOrigin();
    state.iframeTimer = setInterval(patchIframesSameOrigin, 1200);
  }

  function unpatchNetwork() {
    if (state.iframeTimer) {
      clearInterval(state.iframeTimer);
      state.iframeTimer = null;
    }
    for (var i = 0; i < state.patchedWindows.length; i++) {
      var rec = state.patchedWindows[i];
      try {
        if (rec.origFetch) rec.win.fetch = rec.origFetch;
        if (rec.origOpen) rec.win.XMLHttpRequest.prototype.open = rec.origOpen;
        if (rec.origSetHeader) rec.win.XMLHttpRequest.prototype.setRequestHeader = rec.origSetHeader;
        if (rec.origSend) rec.win.XMLHttpRequest.prototype.send = rec.origSend;
        if (rec.origFormSubmit) rec.win.HTMLFormElement.prototype.submit = rec.origFormSubmit;
        if (rec.win.document) {
          rec.win.document.removeEventListener('submit', onFormSubmit, true);
          if (!rec.isTop) {
            rec.win.document.removeEventListener('click', onInteraction, true);
            rec.win.document.removeEventListener('focusin', onInteraction, true);
          }
        }
      } catch (e) {}
    }
    state.patchedWindows = [];
  }

  // ── Relatorio ────────────────────────────────────────────────────────

  function formatarEndpoint(lines, e) {
    var statusStr = Object.keys(e.statuses).map(function (s) { return s + 'x' + e.statuses[s]; }).join(', ');
    lines.push(e.count + 'x  [' + e.servico + '] ' + e.method + ' ' + e.urlTemplate + (statusStr ? '  [' + statusStr + ']' : ''));
    lines.push('    ex: ' + e.exampleUrl);
    if (e.reqHeaders) lines.push('    hdr: ' + JSON.stringify(e.reqHeaders));
    if (e.reqPayload) lines.push('    req: ' + e.reqPayload);
    if (e.exampleRes) lines.push('    res: ' + e.exampleRes);
  }

  function buildReport() {
    var dur = Math.round((Date.now() - state.startTime) / 1000);
    var eps = [];
    for (var k in state.endpoints) eps.push(state.endpoints[k]);
    var mut = eps.filter(function (e) { return e.method !== 'GET' && e.method !== 'HEAD' && e.method !== 'OPTIONS'; });
    var get = eps.filter(function (e) { return e.method === 'GET'; });
    mut.sort(function (a, b) { return b.count - a.count; });
    get.sort(function (a, b) { return b.count - a.count; });

    var lines = [
      'PJe Probe v2.2 — ' + document.title,
      location.href,
      'gravado: ' + dur + 's | seletores: ' + state.selectors.length +
        ' | endpoints: ' + eps.length + ' (mutacao: ' + mut.length + ', leitura: ' + get.length + ')',
      '',
      '== SELETORES ==',
    ];
    state.selectors.forEach(function (s) {
      lines.push('[' + s.stability + '] ' + s.selector + (s.count > 1 ? '  (' + s.count + 'x)' : '') + (s.text ? '   // ' + s.text : ''));
    });

    lines.push('', '== ENDPOINTS MUTACAO (POST/PUT/PATCH/DELETE) ==');
    if (!mut.length) lines.push('(nenhum)');
    else mut.forEach(function (e) { formatarEndpoint(lines, e); });

    lines.push('', '== ENDPOINTS LEITURA (GET) ==');
    if (!get.length) lines.push('(nenhum)');
    else get.forEach(function (e) { formatarEndpoint(lines, e); });

    lines.push('', '== HOVERS maisPJe ==');
    var hovs = [];
    for (var hk in state.hovers) hovs.push(state.hovers[hk]);
    if (!hovs.length) {
      lines.push('(nenhum hover registrado na barra maisPJe)');
    } else {
      hovs.sort(function (a, b) { return b.vezes - a.vezes; });
      hovs.forEach(function (h) {
        lines.push('');
        lines.push('hover: ' + (h.id ? '#' + h.id : '(sem id)') +
          '   "' + h.rotulo + '"' + (h.vezes > 1 ? '   (' + h.vezes + 'x)' : ''));
        if (!h.cliques.length) {
          lines.push('  clique: (nenhum)');
        } else {
          h.cliques.forEach(function (c) {
            lines.push('  clique: <' + c.tag + '>' +
              (c.id ? ' id=' + c.id : '') +
              (c.name ? ' name="' + c.name + '"' : '') +
              (c.texto ? ' "' + c.texto + '"' : '') +
              (c.vezes > 1 ? '   (' + c.vezes + 'x)' : ''));
          });
        }
      });
    }

    return lines.join('\n');
  }

  function copyText(text) {
    var ta = document.createElement('textarea');
    ta.value = text;
    ta.style.position = 'fixed';
    ta.style.left = '-9999px';
    document.body.appendChild(ta);
    ta.focus();
    ta.select();
    try { document.execCommand('copy'); } catch (e) {}
    document.body.removeChild(ta);
  }

  // ── Botao flutuante ──────────────────────────────────────────────────

  var COLOR_IDLE = '#313244';
  var COLOR_REC = '#f38ba8';
  var COLOR_DONE = '#a6e3a1';
  var COLOR_TEXT = '#cdd6f4';

  var wrap = document.createElement('div');
  wrap.id = 'pje-probe-wrap';
  wrap.setAttribute('data-pje-probe-ui', '1');
  wrap.style.cssText = 'position:fixed;bottom:16px;right:20px;z-index:2147483647;' +
    'display:flex;align-items:center;gap:4px;';

  var btn = document.createElement('button');
  btn.id = 'pje-probe-btn';
  btn.setAttribute('data-pje-probe-ui', '1');
  btn.type = 'button';
  btn.textContent = '● PROBE v2.3';
  btn.style.cssText = 'padding:10px 18px;border:none;border-radius:20px;font:600 13px monospace;' +
    'background:' + COLOR_IDLE + ';color:' + COLOR_TEXT + ';box-shadow:0 4px 16px rgba(0,0,0,.4);cursor:pointer;';

  var btnClose = document.createElement('button');
  btnClose.id = 'pje-probe-close';
  btnClose.setAttribute('data-pje-probe-ui', '1');
  btnClose.type = 'button';
  btnClose.textContent = '✕';
  btnClose.title = 'Fechar PJe Probe (poderá reativar pelo painel PJeActions)';
  btnClose.style.cssText = 'width:26px;height:26px;border:none;border-radius:50%;font:700 12px system-ui;' +
    'background:#45475a;color:#cdd6f4;box-shadow:0 4px 12px rgba(0,0,0,.35);cursor:pointer;' +
    'display:flex;align-items:center;justify-content:center;padding:0;line-height:1;';

  wrap.appendChild(btn);
  wrap.appendChild(btnClose);
  (document.body || document.documentElement).appendChild(wrap);

  var liveTimer = null;

  function desmontarProbe(desativarGlobal) {
    if (state.recording) {
      state.recording = false;
      clearInterval(liveTimer);
      document.removeEventListener('click', onInteraction, true);
      document.removeEventListener('focusin', onInteraction, true);
      document.removeEventListener('mouseover', onHoverMaisPje, true);
      document.removeEventListener('click', onCliqueMaisPje, true);
      unpatchNetwork();
      if (desativarGlobal) limparEstadoSalvo();
    }
    if (desativarGlobal) {
      try {
        if (typeof GM_setValue === 'function') GM_setValue('__pjeProbeEnabled_v2__', false);
      } catch (e) {}
    }
    if (wrap && wrap.parentNode) wrap.parentNode.removeChild(wrap);
    try { delete hostWin.__pjeProbe; } catch (e) { hostWin.__pjeProbe = null; }
    try {
      window.dispatchEvent(new CustomEvent('pje-probe-state-change', { detail: { disponivel: false } }));
    } catch (e) {}
  }

  btnClose.addEventListener('click', function (ev) {
    ev.stopPropagation();
    desmontarProbe(true);
  });

  window.PjeProbeClose = function (desativarGlobal) {
    desmontarProbe(desativarGlobal !== false);
  };

  function iniciarGravacao(retomarDe) {
    state.recording = true;
    state.startTime = retomarDe ? retomarDe.startTime : Date.now();
    state.selectors = retomarDe ? retomarDe.selectors : [];
    state.selectorIndex = retomarDe ? retomarDe.selectorIndex : {};
    state.endpoints = retomarDe ? retomarDe.endpoints : {};
    state.hovers = (retomarDe && retomarDe.hovers) ? retomarDe.hovers : {};
    document.addEventListener('click', onInteraction, true);
    document.addEventListener('focusin', onInteraction, true);
    document.addEventListener('mouseover', onHoverMaisPje, true);
    document.addEventListener('click', onCliqueMaisPje, true);
    patchNetwork();
    btn.style.background = COLOR_REC;
    salvarEstado();
    liveTimer = setInterval(function () {
      btn.textContent = '● GRAVANDO ' + state.selectors.length + ' sel/' +
        Object.keys(state.endpoints).length + ' ep/' +
        Object.keys(state.hovers).length + ' hov (parar)';
    }, 500);
  }

  function pararGravacao() {
    state.recording = false;
    clearInterval(liveTimer);
    document.removeEventListener('click', onInteraction, true);
    document.removeEventListener('focusin', onInteraction, true);
    document.removeEventListener('mouseover', onHoverMaisPje, true);
    document.removeEventListener('click', onCliqueMaisPje, true);
    unpatchNetwork();
    var report = buildReport();
    copyText(report);
    limparEstadoSalvo();
    console.log('[PJE_PROBE] relatorio copiado:\n' + report);
    btn.textContent = '✓ copiado (' + state.selectors.length + ' sel / ' +
      Object.keys(state.endpoints).length + ' ep / ' +
      Object.keys(state.hovers).length + ' hov)';
    btn.style.background = COLOR_DONE;
    setTimeout(function () {
      btn.textContent = '● PROBE v2.3';
      btn.style.background = COLOR_IDLE;
    }, 2500);
  }

  btn.addEventListener('click', function () {
    if (!state.recording) iniciarGravacao(null);
    else pararGravacao();
  });

  window.PjeProbeToggle = function () {
    if (!state.recording) iniciarGravacao(null);
    else pararGravacao();
    return state.recording;
  };
  window.PjeProbeStatus = function () {
    return {
      recording: !!state.recording,
      sel: state.selectors.length,
      ep: Object.keys(state.endpoints).length,
      hov: Object.keys(state.hovers).length,
    };
  };

  var salvo = carregarEstadoSalvo();
  if (salvo && salvo.recording) {
    iniciarGravacao(salvo);
    console.log('[PJE_PROBE] gravacao retomada (' + salvo.selectors.length + ' sel / ' + Object.keys(salvo.endpoints).length + ' ep).');
  }
  }

  var ENABLED_KEY = '__pjeProbeEnabled_v2__';

  function _montarQuandoPronto() {
    if (window.self !== window.top) return;
    if (document.getElementById('pje-probe-wrap') || document.getElementById('pje-probe-btn')) return;
    if (!document.body) {
      document.addEventListener('DOMContentLoaded', function onReady() {
        document.removeEventListener('DOMContentLoaded', onReady);
        if (!document.getElementById('pje-probe-wrap') && !document.getElementById('pje-probe-btn')) {
          pjeProbe();
          try { window.dispatchEvent(new CustomEvent('pje-probe-state-change', { detail: { disponivel: true } })); } catch (e) {}
        }
      });
      return;
    }
    pjeProbe();
    try { window.dispatchEvent(new CustomEvent('pje-probe-state-change', { detail: { disponivel: true } })); } catch (e) {}
  }

  window.PjeProbeInit = function () {
    try {
      if (typeof GM_setValue === 'function') GM_setValue(ENABLED_KEY, true);
    } catch (e) {}
    if (document.getElementById('pje-probe-wrap') || document.getElementById('pje-probe-btn')) {
      return;
    }
    _montarQuandoPronto();
  };

  // Sincroniza abertura/fechamento do botão flutuante entre todas as abas abertas
  try {
    if (typeof GM_addValueChangeListener === 'function') {
      GM_addValueChangeListener(ENABLED_KEY, function (_name, _oldVal, newVal) {
        if (newVal) {
          _montarQuandoPronto();
        } else if (typeof window.PjeProbeClose === 'function') {
          window.PjeProbeClose(false);
        }
      });
    }
  } catch (e) {}

  var hostedInActions = false;
  try {
    hostedInActions = !!(
      window.__pjeActionsHost ||
      (typeof GM_info !== 'undefined' && GM_info.script && /PJe Actions/i.test(GM_info.script.name || ''))
    );
  } catch (e) {}

  var hasActiveRecording = false;
  var probeEnabled = false;
  try {
    if (typeof GM_getValue === 'function') {
      var raw = GM_getValue('__pjeProbeState_v2__', null);
      hasActiveRecording = !!(raw && JSON.parse(raw).recording);
      probeEnabled = !!GM_getValue(ENABLED_KEY, false);
    }
  } catch (e) {}

  if (!hostedInActions || hasActiveRecording || probeEnabled) {
    _montarQuandoPronto();
  }
})();
