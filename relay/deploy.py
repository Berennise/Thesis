#!/usr/bin/env python3
"""Deploy the contact relay to Dokploy (project "Thesis", compose "relay").

Run from WSL (it uses the operator's SSH key and Dokploy API key):
    python3 relay/deploy.py

- Ensures the relay token exists on the server (/root/thesis-secrets/relay-token, 600).
- Opens an SSH tunnel to the Dokploy API, creates project/compose/domain when
  missing, uploads relay/compose.template.yml with relay/app.py inlined, deploys
  and waits for the result. Secrets are never printed.
"""

import json
import os
import pathlib
import subprocess
import sys
import time
import urllib.request

HERE = pathlib.Path(__file__).resolve().parent
SSH = ["ssh", "-i", os.path.expanduser("~/.config/tango-local/ssh/ruleer_deploy"), "-p", "2222",
       "-o", "BatchMode=yes", "root@207.244.243.106"]
API_KEY = pathlib.Path(os.path.expanduser("~/.config/tango-local/dokploy-api-key")).read_text().strip()
PORT = 13002
BASE = f"http://127.0.0.1:{PORT}/api"
HOST = "relay.thesisdg.com"


def api(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(f"{BASE}/{path}", data=data, method=method,
                                 headers={"x-api-key": API_KEY, "content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as res:
        raw = res.read()
    return json.loads(raw) if raw else None


def server_token():
    script = ("install -d -m 700 /root/thesis-secrets; F=/root/thesis-secrets/relay-token; "
              "[ -s $F ] || (umask 077; openssl rand -hex 32 > $F); chmod 600 $F; cat $F")
    return subprocess.run(SSH + [script], check=True, capture_output=True, text=True).stdout.strip()


def compose_file():
    app = (HERE / "app.py").read_text().replace("$", "$$")
    body = "\n".join(("      " + line) if line else "" for line in app.splitlines())
    return (HERE / "compose.template.yml").read_text().replace("__APP__", body)


def main():
    token = server_token()
    assert len(token) == 64, "relay token missing on server"
    tunnel = subprocess.Popen(SSH[:-1] + ["-o", "ExitOnForwardFailure=yes", "-N",
                                          "-L", f"{PORT}:127.0.0.1:3000", SSH[-1]])
    try:
        for _ in range(30):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{PORT}/", timeout=2)
                break
            except Exception:
                time.sleep(1)
        projects = api("GET", "project.all")
        project = next((p for p in projects if p["name"] == "Thesis"), None)
        if not project:
            api("POST", "project.create", {"name": "Thesis", "description": "the SIS (thesisdg.com)"})
            project = next(p for p in api("GET", "project.all") if p["name"] == "Thesis")
            print("project Thesis created")
        env = next(e for e in project["environments"] if e["name"] == "production")
        compose = next((c for c in env.get("compose", []) if c["name"] == "relay"), None)
        if not compose:
            compose = api("POST", "compose.create", {"name": "relay", "environmentId": env["environmentId"],
                                                     "composeType": "docker-compose", "sourceType": "raw",
                                                     "appName": "thesis-relay"})
            print("compose relay created")
        cid = compose["composeId"]
        api("POST", "compose.update", {"composeId": cid, "sourceType": "raw", "composeType": "docker-compose",
                                       "composeFile": compose_file(), "env": f"RELAY_TOKEN={token}"})
        domains = api("GET", f"domain.byComposeId?composeId={cid}") or []
        if not any(d["host"] == HOST for d in domains):
            api("POST", "domain.create", {"host": HOST, "port": 8080, "https": True, "certificateType": "letsencrypt",
                                          "composeId": cid, "serviceName": "relay", "domainType": "compose",
                                          "path": "/"})
            print("domain created")
        api("POST", "compose.deploy", {"composeId": cid, "title": "relay deploy"})
        print("deploy queued", cid)
        time.sleep(5)
        for _ in range(60):
            status = api("GET", f"compose.one?composeId={cid}")["composeStatus"]
            if status in ("done", "error"):
                break
            time.sleep(5)
        print("status", status)
        return 0 if status == "done" else 3
    finally:
        tunnel.terminate()


if __name__ == "__main__":
    sys.exit(main())
