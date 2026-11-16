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
})();
