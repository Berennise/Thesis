# Feature: thesisdg.com mail on Mailu + contact forms through it

Mailboxes for thesisdg.com on the existing Mailu (Dokploy, mail.box-build.com), DNS in Cloudflare,
and the site's contact forms delivered through that internal mail instead of FormSubmit.

## Specs

- S1: "vamos a usar mail interno, tenemos un servidor con mailu y podemos crear ahi el mail de thesis" — add domain thesisdg.com (with DKIM) to Mailu and create mailboxes hola@thesisdg.com, contacto@thesisdg.com, no-reply@thesisdg.com; aliases postmaster@, abuse@, dmarc@ -> hola@thesisdg.com. Passwords generated server-side, never printed.
- S2: "tienes el cli de cloudflare para conectar el dominoio al mail" — Cloudflare DNS for thesisdg.com: MX 10 mail.box-build.com, SPF, DKIM, DMARC (same shape as ruleer.app).
- S3: "usar el formulario a favor usando ese servicioo de email interno" — every site form (contacto/, home form in assets/site.js, baza/) posts to the site's own endpoint and is delivered through Mailu, not FormSubmit.
- S4: Form answers arrive at "Casilla nueva + copia a su Gmail": contacto@thesisdg.com plus a copy to berennise.ramirez@gmail.com. Sender no-reply@thesisdg.com, Reply-To = the visitor's email. Recipients are fixed server-side, never taken from the request.
- S5: Public addresses: "Sí, cambiarla" — thesis.studiodg@gmail.com is replaced by hola@thesisdg.com everywhere on the site (baza/ stays Berenise's personal portfolio contact).
- S6: Repo: "Commit y push a main" on Berennise/Thesis.

## Tasks

- T1 (S1) Mailu domain + DKIM + mailboxes + aliases — route: inline over SSH — Risk: item 2 — DONE (domain, DKIM selector dkim, 3 mailboxes, 3 aliases; passwords in /root/thesis-secrets/mailu-thesis.env 600) — commit: n/a (server)
- T2 (S2) Cloudflare DNS records — route: inline via cf CLI — Risk: item 5 — DONE (MX, SPF, DKIM, DMARC p=quarantine rua dmarc@, A relay grey) — commit: n/a (Cloudflare)
- T3 (S3, S4) Mail relay service (relay/) deployed in Dokploy with HTTPS + bearer token, delivers via Mailu port 25 — Risk: items 2, 5 — DEPLOYED (Dokploy project Thesis, compose relay, token /root/thesis-secrets/relay-token 600; 10 unit tests; live mail delivered to contacto@ + Gmail 250) — commit: pending
- T4 (S3, S4) Worker route POST /api/contacto (validation, honeypot, rate limit, forwards to relay) — Risk: item 2 — DONE (13 node tests; verify PASS) — commit: see T7
- T5 (S3, S5) Site forms + public addresses — DONE (verify PASS; baza form submitted from a real browser) — commit: see T7
- T6 (S1-S5) Deploy Worker + live round trip (mail lands in contacto@ and Gmail copy) — DONE (Worker version 90de8551; /api/contacto 200 -> contacto@ Saved + Gmail 250; honeypot dropped; foreign Origin 403; src/relay/odd/tests 404) — commit: n/a
- T7 (S6) Commit and push to main — commit: pending

## Log

- L1 (user, 2026-12-20): "ok me ayudarias a crear ok mira para sumar cosas vamos a usar mail interno, tenemos un servidor con mailu y podemos crear ahi el mail de thesis y usar el formulario a favor usando ese servicioo de email interno, tienes una clave de ssh para entrasr al dockploy de el servidor y tienes el cli de cloudflare para conectar el dominoio al mail podriias hacderlo?"
- L2 (user decisions): mailboxes hola@, contacto@, no-reply@; form -> "Casilla nueva + copia a su Gmail"; public mail -> "Sí, cambiarla"; repo -> "Commit y push a main".
- L3 (evidence): Mailu TLS_FLAVOR=notls and Workers cannot use port 25, so the Worker cannot talk SMTP to Mailu safely; a relay inside Dokploy (dokploy-network, RELAYNETS allows 172.16/12) delivers on port 25 and is reached over HTTPS with a token.
- L4 (evidence): wrangler OAuth has only zone:read (no DNS write); cf CLI login used for DNS.
- L5 (evidence): compose inline configs cannot be used with read_only services; read_only dropped (user nobody, cap_drop ALL, no-new-privileges kept).
- L6 (evidence): relay live test 2026-12-20 20:41Z: contacto@thesisdg.com Saved via lmtp; gmail-smtp-in accepted 250.
- L7 (verify mxwbaedi-2-7fpy): PASS S3-S5, no blockers; advisories applied: stricter shared email regex (RED observed both suites), handler timeout 10s, comment fix, .gitignore. read_only advisory not applicable (see L5).
