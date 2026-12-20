import json
import smtplib
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import app

TOKEN = "t" * 40
ENV = {
    "RELAY_TOKEN": TOKEN,
    "MAIL_FROM": "no-reply@thesisdg.com",
    "MAIL_TO": "contacto@thesisdg.com",
    "MAIL_COPY": "berennise.ramirez@gmail.com",
}
GOOD = {
    "form": "contacto",
    "subject": "Nuevo cuestionario the SIS · Ana · Argentina",
    "reply_to": "ana@example.com",
    "fields": [["Nombre", "Ana <b>"], ["Servicios", "Identidad, Packaging"]],
}


class RelayTest(unittest.TestCase):
    def setUp(self):
        self.cfg = app.Config(ENV)
        self.sent = []
        self.fail = False

        def send(cfg, msg):
            if self.fail:
                raise smtplib.SMTPServerDisconnected("down")
            self.sent.append((msg, [cfg.mail_to, *cfg.copy_to]))

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), app.make_handler(self.cfg, send))
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()

    def post(self, body, token=TOKEN, path="/send"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        req = urllib.request.Request(self.url + path, data=data, method="POST")
        if token is not None:
            req.add_header("Authorization", f"Bearer {token}")
        try:
            with urllib.request.urlopen(req) as res:
                return res.status, json.loads(res.read())
        except urllib.error.HTTPError as err:
            return err.code, json.loads(err.read())

    def test_delivers_to_fixed_recipients_with_reply_to(self):
        status, body = self.post(GOOD)
        self.assertEqual((status, body), (200, {"ok": True}))
        msg, rcpts = self.sent[0]
        self.assertEqual(rcpts, ["contacto@thesisdg.com", "berennise.ramirez@gmail.com"])
        self.assertEqual(msg["To"], "contacto@thesisdg.com")
        self.assertIn("no-reply@thesisdg.com", msg["From"])
        self.assertEqual(msg["Reply-To"], "ana@example.com")
        self.assertEqual(msg["Subject"], GOOD["subject"])
        self.assertNotIn("Bcc", msg)
        html_part = msg.get_body(("html",)).get_content()
        self.assertIn("Ana &lt;b&gt;", html_part)
        self.assertIn("Nombre: Ana <b>", msg.get_body(("plain",)).get_content())

    def test_request_cannot_choose_recipients(self):
        status, _ = self.post({**GOOD, "to": "victim@example.com", "copy": "x@example.com"})
        self.assertEqual(status, 200)
        _, rcpts = self.sent[0]
        self.assertNotIn("victim@example.com", rcpts)
        self.assertNotIn("x@example.com", rcpts)

    def test_rejects_missing_or_wrong_token(self):
        self.assertEqual(self.post(GOOD, token=None), (401, {"ok": False, "error": "unauthorized"}))
        self.assertEqual(self.post(GOOD, token="wrong")[0], 401)
        self.assertEqual(self.sent, [])

    def test_rejects_header_injection_in_reply_to(self):
        status, body = self.post({**GOOD, "reply_to": "a@example.com\r\nBcc: v@example.com"})
        self.assertEqual((status, body), (400, {"ok": False, "error": "invalid reply_to"}))
        self.assertEqual(self.sent, [])

    def test_rejects_malformed_reply_to(self):
        for bad in ["a(b@x.com", "a@x..com", "a@-x.com", "ñoño@x.com", "a@x.c"]:
            with self.assertRaises(app.BadRequest, msg=bad):
                app.parse_submission(json.dumps({**GOOD, "reply_to": bad}))

    def test_subject_newlines_are_flattened(self):
        self.post({**GOOD, "subject": "Hola\r\nBcc: v@example.com"})
        msg, _ = self.sent[0]
        self.assertEqual(msg["Subject"], "Hola Bcc: v@example.com")
        self.assertNotIn("Bcc", msg)

    def test_rejects_bad_payloads(self):
        cases = [
            (b"not json", "invalid json"),
            ({**GOOD, "form": "spam"}, "unknown form"),
            ({**GOOD, "fields": []}, "invalid fields"),
            ({**GOOD, "fields": [["a", "b"]] * 41}, "invalid fields"),
            ({**GOOD, "fields": [["", ""]]}, "invalid fields"),
        ]
        for body, error in cases:
            self.assertEqual(self.post(body), (400, {"ok": False, "error": error}))
        self.assertEqual(self.sent, [])

    def test_rejects_oversized_body(self):
        big = {**GOOD, "fields": [["Mensaje", "x" * (70 * 1024)]]}
        self.assertEqual(self.post(big)[0], 413)
        self.assertEqual(self.sent, [])

    def test_smtp_failure_is_502(self):
        self.fail = True
        self.assertEqual(self.post(GOOD), (502, {"ok": False, "error": "delivery failed"}))

    def test_health_and_unknown_paths(self):
        with urllib.request.urlopen(self.url + "/healthz") as res:
            self.assertEqual(res.status, 200)
        self.assertEqual(self.post(GOOD, path="/other")[0], 404)

    def test_short_token_refuses_to_start(self):
        with self.assertRaises(SystemExit):
            app.Config({"RELAY_TOKEN": "short"})


if __name__ == "__main__":
    unittest.main()
