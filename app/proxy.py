#!/usr/bin/env python3
"""ytv front proxy (replaces the nginx config pile).

One process, stdlib only. Serves https://ytv.sipb.cloud:33733 (http when TLS=0):

  - cookie gate (basic auth at /gate once, year-long cookie)
  - youtube.com reverse proxy with TV UA + host rewrites in bodies
  - Set-Cookie re-flagging (nosecure, samesite=lax) for the http origin
  - OAuth device-flow: mask upstream 400s as authorization_pending, and
    serve planted token JSON from /srv/tvtokens/response.json if present
  - googlevideo/SABR relay: bodies get
      https://<host>.googlevideo.com/...  ->  <PUB>/gv/<host>/...
    and /gv/<host>/... is relayed from THIS egress IP (the same IP that
    minted the signed URLs — that invariant is why media must flow here).
"""

import hashlib
import http.client
import os
import re
import ssl
import sys
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# The public origin must match what the listener really speaks: rewritten
# googlevideo/youtube URLs on an https page may not point at http:// (blocked
# as mixed content, and the TLS port does not answer plain HTTP anyway).
TLS_ON = os.environ.get("TLS", "1") == "1"
PUB = ("https" if TLS_ON else "http") + "://ytv.sipb.cloud:33733"
PUB_B = PUB.encode()
PUB_HOSTONLY = b"ytv.sipb.cloud:33733"

TV_UA = ("Mozilla/5.0 (SMART-TV; LINUX; Tizen 6.5) AppleWebKit/537.36 "
         "(KHTML, like Gecko) 85.0.4183.93/6.5 TV Safari/537.36")

GATE_COOKIE_NAME = "ytvgate"
GATE_COOKIE_VALUE = "kafkakafka110"
GATE_USER = "ytv"
GATE_HASH_FILE = os.environ.get("GATE_HASH", "/app/gate_hash.txt")
GATE_HTML = os.environ.get("GATE_HTML", "/app/gate.html")
SHIM_PATH = os.environ.get("SHIM_PATH", "/app/shim.js")

TOKEN_FILE = "/srv/tvtokens/response.json"     # one-shot delivery hatch
LOG_PATH = "/var/log/nginx/req.log"            # ytv_logs volume

UPSTREAM = "www.youtube.com"
GV_RE = re.compile(rb'https?://([A-Za-z0-9.\-]+\.googlevideo\.com)')
GV_RE_PROTOREL = re.compile(rb'//([A-Za-z0-9.\-]+\.googlevideo\.com)')

REWRITE_TYPES = ("text/html", "text/css", "text/javascript",
                 "application/javascript", "application/json",
                 "application/xml", "application/x-javascript")
STRIP_RES_HEADERS = ("content-security-policy",
                     "content-security-policy-report-only",
                     "x-frame-options", "strict-transport-security",
                     "alt-svc", "content-encoding", "content-length",
                     "transfer-encoding",
                     # hop-by-hop: forwarding upstream's Connection: close
                     # made the browser churn TCP connections per request,
                     # and most reconnected requests died (XHR status 0)
                     "connection", "keep-alive", "upgrade",
                     "proxy-connection", "te", "trailer")

SSL_CTX = ssl.create_default_context()

# Hosts the relay endpoints may reach. /gv/ and /ws/ take the host from the
# URL path, so without a suffix allowlist they relay to any hostname.
GV_SUFFIXES = ("googlevideo.com",)
WS_SUFFIXES = ("youtube.com", "googlevideo.com")
_HOST_RE = re.compile(r"^[a-z0-9]([a-z0-9.\-]*[a-z0-9])?$")


def host_allowed(host, suffixes):
    host = (host or "").lower()
    if not _HOST_RE.match(host) or ".." in host:
        return False
    return any(host == s or host.endswith("." + s) for s in suffixes)

_log_lock = threading.Lock()


def log(msg):
    line = "%s %s\n" % (time.strftime("%Y-%m-%dT%H:%M:%S"), msg)
    with _log_lock:
        try:
            with open(LOG_PATH, "a", buffering=1) as f:
                f.write(line)
        except OSError:
            pass


def gate_password_ok(pw):
    try:
        with open(GATE_HASH_FILE) as f:
            want = f.read().strip()
    except OSError:
        return False
    return hashlib.sha256(pw.encode()).hexdigest() == want


def rewrite_body(body, ctype=""):
    body = GV_RE.sub(lambda m: b"%s/gv/" % PUB_B + m.group(1), body)
    # protocol-relative googlevideo references (SABR configs inline hosts
    # without a scheme). A bare-host pass proved too greedy and corrupted
    # API JSON (app retried /youtubei/v1/search endlessly) — do not re-add
    # without anchoring evidence.
    body = GV_RE_PROTOREL.sub(lambda m: b"%s/gv/" % PUB_B + m.group(1), body)
    body = body.replace(b"https://www.youtube.com", PUB_B)
    body = body.replace(b"//www.youtube.com", b"//ytv.sipb.cloud:33733")
    body = body.replace(b"www.youtube.com", PUB_HOSTONLY)
    # SABR stream hosts also arrive base64-packed in the player config —
    # unrewritable by text matching. So inject a fetch/XHR shim into the
    # app HTML that reroutes any googlevideo request the player makes
    # through /gv/ before it leaves the browser.
    if "text/html" in ctype:
        shim = (b'<script src="/shim.js"></script>')
        if b"<head>" in body:
            body = body.replace(b"<head>", b"<head>" + shim, 1)
        else:
            body = shim + body
    return body


def rewrite_set_cookie(value):
    parts = [p.strip() for p in value.split(";")]
    keep = []
    for p in parts:
        low = p.lower()
        if low.startswith("domain="):
            keep.append("Domain=ytv.sipb.cloud")
        elif low == "secure":
            continue
        elif low.startswith("samesite="):
            continue
        else:
            keep.append(p)
    if not any(p.lower().startswith("samesite=") for p in keep):
        keep.append("SameSite=Lax")
    return "; ".join(keep)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "ytv"
    sys_version = ""

    # ---- plumbing -------------------------------------------------------

    def log_message(self, fmt, *args):  # silence stderr chatter
        pass

    def send_bytes(self, status, ctype, body, extra_headers=()):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in extra_headers:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def redirect(self, loc):
        self.send_response(302)
        self.send_header("Location", loc)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def has_gate_cookie(self):
        cookie = self.headers.get("Cookie", "")
        for part in cookie.split(";"):
            k, _, v = part.strip().partition("=")
            if k == GATE_COOKIE_NAME and v == GATE_COOKIE_VALUE:
                return True
        return False

    def read_body_stream(self):
        """Yield request-body bytes; handles Content-Length and chunked."""
        te = (self.headers.get("Transfer-Encoding") or "").lower()
        if "chunked" in te:
            while True:
                line = self.rfile.readline(64)
                size = int(line.split(b";")[0].strip() or b"0", 16)
                if size == 0:
                    self.rfile.readline(2)
                    return
                data = self.rfile.read(size)
                yield data
                self.rfile.readline(2)
        else:
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                length = 0
            remaining = length
            while remaining > 0:
                chunk = self.rfile.read(min(65536, remaining))
                if not chunk:
                    return
                remaining -= len(chunk)
                yield chunk

    def read_body_all(self):
        return b"".join(self.read_body_stream())

    def upstream_cookie(self):
        """The browser's Cookie header minus our own gate cookie (which is
        the gate secret and must never reach Google)."""
        raw = self.headers.get("Cookie")
        if not raw:
            return None
        keep = []
        for c in raw.split(";"):
            c = c.strip()
            if c and c.split("=", 1)[0].strip() != GATE_COOKIE_NAME:
                keep.append(c)
        return "; ".join(keep) or None

    def upstream_headers(self, host, extra=()):
        h = {"Host": host, "User-Agent": TV_UA,
             "Accept-Encoding": "identity", "Connection": "close"}
        names = ["Content-Type", "Range", "Accept", "Accept-Language",
                 "Authorization", "X-Origin"]
        # Client-context headers: forward by prefix, not a fixed list (a fixed
        # list dropping Authorization caused the 2026-11 sign-in outage).
        names += [n for n in self.headers.keys()
                  if n.lower().startswith(("x-goog-", "x-youtube-"))]
        for src in names:
            v = self.headers.get(src)
            if not v:
                continue
            # Only an OAuth Bearer token belongs to Google; a Basic gate
            # credential cached by the browser must not be passed on.
            if src == "Authorization" and not v.lower().startswith("bearer "):
                continue
            h[src] = v
        if not host.endswith("googlevideo.com"):
            ck = self.upstream_cookie()
            if ck:
                h["Cookie"] = ck
        if host.endswith("googlevideo.com"):
            h["Referer"] = "https://www.youtube.com/"
            h["Origin"] = "https://www.youtube.com"
        else:
            h["Referer"] = "https://www.youtube.com/tv"
            h["Origin"] = "https://www.youtube.com"
        h.update(extra)
        return h

    # ---- proxy core -----------------------------------------------------

    def proxy(self, host, path_q, mask_400_pending=False, rewrite=True):
        """Relay this request to https://host/path_q, streaming media."""
        body = self.read_body_all()
        # Full visibility on auth/lounge traffic (these decide sign-in).
        if "oauth" in path_q or "lounge" in path_q.lower():
            log("%s AUTH-REQ %s %s body=%r"
                % (self.client_address[0], self.command, path_q[:70],
                   body[:400]))
        try:
            conn = http.client.HTTPSConnection(host, timeout=600,
                                               context=SSL_CTX)
            conn.request(self.command, path_q, body=body,
                         headers=self.upstream_headers(host))
            resp = conn.getresponse()
        except OSError as e:
            log("upstream-err %s %s err=%s" % (host, path_q[:80], e))
            self.send_bytes(502, "text/plain", b"upstream error\n")
            return None, None

        status = resp.status
        ctype = (resp.getheader("Content-Type") or "").lower()

        if mask_400_pending and status == 400:
            resp.read()
            conn.close()
            log("%s %s -> mask400 body=%r"
                % (self.client_address[0], path_q[:60], body[:300]))
            self.send_bytes(200, "application/json",
                            b'{"error": "authorization_pending",'
                            b' "error_description": "Precondition Required"}')
            return None, None

        if rewrite and any(t in ctype for t in REWRITE_TYPES):
            data = rewrite_body(resp.read(), ctype)
            conn.close()
            if "/youtubei/v1/player" in path_q:
                try:
                    import json as _json
                    parsed = _json.loads(data)
                    ps = parsed.get("playabilityStatus", {})
                    sd = parsed.get("streamingData", {})
                    fmts = (sd.get("formats", [])
                            + sd.get("adaptiveFormats", []))
                    log("%s PLAYER %s -> status=%s reason=%r "
                        "streamingData_keys=%s formats=%s drm=%d sabr=%s "
                        "cookie_fwd=%s bearer_fwd=%s"
                        % (self.client_address[0], path_q[:60],
                           ps.get("status"), str(ps.get("reason"))[:80],
                           list(sd.keys()), len(fmts),
                           sum(1 for f in fmts if f.get("drmFamilies")
                               or f.get("drmTrackType")),
                           bool(sd.get("serverAbrStreamingUrl")),
                           bool(self.upstream_cookie()),
                           (self.headers.get("Authorization") or ""
                            ).lower().startswith("bearer ")))
                except Exception as e:
                    log("%s PLAYER %s parse-err %s"
                        % (self.client_address[0], path_q[:60], e))
            self.send_rewritten(status, resp, ctype, data)
            return resp, conn

        # stream (media/UMP/anything else): close-delimited, no buffering
        if "oauth" in path_q or "lounge" in path_q.lower():
            # OAuth responses are small JSON — buffer to log the body.
            data = resp.read()
            conn.close()
            log("%s AUTH-RSP %s -> %d body=%r"
                % (self.client_address[0], path_q[:70], status, data[:300]))
            self.send_response(status)
            self.send_header("Content-Type",
                             resp.getheader("Content-Type")
                             or "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(data)
            self.close_connection = True
            return
        self.send_response(status)
        for name in ("Content-Type", "Cache-Control", "Content-Range",
                     "Accept-Ranges", "ETag", "Last-Modified", "Vary",
                     "Access-Control-Allow-Origin"):
            v = resp.getheader(name)
            if v:
                self.send_header(name, v)
        self.send_header("Connection", "close")
        self.end_headers()
        try:
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                self.wfile.write(chunk)
                self.wfile.flush()
        except OSError:
            pass
        conn.close()
        self.close_connection = True
        return resp, conn

    def send_rewritten(self, status, resp, ctype, data):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        for name, value in resp.getheaders():
            low = name.lower()
            if low in STRIP_RES_HEADERS or low == "set-cookie":
                continue
            self.send_header(name, value)
        for value in resp.getheaders():
            if value[0].lower() == "set-cookie":
                self.send_header("Set-Cookie",
                                 rewrite_set_cookie(value[1]))
        self.end_headers()
        self.wfile.write(data)

    # ---- routing ---------------------------------------------------------

    def websocket_tunnel(self, target_host, path_q):
        """Relay a WebSocket handshake + stream to an upstream youtube host.

        Google rejects Lounge WebSockets whose Origin is not a youtube.com
        origin, so the browser reaches them via ws://OURORIGIN/ws/<host>/…
        and we re-handshake upstream with forged Origin/UA, then blind-pipe
        both directions (WebSocket frames pass through untouched).
        """
        import socket

        fwd = []
        for name, value in self.headers.items():
            low = name.lower()
            if low in ("host", "origin", "connection", "upgrade",
                       "referer", "user-agent", "cookie"):
                continue
            fwd.append((name, value))
        upstream = socket.create_connection((target_host, 443), timeout=30)
        tls = SSL_CTX.wrap_socket(upstream, server_hostname=target_host)
        lines = ["GET %s HTTP/1.1" % path_q,
                 "Host: %s" % target_host,
                 "Upgrade: websocket",
                 "Connection: Upgrade",
                 "Origin: https://%s" % target_host,
                 "Referer: https://www.youtube.com/",
                 "User-Agent: %s" % TV_UA]
        for name, value in fwd:
            if name.lower().startswith("sec-websocket-"):
                lines.append("%s: %s" % (name, value))
        lines.append("\r\n")
        tls.sendall("\r\n".join(lines).encode())

        # Read the upstream handshake response head
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = tls.recv(4096)
            if not chunk:
                break
            head += chunk
        head_part, _, rest = head.partition(b"\r\n\r\n")
        status_line = head_part.split(b"\r\n")[0]

        self.send_response_only(101 if b" 101 " in status_line + b" "
                                else int(status_line.split(b" ")[1]))
        for hl in head_part.split(b"\r\n")[1:]:
            hl_low = hl.lower()
            if hl_low.startswith(b"connection") or hl_low.startswith(
                    b"transfer-encoding") or hl_low.startswith(
                    b"content-length"):
                continue
            self.send_header(hl.split(b":", 1)[0].decode("latin-1").strip(),
                             hl.split(b":", 1)[1].decode("latin-1").strip())
        self.send_header("Connection", "close")
        self.end_headers()
        if rest:
            try:
                self.wfile.write(rest)
            except OSError:
                tls.close()
                self.close_connection = True
                return
        self.wfile.flush()
        self.close_connection = True

        def pump(src, dst):
            try:
                while True:
                    data = src.recv(65536)
                    if not data:
                        break
                    dst.sendall(data)
            except OSError:
                pass
            try:
                dst.shutdown(socket.SHUT_WR)
            except OSError:
                pass

        t = threading.Thread(target=pump, args=(self.connection, tls),
                             daemon=True)
        t.start()
        pump(tls, self.connection)
        t.join(timeout=5)
        try:
            tls.close()
        except OSError:
            pass
        log("%s WS %s%s closed" % (self.client_address[0], target_host,
                                   path_q[:60]))

    def route(self):
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path
        query = parsed.query
        path_q = self.path if query else path
        rip = self.client_address[0]

        if path == "/healthz":
            return self.send_bytes(200, "text/plain", b"ok\n")
        if path == "/shim.js":
            # Runs before app JS (injected at <head>): reroutes googlevideo
            # requests to the /gv/ relay. Covers URLs constructed client-
            # side from base64 SABR configs, which text rewrites can't see.
            try:
                with open(SHIM_PATH, "rb") as f:
                    js = f.read()
            except OSError:
                js = b""
            return self.send_bytes(200, "application/javascript", js)
        if path == "/echo":
            body = ("remote_addr=%s\nxff=%s\n"
                    % (rip, self.headers.get("X-Forwarded-For", ""))).encode()
            return self.send_bytes(200, "text/plain", body)

        if path == "/gate":
            auth = self.headers.get("Authorization", "")
            ok = False
            if auth.startswith("Basic "):
                try:
                    user, _, pw = base64_decode(auth[6:]).partition(":")
                    ok = user == GATE_USER and gate_password_ok(pw)
                except Exception:
                    ok = False
            if not ok:
                self.send_response(401)
                self.send_header("WWW-Authenticate", 'Basic realm="ytv"')
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            with open(GATE_HTML, "rb") as f:
                html = f.read()
            return self.send_bytes(200, "text/html", html, extra_headers=[
                ("Set-Cookie", "%s=%s; Path=/; Max-Age=31536000; SameSite=Lax"
                 % (GATE_COOKIE_NAME, GATE_COOKIE_VALUE))])

        if path.startswith("/gv/"):
            rest = path[len("/gv/"):]
            gvhost, _, gvpath = rest.partition("/")
            if not host_allowed(gvhost, GV_SUFFIXES):
                log("%s GV-DENIED host=%r" % (rip, gvhost[:80]))
                return self.send_bytes(403, "text/plain", b"host not allowed\n")
            upstream_path = "/" + gvpath + (("?" + query) if query else "")
            resp, _ = self.proxy(gvhost, upstream_path, rewrite=False)
            log("%s GV %s%s -> %s"
                % (rip, gvhost, gvpath[:40],
                   resp.status if resp else "?"))
            return

        if not self.has_gate_cookie():
            return self.redirect("/gate")

        if (self.headers.get("Upgrade") or "").lower() == "websocket" \
                and path.startswith("/ws/"):
            segs = path[len("/ws/"):].split("/", 1)
            target_host = segs[0]
            if not host_allowed(target_host, WS_SUFFIXES):
                log("%s WS-DENIED host=%r" % (rip, target_host[:80]))
                return self.send_bytes(403, "text/plain", b"host not allowed\n")
            rest = "/" + (segs[1] if len(segs) > 1 else "")
            path_q_ws = rest + (("?" + query) if query else "")
            return self.websocket_tunnel(target_host, path_q_ws)

        if path == "/o/oauth2/token":
            if os.path.exists(TOKEN_FILE):
                try:
                    with open(TOKEN_FILE, "rb") as f:
                        data = f.read()
                    self.read_body_all()
                    log("%s TOKEN-HATCH delivered %d bytes"
                        % (rip, len(data)))
                    return self.send_bytes(200, "application/json", data)
                except OSError:
                    pass
            return self.proxy(UPSTREAM, path_q, mask_400_pending=True,
                              rewrite=False)

        if path.startswith("/o/oauth2/"):
            return self.proxy(UPSTREAM, path_q, mask_400_pending=True,
                              rewrite=False)

        # /tv, static, youtubei APIs, everything else
        resp, _ = self.proxy(UPSTREAM, path_q)
        if resp:
            log("%s %s -> %s" % (rip, path_q[:90], resp.status))

    do_GET = do_POST = do_HEAD = do_PUT = do_DELETE = do_OPTIONS = route

    def do_HEAD(self):  # keep parity
        self.route()


def base64_decode(s):
    import base64
    return base64.b64decode(s).decode("utf-8", "replace")


def main():
    port = int(os.environ.get("PORT", "33733"))
    httpd = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    httpd.daemon_threads = True
    # Self-signed TLS on the exposed port (djbclark's call 2026-11-16: the
    # Show accepts the bad cert). TLS=0 reverts to plain HTTP.
    if os.environ.get("TLS", "1") == "1":
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(os.environ.get("CERT", "/app/cert.pem"),
                            os.environ.get("KEY", "/app/key.pem"))
        httpd.socket = ctx.wrap_socket(httpd.socket, server_side=True)
        log("ytv proxy listening on %d (TLS, self-signed)" % port)
    else:
        log("ytv proxy listening on %d (plain HTTP)" % port)
    httpd.serve_forever()


if __name__ == "__main__":
    main()
