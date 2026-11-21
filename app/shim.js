// ytv shim: reroute googlevideo media requests through the proxy relay.
// Injected at <head>, so it runs before any app code. Covers fetch() and
// XHR; SABR/UMP streaming goes over both. Same-origin /gv/ requests also
// dodge cross-origin restrictions the direct googlevideo fetch would hit.
(function () {
  var GV = /(?:^|\.)googlevideo\.com$/i;

  function toRelay(url) {
    try {
      var u = new URL(url, location.origin);
      if (GV.test(u.hostname)) {
        return location.origin + "/gv/" + u.hostname + u.pathname + u.search;
      }
    } catch (e) {}
    return null;
  }

  // fetch()
  var of = window.fetch;
  if (of) {
    window.fetch = function (input, init) {
      try {
        var raw = typeof input === "string" ? input : (input && input.url);
        var rel = raw && toRelay(raw);
        if (rel) {
          if (typeof input === "string") {
            return of.call(this, rel, init);
          }
          input = new Request(rel, input);
          return of.call(this, input, init);
        }
      } catch (e) {}
      return of.apply(this, arguments);
    };
  }

  // XMLHttpRequest
  var ox = XMLHttpRequest.prototype.open;
  if (ox) {
    XMLHttpRequest.prototype.open = function (method, url) {
      var rel = url && toRelay(String(url));
      var args = Array.prototype.slice.call(arguments);
      if (rel) { args[1] = rel; }
      return ox.apply(this, args);
    };
  }

  // WebSocket: YouTube Lounge/WebSocket endpoints (wss://*.youtube.com)
  // reject non-youtube Origins outright, which froze the phone-remote
  // pairing at Loading. Reroute them to our origin; the proxy tunnels
  // /ws/<host>/<path> upstream with a youtube Origin.
  var OW = window.WebSocket;
  if (OW) {
    // Lounge live-channel runs on web-channel-*.googlevideo.com as well as
    // *.youtube.com — both reject non-youtube Origins at the handshake.
    var YT_WS = /(?:^|\.)(?:youtube\.com|googlevideo\.com)$/i;
    window.WebSocket = function (url, protos) {
      try {
        var u = new URL(url, location.origin);
        if (YT_WS.test(u.hostname)) {
          var nu = location.origin + "/ws/" + u.hostname + u.pathname + u.search;
          return protos === undefined ? new OW(nu) : new OW(nu, protos);
        }
      } catch (e) {}
      return protos === undefined ? new OW(url) : new OW(url, protos);
    };
    window.WebSocket.prototype = OW.prototype;
    window.WebSocket.CONNECTING = 0;
    window.WebSocket.OPEN = 1;
    window.WebSocket.CLOSING = 2;
    window.WebSocket.CLOSED = 3;
  }

  // ---- debug beacon: report page errors/capabilities to /__dbg (logged) ----
  var _send = (function () {
    var n = 0, XO = XMLHttpRequest.prototype.open, XS = XMLHttpRequest.prototype.send;
    return function (tag, data) {
      try {
        if (++n > 250) return;
        var s = tag + " " + (typeof data === "string" ? data : JSON.stringify(data));
        var x = new XMLHttpRequest();
        XO.call(x, "POST", "/__dbg");
        XS.call(x, s.slice(0, 1500));
      } catch (e) {}
    };
  })();
  window.addEventListener("error", function (e) {
    var t = e.target;
    if (t && t !== window && t.tagName) {
      var er = t.error;
      _send("ELEM-ERR", { tag: t.tagName, src: String(t.currentSrc || t.src || "").slice(0, 120),
        code: er && er.code, msg: er && er.message });
    } else {
      _send("JS-ERR", { m: e.message, f: String(e.filename || "").slice(-60), l: e.lineno, c: e.colno,
        st: e.error && String(e.error.stack || "").slice(0, 400) });
    }
  }, true);
  window.addEventListener("unhandledrejection", function (e) {
    var r = e.reason;
    _send("REJECT", String(r && (r.stack || r.message) || r).slice(0, 500));
  });
  ["error", "warn"].forEach(function (k) {
    var oc = console[k];
    if (!oc) return;
    console[k] = function () {
      try { _send("CONSOLE-" + k, Array.prototype.slice.call(arguments).map(function (a) {
        try { return typeof a === "string" ? a : (a && a.message) || JSON.stringify(a); } catch (e) { return String(a); }
      }).join(" ").slice(0, 400)); } catch (e) {}
      return oc.apply(console, arguments);
    };
  });
  // fetch to /gv/ : report failures
  var _f2 = window.fetch;
  if (_f2) {
    window.fetch = function (input) {
      var raw = typeof input === "string" ? input : (input && input.url) || "";
      var isGv = /\/gv\//.test(raw) || /googlevideo/.test(raw);
      var p = _f2.apply(this, arguments);
      if (isGv) {
        _send("GV-FETCH", String(raw).slice(0, 140));
        p.then(function (r) { _send("GV-RESP", r.status + " " + String(raw).slice(0, 100)); },
               function (er) { _send("GV-FAIL", String(er) + " " + String(raw).slice(0, 100)); });
      }
      return p;
    };
  }
  // environment / capability snapshot
  setTimeout(function () {
    var ms = window.MediaSource, caps = {};
    ["video/mp4; codecs=\"avc1.4d401f\"", "video/webm; codecs=\"vp9\"", "video/webm; codecs=\"vp8\"",
     "video/mp4; codecs=\"av01.0.05M.08\"", "audio/mp4; codecs=\"mp4a.40.2\"",
     "audio/webm; codecs=\"opus\"", "video/mp4; codecs=\"hev1.1.6.L93.B0\""].forEach(function (t) {
      try { caps[t] = ms ? ms.isTypeSupported(t) : "noMS"; } catch (e) { caps[t] = "err"; }
    });
    var stream = "?";
    try { stream = typeof ReadableStream + "/" + typeof TransformStream; } catch (e) {}
    _send("ENV", { ua: navigator.userAgent, ms: !!ms, mms: !!window.ManagedMediaSource, caps: caps,
      streams: stream, sw: !!navigator.serviceWorker, wasm: typeof WebAssembly,
      eme: !!navigator.requestMediaKeySystemAccess, tv: location.pathname });
  }, 1500);

  // ---- media/network tracing (diagnostics for "player never fetches") ----
  ["loadstart","loadedmetadata","waiting","stalled","suspend","emptied","abort","canplay","playing","pause","error"].forEach(function (ev) {
    window.addEventListener(ev, function (e) {
      var v = e.target;
      if (!v || !v.tagName || (v.tagName !== "VIDEO" && v.tagName !== "AUDIO")) return;
      _send("MEDIA", { ev: ev, rs: v.readyState, ns: v.networkState, t: Math.round(v.currentTime * 10) / 10,
        src: String(v.currentSrc || v.src || "").slice(0, 30), err: v.error && (v.error.code + ":" + v.error.message) });
    }, true);
  });
  try {
    var MS = window.MediaSource;
    if (MS && MS.prototype) {
      var oas = MS.prototype.addSourceBuffer;
      MS.prototype.addSourceBuffer = function (t) { _send("MSE-ADD", String(t)); return oas.apply(this, arguments); };
      var oee = MS.prototype.endOfStream;
      MS.prototype.endOfStream = function (r) { _send("MSE-END", String(r)); return oee.apply(this, arguments); };
    }
    var oco = URL.createObjectURL;
    URL.createObjectURL = function (o) { _send("OBJURL", o && o.constructor && o.constructor.name); return oco.apply(this, arguments); };
  } catch (e) {}
  ["Worker", "SharedWorker"].forEach(function (k) {
    var OW2 = window[k];
    if (!OW2) return;
    window[k] = function (u) { _send("WORKER", k + " " + String(u).slice(0, 100)); return new (Function.prototype.bind.apply(OW2, [null].concat(Array.prototype.slice.call(arguments))))(); };
    window[k].prototype = OW2.prototype;
  });
  try {
    new PerformanceObserver(function (list) {
      list.getEntries().forEach(function (en) {
        var n = en.name || "";
        var u = new URL(n, location.origin);
        if (u.origin === location.origin && n.indexOf("/gv/") < 0) return;
        _send("RES", { h: u.hostname.slice(0, 40), p: u.pathname.slice(0, 40), it: en.initiatorType,
          st: en.responseStatus, d: Math.round(en.duration), sz: en.transferSize });
      });
    }).observe({ type: "resource", buffered: true });
  } catch (e) {}
})();
