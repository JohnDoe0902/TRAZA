"""Control de acceso autenticado contra una copia LOCAL de TRAZA (complemento del escaneo ZAP).

Inicia sesión con las cuentas de `seed --demo` (FISI y FCF) y comprueba, petición por petición,
qué ve cada rol: tickets propios y ajenos, otra facultad, fotos, exportaciones CSV, reglas,
CSRF, sesión tras salir y validación de entradas. Escribe una tabla en Markdown.

Solo acepta localhost: no se usa contra el servidor compartido. Crea un ticket y sube una foto,
así que debe correr sobre una base desechable (ver docs/evidencias/zap/autenticado.md).

    set TRAZA_PRUEBA_PASSWORD=<la SEED_PASSWORD de esa base>
    python scripts/zap/control_acceso.py --base http://localhost:8010 --salida informe.md
"""

import argparse
import os
import re
import sys
from dataclasses import dataclass
from urllib.parse import urlparse

import httpx2 as httpx

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00"
    b"\x1f\x15\xc4\x89\x00\x00\x00\rIDATx\x9cc\xf8\x0f\x00\x00\x01\x01\x00\x05\x18\xd8N\x00\x00"
    b"\x00\x00IEND\xaeB`\x82"
)
XSS = '<script>alert("traza")</script>'
FORMULA = "=cmd|' /C calc'!A0"
COOKIE = "traza_session"


@dataclass
class Check:
    area: str
    who: str
    what: str
    expected: str
    got: str

    @property
    def ok(self) -> bool:
        return self.got in self.expected.split("|")


class Session:
    def __init__(self, base: str, email: str | None, password: str) -> None:
        self.http = httpx.Client(base_url=base, follow_redirects=False, timeout=20)
        self.email = email
        if email is not None:
            response = self.http.post("/login", data={"email": email, "password": password})
            if response.status_code != 303:
                sys.exit(f"No se pudo iniciar sesión con {email}: {response.status_code}")

    def status(self, path: str) -> str:
        return str(self.http.get(path).status_code)

    def codes(self) -> list[str]:
        return [ticket["public_code"] for ticket in self.http.get("/api/tickets").json()]


def first_photo(session: Session, code: str) -> str:
    found = re.search(rf"/tickets/{code}/fotos/(\d+)", session.http.get(f"/tickets/{code}").text)
    if not found:
        sys.exit(f"No se encontró la foto de {code}")
    return f"/tickets/{code}/fotos/{found.group(1)}"


def run(base: str, password: str) -> list[Check]:
    checks: list[Check] = []

    def add(area: str, who: Session, what: str, expected: str, got: str) -> None:
        checks.append(Check(area, who.email or "anónimo", what, expected, got))

    requester = Session(base, "solicitante1@traza.test", password)
    other = Session(base, "solicitante2@traza.test", password)
    technician = Session(base, "tecnico1@traza.test", password)
    admin = Session(base, "admin@traza.test", password)
    fcf_admin = Session(base, "admin.fcf@traza.test", password)
    fcf_requester = Session(base, "solicitante.fcf@traza.test", password)
    superadmin = Session(base, "superadmin@traza.test", password)
    anonymous = Session(base, None, password)

    # Datos: un ticket nuevo con XSS en el título y una foto, y un ticket de la FCF
    created = requester.http.post(
        "/api/tickets",
        json={"title": XSS, "description": "Prueba de seguridad local.", "location": "Lab 1"},
    )
    own = created.json()["public_code"]
    requester.http.post(
        "/api/tickets",
        json={"title": FORMULA, "description": "Prueba de CSV.", "location": "Lab 1"},
    )
    requester.http.post(f"/tickets/{own}/fotos", files={"foto": ("a.png", PNG, "image/png")})
    photo = first_photo(requester, own)
    fcf_code = fcf_requester.codes()[0]
    assigned = technician.codes()[0]
    foreign = next(c for c in admin.codes() if c not in technician.codes() and c != own)

    # Tickets y objetos (regla 8)
    add("Objetos", requester, "su ticket", "200", requester.status(f"/api/tickets/{own}"))
    add("Objetos", other, "ticket de otro solicitante", "403", other.status(f"/api/tickets/{own}"))
    add("Objetos", other, "su bitácora", "403", other.status(f"/api/tickets/{own}/events"))
    add("Objetos", technician, "ticket asignado", "200", technician.status(f"/tickets/{assigned}"))
    add(
        "Objetos", technician, "ticket no asignado", "403", technician.status(f"/tickets/{foreign}")
    )
    add("Objetos", anonymous, "API de tickets", "401", anonymous.status("/api/tickets"))
    add("Objetos", anonymous, "página de tickets", "303", anonymous.status("/tickets"))

    # Fotos adjuntas (A-11)
    add("Fotos", requester, "su foto", "200", requester.status(photo))
    add("Fotos", other, "foto de otro", "403", other.status(photo))
    add("Fotos", fcf_admin, "foto de la FISI", "403", fcf_admin.status(photo))
    add("Fotos", anonymous, "foto sin sesión", "401|303", anonymous.status(photo))
    headers = requester.http.get(photo).headers
    add(
        "Fotos",
        requester,
        "nosniff y no-store",
        "sí",
        _yes(
            headers.get("x-content-type-options") == "nosniff"
            and "no-store" in headers.get("cache-control", "")
        ),
    )

    # Facultades (A-8, C-7, C-10)
    add("Facultad", admin, "ticket de la FCF", "403", admin.status(f"/api/tickets/{fcf_code}"))
    add("Facultad", fcf_admin, "ticket de la FISI", "403", fcf_admin.status(f"/tickets/{own}"))
    fcf_id = _unit_id(superadmin, "FCF")
    add(
        "Facultad",
        admin,
        "reglas de la FCF",
        "403",
        admin.status(f"/admin/reglas?facultad={fcf_id}"),
    )
    add(
        "Facultad",
        admin,
        "panel de la FCF",
        "403",
        admin.status(f"/api/dashboard/metrics?facultad={fcf_id}"),
    )
    add(
        "Facultad",
        admin,
        "CSV del panel de la FCF",
        "403",
        admin.status(f"/monitoreo/exportar.csv?facultad={fcf_id}"),
    )
    inbox = admin.http.get("/admin/exportar.csv")
    add("CSV", admin, "bandeja exportada", "200", str(inbox.status_code))
    add("CSV", admin, "sin tickets de la FCF", "sí", _yes(fcf_code not in inbox.text))
    add("CSV", admin, "fórmula neutralizada", "sí", _yes(f"'{FORMULA}" in inbox.text))
    add(
        "Facultad",
        superadmin,
        "ticket de la FCF",
        "200",
        superadmin.status(f"/api/tickets/{fcf_code}"),
    )

    # Funciones de rol
    for path in ("/admin", "/admin/reglas", "/monitoreo", "/admin/exportar.csv", "/superadmin"):
        add("Rol", requester, path, "403", requester.status(path))
    for path in ("/admin", "/admin/reglas", "/monitoreo/exportar.csv"):
        add("Rol", technician, path, "403", technician.status(path))
    add("Rol", admin, "/superadmin", "403", admin.status("/superadmin"))

    # CSRF (D-106) en /admin/reglas: sin token o con uno inventado no guarda
    page = admin.http.get("/admin/reglas").text
    form = dict(re.findall(r'name="([^"]+)" value="([^"]*)"', page))
    form.pop("csrf_token", None)
    add(
        "CSRF",
        admin,
        "reglas sin token",
        "403",
        str(admin.http.post("/admin/reglas", data=form).status_code),
    )
    form["csrf_token"] = "inventado"
    add(
        "CSRF",
        admin,
        "reglas con token falso",
        "403",
        str(admin.http.post("/admin/reglas", data=form).status_code),
    )

    # Entradas
    escaped = requester.http.get(f"/tickets/{own}").text
    add(
        "Entradas",
        requester,
        "XSS en el título se escapa",
        "sí",
        _yes(XSS not in escaped and "&lt;script&gt;" in escaped),
    )
    empty = requester.http.post(
        "/api/tickets", json={"title": "", "description": "", "location": ""}
    )
    add("Entradas", requester, "ticket vacío", "422", str(empty.status_code))
    fake = requester.http.post(
        f"/tickets/{own}/fotos", files={"foto": ("a.png", b"<svg/>", "image/png")}
    )
    after = requester.http.get(f"/tickets/{own}").text
    add(
        "Entradas",
        requester,
        "SVG disfrazado de PNG",
        "rechazado",
        "rechazado" if fake.status_code == 303 and "Foto:" in after else "aceptado",
    )
    add(
        "Entradas",
        requester,
        "código de ticket inexistente",
        "404",
        requester.status("/api/tickets/TRZ-9999"),
    )

    # Sesión
    login = httpx.Client(base_url=base).post(
        "/login", data={"email": "tecnico2@traza.test", "password": password}
    )
    flags = login.headers.get("set-cookie", "").lower()
    add(
        "Sesión",
        anonymous,
        "cookie HttpOnly y SameSite=Lax",
        "sí",
        _yes("httponly" in flags and "samesite=lax" in flags),
    )
    requester.http.post("/logout")
    add("Sesión", requester, "después de salir", "401", requester.status("/api/tickets"))
    # La cookie firmada guarda la sesión entera: una copia hecha antes de salir sigue valiendo
    # hasta que vence (SESSION_MAX_AGE_SECONDS). Se informa, no se oculta
    copied = superadmin.http.cookies.get(COOKIE) or ""
    superadmin.http.post("/logout")
    replay = httpx.Client(base_url=base, cookies={COOKIE: copied})
    add(
        "Sesión",
        superadmin,
        "cookie copiada antes de salir",
        "200|401",
        str(replay.get("/api/tickets").status_code),
    )
    return checks


def _unit_id(superadmin: Session, code: str) -> str:
    page = superadmin.http.get("/monitoreo").text
    found = re.search(rf'<option value="(\d+)"[^>]*>[^<]*{code}', page)
    if not found:
        sys.exit(f"No se encontró la facultad {code} en el selector")
    return found.group(1)


def _yes(value: bool) -> str:
    return "sí" if value else "no"


def report(checks: list[Check]) -> str:
    passed = sum(check.ok for check in checks)
    lines = [
        f"**{passed} de {len(checks)} comprobaciones como se esperaba.**",
        "",
        "| Área | Usuario | Comprobación | Esperado | Obtenido | |",
        "|---|---|---|---|---|---|",
    ]
    for c in checks:
        lines.append(
            f"| {c.area} | {c.who} | {c.what} | {c.expected} | {c.got} | {'✔' if c.ok else '✘'} |"
        )
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base", default="http://localhost:8010")
    parser.add_argument("--salida")
    args = parser.parse_args()
    if urlparse(args.base).hostname not in LOCAL_HOSTS:
        print("Solo contra una copia local: no se prueba el servidor compartido.")
        return 2
    password = os.environ.get("TRAZA_PRUEBA_PASSWORD")
    if not password:
        print("Falta TRAZA_PRUEBA_PASSWORD (la SEED_PASSWORD de la base local).")
        return 2
    checks = run(args.base, password)
    text = report(checks)
    if args.salida:
        with open(args.salida, "w", encoding="utf-8") as file:
            file.write(text)
    print(text)
    return 0 if all(check.ok for check in checks) else 1


if __name__ == "__main__":
    sys.exit(main())
