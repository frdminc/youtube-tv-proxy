"""Unit tests for app/proxy.py (stdlib unittest, no sockets, no network).

  python3 -B -m unittest discover -s tests
"""
import hashlib
import hmac
import io
import os
import sys
import tempfile
import unittest
from email.parser import BytesParser

sys.dont_write_bytecode = True  # app/__pycache__ is tracked: never rewrite it
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
import proxy  # noqa: E402


class FakeResp:
    def __init__(self, headers):
        self._h = headers

    def getheaders(self):
        return self._h


def make_handler(headers=None, peer="127.0.0.1"):
    h = proxy.Handler.__new__(proxy.Handler)
    h.wfile = io.BytesIO()
    h.request_version = "HTTP/1.1"
    h.requestline = "GET / HTTP/1.1"
    h.command = "GET"
    h.client_address = (peer, 5555)
    h.headers = BytesParser().parsebytes(
        "".join("%s: %s\r\n" % kv for kv in (headers or [])).encode()
        + b"\r\n")
    return h


def parse_head(raw):
    head = raw.split(b"\r\n\r\n", 1)[0]
    lines = head.split(b"\r\n")[1:]
    return [tuple(x.strip().decode() for x in ln.split(b":", 1))
            for ln in lines]


class DedupeHeaders(unittest.TestCase):
    def test_player_response_headers_sent_once(self):
        upstream = [
            ("Content-Type", "application/json; charset=utf-8"),
            ("Content-Length", "999"),
            ("Server", "ESF"),
            ("Date", "Sat, 21 Nov 2026 00:00:00 GMT"),
            ("Cache-Control", "private"),
            ("Vary", "Origin"),
            ("Vary", "X-Origin"),
            ("Connection", "close"),
            ("Alt-Svc", "h3=:443"),
            ("Set-Cookie", "A=1; Domain=.youtube.com; Secure; SameSite=None"),
            ("Set-Cookie", "B=2; Secure"),
        ]
        h = make_handler()
        h.send_rewritten(200, FakeResp(upstream),
                         "application/json; charset=utf-8", b"{}")
        pairs = parse_head(h.wfile.getvalue())
        names = [n.lower() for n, _ in pairs]
        for once in ("content-type", "content-length", "server", "date",
                     "cache-control"):
            self.assertEqual(names.count(once), 1, once)
        self.assertEqual(dict(pairs)["Content-Type"],
                         "application/json; charset=utf-8")
        self.assertEqual(dict(pairs)["Content-Length"], "2")
        self.assertEqual(dict(pairs)["Cache-Control"], "no-store")
        self.assertEqual(dict(pairs)["Server"], "ytv")  # ours, not ESF
        self.assertEqual(names.count("vary"), 2)          # legit repeats kept
        self.assertNotIn("alt-svc", names)
        self.assertNotIn("connection", names)
        cookies = [v for n, v in pairs if n.lower() == "set-cookie"]
        self.assertEqual(len(cookies), 2)
        self.assertTrue(all("Secure" not in c for c in cookies))
        self.assertTrue(h.wfile.getvalue().endswith(b"\r\n\r\n{}"))


class Gate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.hash = os.path.join(self.tmp.name, "gate_hash.txt")
        self.secret = os.path.join(self.tmp.name, "gate_secret.txt")
        self._old = (proxy.GATE_HASH_FILE, proxy.GATE_SECRET_FILE)
        proxy.GATE_HASH_FILE, proxy.GATE_SECRET_FILE = self.hash, self.secret

    def tearDown(self):
        proxy.GATE_HASH_FILE, proxy.GATE_SECRET_FILE = self._old
        self.tmp.cleanup()

    def put(self, path, text):
        with open(path, "w") as f:
            f.write(text + "\n")

    def test_cookie_is_hmac_of_label(self):
        self.put(self.secret, "s3cret")
        want = hmac.new(b"s3cret", b"ytv-gate-v1", hashlib.sha256).hexdigest()
        self.assertEqual(proxy.gate_cookie_value(), want)
        ok = make_handler([("Cookie", "x=1; ytvgate=%s" % want)])
        bad = make_handler([("Cookie", "ytvgate=s3cret")])
        none = make_handler()
        self.assertTrue(ok.has_gate_cookie())
        self.assertFalse(bad.has_gate_cookie())
        self.assertFalse(none.has_gate_cookie())

    def test_fail_closed_without_secret(self):
        self.assertIsNone(proxy.gate_cookie_value())
        self.assertFalse(proxy.gate_configured())
        h = make_handler([("Cookie", "ytvgate=")])
        self.assertFalse(h.has_gate_cookie())
        self.put(self.hash, hashlib.sha256(b"pw").hexdigest())
        self.assertFalse(proxy.gate_configured())     # secret still missing
        self.assertTrue(proxy.gate_password_ok("pw"))
        os.remove(self.hash)
        self.assertFalse(proxy.gate_password_ok("pw"))

    def test_password_check(self):
        self.put(self.hash, hashlib.sha256(b"right").hexdigest())
        self.assertTrue(proxy.gate_password_ok("right"))
        self.assertFalse(proxy.gate_password_ok("wrong"))

    def test_gate_route_503_when_unconfigured(self):
        h = make_handler()
        h.path = "/gate"
        proxy.Handler.route(h)
        self.assertTrue(h.wfile.getvalue().startswith(b"HTTP/1.1 503"))

    def test_no_literal_secret_in_source(self):
        with open(proxy.__file__) as f:
            src = f.read()
        self.assertNotIn("GATE_COOKIE_VALUE", src)


class ClientIp(unittest.TestCase):
    def test_xff_trusted_only_from_loopback(self):
        h = make_handler([("X-Forwarded-For", "203.0.113.9")], "127.0.0.1")
        self.assertEqual(h.client_ip(), "203.0.113.9")
        h = make_handler([("X-Forwarded-For", "1.1.1.1, 203.0.113.9")])
        self.assertEqual(h.client_ip(), "203.0.113.9")  # rightmost = Caddy's
        h = make_handler([("X-Forwarded-For", "203.0.113.9")], "198.51.100.7")
        self.assertEqual(h.client_ip(), "198.51.100.7")
        h = make_handler([("X-Forwarded-For", "garbage")], "127.0.0.1")
        self.assertEqual(h.client_ip(), "127.0.0.1")
        self.assertEqual(make_handler().client_ip(), "127.0.0.1")


class AuthLogging(unittest.TestCase):
    def test_truncated_and_redacted(self):
        body = (b'{"access_token": "ya29.SECRETSECRETSECRET", '
                b'"refresh_token":"1//0gREFRESHREFRESH", "expires_in": 3599}')
        out = proxy.auth_log_body(body)
        self.assertLessEqual(len(out), 40)
        self.assertNotIn(b"SECRET", out)
        self.assertNotIn(b"REFRESH", out)
        self.assertIn(b"<redacted>", out)

    def test_form_encoded_and_cut(self):
        out = proxy.auth_log_body(b"grant_type=refresh_token&refresh_token="
                                  b"1%2F%2FTOPSECRET&client_id=x" * 3)
        self.assertLessEqual(len(out), 40)
        self.assertNotIn(b"TOPSECRET", out)

    def test_redact_text_and_path(self):
        self.assertNotIn("TOK", proxy.redact("/lounge/bc?loungeIdToken=TOK1&a=2"))
        self.assertEqual(len(proxy.auth_log_body(b"x" * 500)), 40)


class YtvHostTest(unittest.TestCase):
    """YTV_HOST moves the public origin, Set-Cookie domain and body rewrites."""

    def run_py(self, env_host):
        import subprocess
        code = (
            "import sys; sys.dont_write_bytecode = True; sys.path.insert(0, %r);"
            "import proxy;"
            "print(proxy.PUB, proxy.YTV_DOMAIN);"
            "print(proxy.rewrite_set_cookie('a=b; Domain=.youtube.com; Secure'))"
            % os.path.join(os.path.dirname(__file__), "..", "app"))
        env = dict(os.environ, PUBLIC_SCHEME="https")
        env.pop("YTV_HOST", None)
        if env_host:
            env["YTV_HOST"] = env_host
        return subprocess.run([sys.executable, "-B", "-c", code], env=env,
                              capture_output=True, text=True, check=True
                              ).stdout.split("\n")

    def test_default_is_unchanged(self):
        out = self.run_py(None)
        self.assertEqual(out[0], "https://ytv.sipb.cloud:33733 ytv.sipb.cloud")

    def test_override(self):
        out = self.run_py("tv.example.org:8443")
        self.assertEqual(out[0], "https://tv.example.org:8443 tv.example.org")
        self.assertIn("Domain=tv.example.org", out[1])

    def test_override_without_port(self):
        out = self.run_py("tv.example.org")
        self.assertEqual(out[0], "https://tv.example.org tv.example.org")


class PlayerPathTest(unittest.TestCase):
    URL = b'{"u":"https://rr1---sn-x.googlevideo.com/videoplayback?a=1"}'

    def test_gv_urls_rewritten_by_default(self):
        out = proxy.rewrite_body(self.URL)
        self.assertIn(b"/gv/rr1---sn-x.googlevideo.com", out)

    def test_keep_gv_leaves_urls_untouched(self):
        out = proxy.rewrite_body(self.URL, keep_gv=True)
        self.assertIn(b"https://rr1---sn-x.googlevideo.com/videoplayback", out)

    def test_tv_config_filter_never_changes_body(self):
        data = b")]}'\n" + b'{"x":{"onesieHotConfig":{"k":1}},"y":2}'
        self.assertEqual(proxy.tv_config_filter(data), data)

    def test_player_ctx_allowlist(self):
        body = (b'{"videoId":"SECRET","params":"abcd","racyCheckOk":true,'
                b'"playbackContext":{"contentPlaybackContext":{"vis":0,"splay":false,'
                b'"referer":"https://x/secret"}}}')
        ctx = proxy.player_ctx(body)
        self.assertEqual(ctx["vis"], 0)
        self.assertEqual(ctx["params_len"], 4)
        self.assertNotIn("SECRET", str(ctx))
        self.assertNotIn("referer", ctx)


class FontRelayTest(unittest.TestCase):
    CSS = (b'@font-face{src:url(//www.gstatic.com/ytlr/fonts/YTSans-Regular-v1.woff2)}'
           b'x{src:url(https://www.gstatic.com/ytlr/fonts/A.ttf)}')

    def test_font_urls_become_same_origin(self):
        out = proxy.rewrite_fonts(self.CSS)
        self.assertIn(b"url(/gst/ytlr/fonts/YTSans-Regular-v1.woff2)", out)
        self.assertIn(proxy.PUB_B + b"/gst/ytlr/fonts/A.ttf", out)
        self.assertNotIn(b"https:/gst", out)
        self.assertNotIn(b"gstatic.com/ytlr/fonts", out)

    def test_rewrite_body_applies_font_rewrite(self):
        self.assertIn(b"/gst/ytlr/fonts/", proxy.rewrite_body(self.CSS))

    def test_other_gstatic_paths_untouched(self):
        s = b"https://www.gstatic.com/ytlr/img/x.png"
        self.assertEqual(proxy.rewrite_fonts(s), s)

    def test_path_allowlist(self):
        ok = proxy.FONT_PATH_RE.match
        self.assertTrue(ok("/gst/ytlr/fonts/YouTubeIconsOutlinedExperimental-Regular-v157.ttf"))
        for bad in ("/gst/ytlr/fonts/../x", "/gst/ytlr/img/a.png",
                    "/gst/ytlr/fonts/a/b", "/gst/other/a.ttf", "/gst/ytlr/fonts/"):
            self.assertFalse(ok(bad), bad)

    def test_route_rejects_bad_path_without_network(self):
        h = make_handler()
        h.path = "/gst/ytlr/fonts/../x"
        proxy.Handler.route(h)
        self.assertTrue(h.wfile.getvalue().startswith(b"HTTP/1.1 403"))


class RuntimeStartScriptTest(unittest.TestCase):
    def test_start_sh_materializes_runtime_secrets_with_0600(self):
        import subprocess
        start_sh = os.path.join(os.path.dirname(__file__), "..", "app", "start.sh")
        with tempfile.TemporaryDirectory() as tmp:
            rt_dir = os.path.join(tmp, "rt")
            missing_dir = os.path.join(tmp, "missing")
            env = {
                "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
                "YTV_START_PREPARE_ONLY": "1",
                "YTV_RUNTIME_SECRETS_DIR": rt_dir,
                "GATE_HASH": os.path.join(missing_dir, "gate_hash.txt"),
                "GATE_SECRET": os.path.join(missing_dir, "gate_secret.txt"),
                "YTV_CERT": os.path.join(missing_dir, "cert.pem"),
                "YTV_KEY": os.path.join(missing_dir, "key.pem"),
                "YTV_GATE_PASSWORD": "unit-test-password",
                "YTV_GATE_SECRET_VAL": "unit-test-cookie-secret",
                "YTV_TLS_CERT_PEM": "CERT-DATA",
                "YTV_TLS_KEY_PEM": "KEY-DATA",
            }
            subprocess.run(["/bin/sh", start_sh], env=env, check=True)
            expected_hash = hashlib.sha256(b"unit-test-password").hexdigest()
            with open(os.path.join(rt_dir, "gate_hash.txt")) as f:
                self.assertEqual(f.read().strip(), expected_hash)
            with open(os.path.join(rt_dir, "gate_secret.txt")) as f:
                self.assertEqual(f.read().strip(), "unit-test-cookie-secret")
            with open(os.path.join(rt_dir, "cert.pem")) as f:
                self.assertEqual(f.read().strip(), "CERT-DATA")
            with open(os.path.join(rt_dir, "key.pem")) as f:
                self.assertEqual(f.read().strip(), "KEY-DATA")
            self.assertEqual(os.stat(rt_dir).st_mode & 0o777, 0o700)
            for fn in ("gate_hash.txt", "gate_secret.txt", "cert.pem", "key.pem"):
                self.assertEqual(os.stat(os.path.join(rt_dir, fn)).st_mode & 0o777, 0o600, fn)


if __name__ == "__main__":
    unittest.main()
