"""Prueba de carga de TRAZA con usuarios simulados (E3, 11/12). Cómo correrla: README.md.

Crea tickets de verdad: úsala contra una base aparte y con CLASSIFIER_PROVIDER=rules, para no
ensuciar la demo ni gastar la cuota de Gemini. Necesita la base con `seed --demo` y la contraseña
del seed en la variable CARGA_PASSWORD.
"""

import os
import random

from locust import HttpUser, between, task

PASSWORD = os.environ.get("CARGA_PASSWORD", "")
# Con la base de poblar.py hay muchas cuentas y cada una ve pocos tickets, como en la realidad
ACCOUNTS = int(os.environ.get("CARGA_CUENTAS", "0"))


class SignedIn(HttpUser):
    abstract = True
    # Lo que tarda una persona entre un clic y otro
    wait_time = between(1, 5)
    emails: tuple[str, ...] = ()

    def on_start(self) -> None:
        self.codes: list[str] = []
        credentials = {"email": random.choice(self.emails), "password": PASSWORD}
        self.client.post("/api/auth/login", json=credentials).raise_for_status()
        self.load_codes()

    def load_codes(self) -> None:
        response = self.client.get("/api/tickets")
        if response.ok:
            self.codes = [ticket["public_code"] for ticket in response.json()]

    def open_ticket(self) -> None:
        if self.codes:
            self.client.get(f"/tickets/{random.choice(self.codes)}", name="/tickets/[code]")


class Requester(SignedIn):
    weight = 8
    emails = tuple(f"carga{n}@traza.test" for n in range(1, ACCOUNTS + 1)) or tuple(
        f"solicitante{n}@traza.test" for n in (1, 2, 3)
    )

    @task(6)
    def my_tickets(self) -> None:
        self.client.get("/tickets")

    @task(4)
    def detail(self) -> None:
        self.open_ticket()

    @task(1)
    def new_ticket(self) -> None:
        response = self.client.post(
            "/api/tickets",
            json={
                "title": "Prueba de carga: sin internet",
                "description": "Solicitud creada por la prueba de carga, no atender.",
                "location": "Laboratorio de cómputo 3",
            },
        )
        if response.ok:
            self.codes.append(response.json()["public_code"])


class Technician(SignedIn):
    weight = 1
    emails = ("tecnico1@traza.test", "tecnico2@traza.test")

    @task(3)
    def assigned(self) -> None:
        self.client.get("/tickets")

    @task(2)
    def detail(self) -> None:
        self.open_ticket()


class Admin(SignedIn):
    weight = 1
    emails = ("admin@traza.test",)

    def load_codes(self) -> None:
        """El administrador no abre tickets en esta prueba: no pide la lista completa."""

    @task(2)
    def inbox(self) -> None:
        self.client.get("/admin")

    @task(1)
    def monitoring(self) -> None:
        self.client.get("/monitoreo")
