"""the SIS contact relay.

Receives contact form submissions from the thesisdg.com Worker over HTTPS
(bearer token) and delivers them through the internal Mailu SMTP on port 25.

Recipients and sender are fixed by configuration; nothing in the request can
choose who receives the mail, so the relay is never an open mail relay.
Standard library only.
"""

import hmac
import html
import json
import logging
import os
import re
import smtplib
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MAX_BODY = 64 * 1024
MAX_FIELDS = 40
MAX_KEY = 80
MAX_VALUE = 5000
MAX_SUBJECT = 200
# Keep in sync with EMAIL in src/worker.js.
EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]{1,64}@(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,24}$")
FORMS = {
    "contacto": "Cuestionario",
    "proyecto": "Nuevo proyecto",
    "portfolio": "Portfolio",
}

log = logging.getLogger("relay")


class Config:
    def __init__(self, env=os.environ):
        self.token = env.get("RELAY_TOKEN", "")
        self.smtp_host = env.get("SMTP_HOST", "mail.box-build.com")
        self.smtp_port = int(env.get("SMTP_PORT", "25"))
        self.mail_from = env.get("MAIL_FROM", "no-reply@thesisdg.com")
        self.mail_to = env.get("MAIL_TO", "contacto@thesisdg.com")
        self.copy_to = [a.strip() for a in env.get("MAIL_COPY", "").split(",") if a.strip()]
        if len(self.token) < 32:
            raise SystemExit("RELAY_TOKEN must be set (32+ characters)")


class BadRequest(Exception):
    pass


def clean_line(value, limit):
    """One header-safe line: no control characters, bounded length."""
    text = re.sub(r"[\x00-\x1f\x7f]+", " ", str(value)).strip()
    return text[:limit]


def parse_submission(raw):
    try:
        data = json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        raise BadRequest("invalid json")
    if not isinstance(data, dict):
        raise BadRequest("invalid json")
    form = data.get("form")
    if form not in FORMS:
        raise BadRequest("unknown form")
    reply_to = clean_line(data.get("reply_to", ""), 254)
    if not EMAIL_RE.match(reply_to):
        raise BadRequest("invalid reply_to")
    fields = data.get("fields")
    if not isinstance(fields, list) or not fields or len(fields) > MAX_FIELDS:
        raise BadRequest("invalid fields")
    rows = []
    for item in fields:
        if not (isinstance(item, list) and len(item) == 2):
            raise BadRequest("invalid fields")
        key = clean_line(item[0], MAX_KEY)
        value = str(item[1]).replace("\r\n", "\n").strip()[:MAX_VALUE]
        if key and value:
            rows.append((key, value))
    if not rows:
        raise BadRequest("invalid fields")
    subject = clean_line(data.get("subject", ""), MAX_SUBJECT) or FORMS[form]
    return {"form": form, "reply_to": reply_to, "subject": subject, "rows": rows}


def build_message(cfg, sub):
    msg = EmailMessage()
    msg["From"] = formataddr(("the SIS · Web", cfg.mail_from))
    msg["To"] = cfg.mail_to
    msg["Reply-To"] = sub["reply_to"]
    msg["Subject"] = sub["subject"]
    msg["Date"] = formatdate(localtime=False)
    msg["Message-ID"] = make_msgid(domain=cfg.mail_from.split("@")[-1])
    msg["X-The-SIS-Form"] = sub["form"]
    text = "\n".join(f"{k}: {v}" for k, v in sub["rows"])
    msg.set_content(f"{FORMS[sub['form']]} desde thesisdg.com\n\n{text}\n")
    cells = "".join(
        "<tr><th align=left valign=top style='padding:6px 12px;background:#f6eef2'>"
        f"{html.escape(k)}</th><td style='padding:6px 12px;white-space:pre-wrap'>"
        f"{html.escape(v)}</td></tr>"
        for k, v in sub["rows"]
    )
    msg.add_alternative(
        f"<p>{html.escape(FORMS[sub['form']])} desde thesisdg.com</p>"
        f"<table cellspacing=0 style='border-collapse:collapse;font-family:sans-serif'>{cells}</table>",
        subtype="html",
    )
    return msg


def deliver(cfg, msg):
    recipients = [cfg.mail_to, *cfg.copy_to]
    with smtplib.SMTP(cfg.smtp_host, cfg.smtp_port, timeout=20) as smtp:
        smtp.send_message(msg, from_addr=cfg.mail_from, to_addrs=recipients)


def make_handler(cfg, send=deliver):
    class Handler(BaseHTTPRequestHandler):
        server_version = "thesis-relay"
        sys_version = ""
        timeout = 10  # slow clients cannot hold a thread

        def reply(self, status, body):
            payload = json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def do_GET(self):
            if self.path == "/healthz":
                return self.reply(200, {"ok": True})
            return self.reply(404, {"ok": False, "error": "not found"})

        def do_POST(self):
            if self.path != "/send":
                return self.reply(404, {"ok": False, "error": "not found"})
            auth = self.headers.get("Authorization", "")
            if not hmac.compare_digest(auth.encode(), f"Bearer {cfg.token}".encode()):
                return self.reply(401, {"ok": False, "error": "unauthorized"})
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                length = -1
            if length < 0 or length > MAX_BODY:
                return self.reply(413, {"ok": False, "error": "too large"})
            try:
                sub = parse_submission(self.rfile.read(length))
            except BadRequest as exc:
                return self.reply(400, {"ok": False, "error": str(exc)})
            try:
                send(cfg, build_message(cfg, sub))
            except (OSError, smtplib.SMTPException) as exc:
                log.error("delivery failed form=%s: %s", sub["form"], exc.__class__.__name__)
                return self.reply(502, {"ok": False, "error": "delivery failed"})
            log.info("delivered form=%s fields=%d", sub["form"], len(sub["rows"]))
            return self.reply(200, {"ok": True})

        def log_message(self, fmt, *args):
            log.debug(fmt, *args)

    return Handler


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    cfg = Config()
    port = int(os.environ.get("PORT", "8080"))
    log.info("relay listening on %d -> %s:%d", port, cfg.smtp_host, cfg.smtp_port)
    ThreadingHTTPServer(("0.0.0.0", port), make_handler(cfg)).serve_forever()


if __name__ == "__main__":
    main()
