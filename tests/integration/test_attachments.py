"""A-11 · Fotos adjuntas al ticket: tipo real, tamaño, disco aparte y permisos (CP-30)."""

from collections.abc import Callable
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.core.config import get_settings
from backend.core.errors import InvalidState
from backend.models import Attachment, Ticket, User
from backend.models.enums import ConfirmationAnswer, EventType, Role, TicketStatus
from backend.services import attachment_service, audit_service
from tests.helpers import (
    Actors,
    answer,
    assigned_ticket,
    count_rows,
    events_of,
    new_ticket,
    pending_confirmation_ticket,
)

Login = Callable[[User], TestClient]
MakeUser = Callable[..., User]

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\rIHDR" + b"\x00" * 64
JPEG = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00" + b"\x00" * 64
FORM = {
    "title": "Proyector sin imagen",
    "description": "El proyector enciende pero no muestra nada desde esta mañana.",
    "location": "Aula 201",
}


@pytest.fixture(autouse=True)
def storage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Cada prueba guarda las fotos en su propia carpeta temporal."""
    directory = tmp_path / "adjuntos"
    monkeypatch.setattr(get_settings(), "attachments_dir", directory)
    return directory


def _files(storage: Path) -> list[Path]:
    return sorted(storage.iterdir()) if storage.exists() else []


def _photo_url(ticket: Ticket, attachment: Attachment) -> str:
    return f"/tickets/{ticket.public_code}/fotos/{attachment.id}"


def _only_attachment(db: Session, ticket: Ticket) -> Attachment:
    return db.scalars(select(Attachment).where(Attachment.ticket_id == ticket.id)).one()


# --- CP-30: adjunto inválido rechazado ---


TOO_BIG = PNG + b"\x00" * (3 * 1024 * 1024)


@pytest.mark.parametrize(
    ("file_name", "content", "message"),
    [
        ("captura.png", b"esto es texto, no una imagen", "Solo se aceptan fotos JPG o PNG."),
        ("foto.jpg", b"MZ\x90\x00" + b"\x00" * 64, "Solo se aceptan fotos JPG o PNG."),
        ("vacia.png", b"", "El archivo está vacío."),
        ("enorme.png", TOO_BIG, "La foto pesa más de 3 MB."),
    ],
    ids=["texto_con_extension_png", "ejecutable_renombrado", "vacio", "mas_de_3_mb"],
)
def test_cp30_adjunto_invalido_rechazado(
    db: Session,
    actors: Actors,
    login: Login,
    storage: Path,
    file_name: str,
    content: bytes,
    message: str,
) -> None:
    """Se rechaza por el contenido real, no por la extensión, y no queda nada guardado."""
    before = count_rows(db)

    response = login(actors.requester).post(
        "/tickets/nuevo",
        data=FORM,
        files={"foto": (file_name, content, "image/png")},
        follow_redirects=False,
    )

    assert response.status_code == 422
    assert message in response.text
    assert count_rows(db) == before
    assert db.scalar(select(Attachment.id)) is None
    assert _files(storage) == []


def test_cp30_adjunto_invalido_desde_el_detalle(
    db: Session, actors: Actors, login: Login, storage: Path
) -> None:
    ticket = new_ticket(db, actors.requester)
    client = login(actors.requester)

    response = client.post(
        f"/tickets/{ticket.public_code}/fotos",
        files={"foto": ("nota.png", b"<script>alert(1)</script>", "image/png")},
    )

    assert response.status_code == 200
    assert "Foto: Solo se aceptan fotos JPG o PNG." in response.text
    assert db.scalar(select(Attachment.id)) is None
    assert _files(storage) == []


# --- Fotos válidas ---


def test_a11_foto_valida_al_registrar_queda_en_disco_y_bitacora(
    db: Session, actors: Actors, login: Login, storage: Path
) -> None:
    response = login(actors.requester).post(
        "/tickets/nuevo",
        data=FORM,
        files={"foto": ("C:\\Users\\elena\\Fotos\\proyector.png", PNG, "image/png")},
        follow_redirects=False,
    )

    assert response.status_code == 303
    ticket = db.scalars(select(Ticket).where(Ticket.title == FORM["title"])).one()
    attachment = _only_attachment(db, ticket)
    assert attachment.content_type == "image/png"
    assert attachment.size_bytes == len(PNG)
    # Se muestra el nombre sin carpetas; en el disco va con un nombre propio
    assert attachment.file_name == "proyector.png"
    assert attachment.storage_path != attachment.file_name
    assert [path.name for path in _files(storage)] == [attachment.storage_path]
    assert (storage / attachment.storage_path).read_bytes() == PNG

    [event] = events_of(db, ticket, EventType.ATTACHMENT_ADDED)
    assert event.actor_id == actors.requester.id
    # La bitácora no guarda el nombre del archivo, que puede tener datos personales
    assert event.safe_details_json == {
        "attachment_id": attachment.id,
        "content_type": "image/png",
        "size_bytes": len(PNG),
    }


def test_a11_tecnico_agrega_foto_y_el_solicitante_la_ve(
    db: Session, actors: Actors, login: Login
) -> None:
    ticket = assigned_ticket(db, actors)

    response = login(actors.technician).post(
        f"/tickets/{ticket.public_code}/fotos", files={"foto": ("router.jpg", JPEG, "image/jpeg")}
    )
    assert "Foto agregada al ticket." in response.text
    attachment = _only_attachment(db, ticket)
    assert attachment.author_id == actors.technician.id

    requester = login(actors.requester)
    detail = requester.get(f"/tickets/{ticket.public_code}")
    assert _photo_url(ticket, attachment) in detail.text
    assert "Foto adjunta" in detail.text

    photo = requester.get(_photo_url(ticket, attachment))
    assert photo.status_code == 200
    assert photo.content == JPEG
    assert photo.headers["content-type"] == "image/jpeg"
    assert photo.headers["x-content-type-options"] == "nosniff"
    assert photo.headers["cache-control"] == "private, no-store"


# --- Permisos ---


def test_a11_foto_ajena_403_y_access_denied(
    db: Session, actors: Actors, login: Login, make_user: MakeUser
) -> None:
    ticket = new_ticket(db, actors.requester)
    image = attachment_service.check_image("aula.png", PNG)
    attachment = attachment_service.add_attachment(db, ticket, actors.requester, image)
    stranger = make_user(Role.REQUESTER, full_name="Otro Alumno")

    response = login(stranger).get(_photo_url(ticket, attachment))

    assert response.status_code == 403
    assert PNG not in response.content
    [denied] = events_of(db, ticket, EventType.ACCESS_DENIED)
    assert denied.actor_id == stranger.id


def test_a11_foto_de_otro_ticket_da_404(db: Session, actors: Actors, login: Login) -> None:
    """Con un ticket propio no se puede pedir la foto de otro cambiando el número."""
    own = new_ticket(db, actors.requester)
    other = new_ticket(db, actors.requester, title="Otro problema distinto")
    image = attachment_service.check_image("aula.png", PNG)
    foreign = attachment_service.add_attachment(db, other, actors.requester, image)

    response = login(actors.requester).get(f"/tickets/{own.public_code}/fotos/{foreign.id}")

    assert response.status_code == 404


def test_a11_quien_no_ve_el_ticket_no_puede_subir(
    db: Session, actors: Actors, login: Login, make_user: MakeUser, storage: Path
) -> None:
    ticket = new_ticket(db, actors.requester)
    stranger = make_user(Role.REQUESTER, full_name="Otro Alumno")

    response = login(stranger).post(
        f"/tickets/{ticket.public_code}/fotos", files={"foto": ("x.png", PNG, "image/png")}
    )

    assert response.status_code == 403
    assert db.scalar(select(Attachment.id)) is None
    assert _files(storage) == []


# --- Reglas del servicio ---


def test_a11_ticket_cerrado_no_acepta_fotos(db: Session, actors: Actors) -> None:
    ticket = pending_confirmation_ticket(db, actors)
    answer(db, ticket, actors.requester, ConfirmationAnswer.YES)
    assert ticket.status == TicketStatus.CERRADO

    with pytest.raises(InvalidState):
        attachment_service.add_attachment(
            db, ticket, actors.requester, attachment_service.check_image("x.png", PNG)
        )


def test_a11_maximo_de_fotos_por_ticket(
    db: Session, actors: Actors, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(get_settings(), "attachments_per_ticket", 1)
    ticket = new_ticket(db, actors.requester)
    image = attachment_service.check_image("x.png", PNG)
    attachment_service.add_attachment(db, ticket, actors.requester, image)

    with pytest.raises(attachment_service.InvalidAttachment, match="máximo"):
        attachment_service.add_attachment(db, ticket, actors.requester, image)


def test_a11_si_la_base_falla_no_queda_archivo_huerfano(
    db: Session, actors: Actors, monkeypatch: pytest.MonkeyPatch, storage: Path
) -> None:
    ticket = new_ticket(db, actors.requester)

    def failing_event(*args: object, **kwargs: object) -> None:
        raise RuntimeError("la base no respondió")

    monkeypatch.setattr(audit_service, "record_event", failing_event)

    with pytest.raises(RuntimeError):
        attachment_service.add_attachment(
            db, ticket, actors.requester, attachment_service.check_image("x.png", PNG)
        )
    assert _files(storage) == []
    assert db.scalar(select(Attachment.id)) is None
