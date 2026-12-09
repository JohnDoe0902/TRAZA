"""Páginas web (Jinja2 + Bootstrap).

/login (con el botón de Google si está configurado, A-9), /tickets,
/tickets/nuevo, /tickets/{code} (detalle, bitácora, fotos y acciones),
/simulador.
"""

from typing import Annotated

from fastapi import APIRouter, File, Form, Request, UploadFile, status
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response
from pydantic import ValidationError

from backend.api.deps import CurrentUser, DbSession, OptionalUser
from backend.api.google_auth import OptionalGoogleLogin
from backend.api.page_helpers import (
    RECOVERABLE_ERRORS,
    after_login_path,
    flash,
    parse_enum,
    pop_flash,
    redirect,
    render_login,
    safe_return_path,
)
from backend.core.config import get_settings
from backend.core.errors import (
    BusinessRuleViolation,
    NotAuthenticated,
)
from backend.core.permissions import ensure_role, is_admin
from backend.core.security import SESSION_USER_KEY
from backend.core.templating import templates
from backend.models.enums import (
    Category,
    ConfirmationAnswer,
    ConfirmationSource,
    Impact,
    Priority,
    Role,
    TicketStatus,
    Urgency,
)
from backend.repositories import classification_repository, user_repository
from backend.schemas.errors import field_errors_es
from backend.schemas.ticket import ResolveIn, TicketCreate
from backend.services import (
    assignment_service,
    attachment_service,
    audit_service,
    auth_service,
    classification_service,
    confirmation_service,
    room_service,
    simulator_service,
    ticket_service,
)
from backend.services.confirmation_service import AnswerOutcome

router = APIRouter(include_in_schema=False)

OUTCOME_MESSAGES = {
    AnswerOutcome.CLOSED: ("success", "Gracias por confirmar. El ticket quedó cerrado."),
    AnswerOutcome.REOPENED: ("warning", "El ticket fue reabierto y se avisó al técnico."),
    AnswerOutcome.IGNORED: ("secondary", "La respuesta ya se había registrado; no hubo cambios."),
}


# --- Sesión --------------------------------------------------------------------------------


@router.get("/")
def home() -> RedirectResponse:
    return redirect("/tickets")


@router.get("/login", response_class=HTMLResponse)
def login_page(
    request: Request, user: OptionalUser, google: OptionalGoogleLogin, siguiente: str = ""
) -> Response:
    if user is not None:
        return redirect(after_login_path(siguiente))
    return render_login(
        request, next_path=after_login_path(siguiente), google_login=google is not None
    )


@router.post("/login", response_class=HTMLResponse)
def login_submit(
    request: Request,
    db: DbSession,
    google: OptionalGoogleLogin,
    email: Annotated[str, Form()] = "",
    password: Annotated[str, Form()] = "",
    siguiente: Annotated[str, Form()] = "",
) -> Response:
    next_path = after_login_path(siguiente)
    try:
        user = auth_service.authenticate(db, email.strip(), password)
    except NotAuthenticated as exc:
        return render_login(
            request,
            next_path=next_path,
            google_login=google is not None,
            email=email,
            error=exc.message,
            status_code=status.HTTP_401_UNAUTHORIZED,
        )
    request.session.clear()
    request.session[SESSION_USER_KEY] = user.id
    return redirect(next_path)


@router.post("/logout")
def logout(request: Request) -> RedirectResponse:
    request.session.clear()
    return redirect("/login")


# --- Tickets -------------------------------------------------------------------------------


@router.get("/tickets", response_class=HTMLResponse)
def tickets_page(
    request: Request,
    user: CurrentUser,
    db: DbSession,
    estado: str | None = None,
    prioridad: str | None = None,
    revision: str | None = None,
) -> Response:
    status_filter = parse_enum(TicketStatus, estado)
    priority_filter = parse_enum(Priority, prioridad)
    review_filter = True if revision == "1" else None
    tickets = ticket_service.list_tickets_for_user(
        db, user, status=status_filter, priority=priority_filter, review_required=review_filter
    )
    return templates.TemplateResponse(
        request,
        "tickets/list.html",
        {
            "user": user,
            "tickets": tickets,
            "status_filter": status_filter,
            "priority_filter": priority_filter,
            "review_filter": review_filter,
        },
    )


ROOM_NOT_FOUND = "No encontramos el aula de ese código QR. Escribe la ubicación a mano."


@router.get("/tickets/nuevo", response_class=HTMLResponse)
def new_ticket_page(
    request: Request, user: CurrentUser, db: DbSession, facultad: str = "", aula: str = ""
) -> Response:
    """Formulario de solicitud. Desde el QR de un aula llega con `facultad` y `aula` (A-10)."""
    ensure_role(user, Role.REQUESTER)
    room = room_service.find_for_qr(db, facultad, aula)
    context = {
        "user": user,
        "form": {"location": room.name} if room else {},
        "errors": {},
        "room": room,
        "room_warning": ROOM_NOT_FOUND if (facultad or aula) and room is None else None,
        **_photo_limits(),
    }
    return templates.TemplateResponse(request, "tickets/new.html", context)


def _photo_limits() -> dict[str, object]:
    return {
        "photo_types": attachment_service.ACCEPTED_TYPES,
        "photo_max_mb": attachment_service.max_megabytes(),
    }


def _read_upload(upload: UploadFile | None) -> tuple[str | None, bytes] | None:
    """Lo subido, sin leer más de un byte por encima del máximo. None si no se eligió archivo."""
    if upload is None or not upload.filename:
        return None
    return upload.filename, upload.file.read(get_settings().attachment_max_bytes + 1)


@router.post("/tickets/nuevo", response_class=HTMLResponse)
def new_ticket_submit(
    request: Request,
    user: CurrentUser,
    db: DbSession,
    title: Annotated[str, Form()] = "",
    description: Annotated[str, Form()] = "",
    location: Annotated[str, Form()] = "",
    facultad: Annotated[str, Form()] = "",
    aula: Annotated[str, Form()] = "",
    foto: Annotated[UploadFile | None, File()] = None,
) -> Response:
    ensure_role(user, Role.REQUESTER)
    # Si el aula se borró mientras se llenaba el formulario, se registra como sin QR
    room = room_service.find_for_qr(db, facultad, aula)
    form = {"title": title, "description": description, "location": location}
    errors: dict[str, str] = {}
    data: TicketCreate | None = None
    try:
        data = TicketCreate.model_validate(form)
    except ValidationError as exc:
        errors = field_errors_es(exc)
    # La foto se valida antes de registrar: una foto inválida no deja un ticket a medias
    image = None
    upload = _read_upload(foto)
    if upload is not None:
        try:
            image = attachment_service.check_image(*upload)
        except attachment_service.InvalidAttachment as exc:
            errors["foto"] = exc.message
    if data is None or errors:
        return templates.TemplateResponse(
            request,
            "tickets/new.html",
            {"user": user, "form": form, "errors": errors, "room": room, **_photo_limits()},
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )
    ticket = ticket_service.create_ticket(db, user, data, room=room)
    flash(request, "success", f"Registramos tu solicitud {ticket.public_code}.")
    if image is not None:
        try:
            attachment_service.add_attachment(db, ticket, user, image)
        except (*RECOVERABLE_ERRORS, OSError):
            flash(request, "warning", "Registramos tu solicitud, pero no pudimos guardar la foto.")
    return redirect(f"/tickets/{ticket.public_code}")


@router.get("/tickets/{code}", response_class=HTMLResponse)
def ticket_detail_page(request: Request, code: str, user: CurrentUser, db: DbSession) -> Response:
    ticket = ticket_service.get_ticket_for_user(db, user, code)
    events = audit_service.events_visible_to(db, user, ticket)
    actions = ticket_service.available_actions(ticket, user)
    user_ids = {e.actor_id for e in events if e.actor_id}
    user_ids |= {e.safe_details_json.get("technician_id") for e in events} - {None}
    return templates.TemplateResponse(
        request,
        "tickets/detail.html",
        {
            "user": user,
            "ticket": ticket,
            "events": events,
            "users": user_repository.get_many(db, user_ids),
            "actions": actions,
            "technicians": (
                user_repository.list_active_technicians(db, {ticket.unit_id})
                if actions.can_assign
                else []
            ),
            "classification": (
                classification_repository.latest_for_ticket(db, ticket.id)
                if is_admin(user)
                else None
            ),
            "attachments": attachment_service.list_for_ticket(db, ticket),
            "can_add_photo": ticket.status != TicketStatus.CERRADO,
            **_photo_limits(),
            "flash": pop_flash(request),
        },
    )


@router.post("/tickets/{code}/fotos")
def add_photo_submit(
    request: Request,
    code: str,
    user: CurrentUser,
    db: DbSession,
    foto: Annotated[UploadFile | None, File()] = None,
) -> RedirectResponse:
    """Agrega una foto a un ticket abierto (A-11). Puede hacerlo quien ve el ticket."""
    ticket = ticket_service.get_ticket_for_user(db, user, code)
    upload = _read_upload(foto)
    try:
        if upload is None:
            raise attachment_service.InvalidAttachment("Elige una foto para subir.")
        image = attachment_service.check_image(*upload)
        attachment_service.add_attachment(db, ticket, user, image)
        flash(request, "success", "Foto agregada al ticket.")
    except RECOVERABLE_ERRORS as exc:
        flash(request, "danger", f"Foto: {exc.message}")
    return redirect(f"/tickets/{code}")


@router.get("/tickets/{code}/fotos/{attachment_id}")
def photo_file(code: str, attachment_id: int, user: CurrentUser, db: DbSession) -> FileResponse:
    """La foto, solo para quien puede ver el ticket: si no, 403 y ACCESS_DENIED (A-11)."""
    ticket = ticket_service.get_ticket_for_user(db, user, code)
    attachment, path = attachment_service.file_of(db, ticket, attachment_id)
    extension = path.suffix
    return FileResponse(
        path,
        media_type=attachment.content_type,
        headers={
            # Se sirve con el tipo que se comprobó al subirla y sin que el navegador adivine
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
            "Content-Disposition": f'inline; filename="foto-{attachment.id}{extension}"',
        },
    )


@router.post("/tickets/{code}/clasificacion")
def classification_submit(
    request: Request,
    code: str,
    user: CurrentUser,
    db: DbSession,
    category: Annotated[Category, Form()],
    impact: Annotated[Impact, Form()],
    urgency: Annotated[Urgency, Form()],
    version: Annotated[int | None, Form()] = None,
) -> RedirectResponse:
    ticket = ticket_service.get_ticket_for_user(db, user, code)
    try:
        classification_service.validate_classification(
            db,
            ticket,
            user,
            category=category,
            impact=impact,
            urgency=urgency,
            expected_version=version,
        )
        flash(request, "success", "Clasificación validada. La prioridad se recalculó.")
    except RECOVERABLE_ERRORS as exc:
        flash(request, "danger", exc.message)
    return redirect(f"/tickets/{code}")


@router.post("/tickets/{code}/asignar")
def assign_submit(
    request: Request,
    code: str,
    user: CurrentUser,
    db: DbSession,
    technician_id: Annotated[int, Form()],
    reason: Annotated[str, Form()] = "",
    version: Annotated[int | None, Form()] = None,
    volver: Annotated[str, Form()] = "",
) -> RedirectResponse:
    ticket = ticket_service.get_ticket_for_user(db, user, code)
    try:
        assignment_service.assign_ticket(
            db, ticket, user, technician_id, reason=reason, expected_version=version
        )
        flash(request, "success", f"Técnico asignado en {ticket.public_code}.")
    except RECOVERABLE_ERRORS as exc:
        flash(request, "danger", f"{ticket.public_code}: {exc.message}")
    # Desde la bandeja se vuelve a la bandeja con los mismos filtros (A-4)
    return redirect(safe_return_path(volver, ("/admin",), f"/tickets/{code}"))


@router.post("/tickets/{code}/iniciar")
def start_submit(
    request: Request,
    code: str,
    user: CurrentUser,
    db: DbSession,
    version: Annotated[int | None, Form()] = None,
) -> RedirectResponse:
    ticket = ticket_service.get_ticket_for_user(db, user, code)
    try:
        ticket_service.start_work(db, ticket, user, expected_version=version)
        flash(request, "success", "Atención iniciada.")
    except RECOVERABLE_ERRORS as exc:
        flash(request, "danger", exc.message)
    return redirect(f"/tickets/{code}")


@router.post("/tickets/{code}/resolver")
def resolve_submit(
    request: Request,
    code: str,
    user: CurrentUser,
    db: DbSession,
    resolution_text: Annotated[str, Form()] = "",
    version: Annotated[int | None, Form()] = None,
) -> RedirectResponse:
    ticket = ticket_service.get_ticket_for_user(db, user, code)
    try:
        data = ResolveIn(resolution_text=resolution_text, version=version)
        ticket_service.propose_resolution(
            db, ticket, user, data.resolution_text, expected_version=data.version
        )
        flash(request, "success", "Solución registrada. Falta la confirmación del solicitante.")
    except ValidationError as exc:
        message = field_errors_es(exc).get("resolution_text", "Revisa el texto de la solución.")
        flash(request, "danger", f"Solución: {message}")
    except RECOVERABLE_ERRORS as exc:
        flash(request, "danger", exc.message)
    return redirect(f"/tickets/{code}")


@router.post("/tickets/{code}/cerrar")
def close_submit(
    request: Request,
    code: str,
    user: CurrentUser,
    db: DbSession,
    reason: Annotated[str, Form()] = "",
    version: Annotated[int | None, Form()] = None,
) -> RedirectResponse:
    """Cierre excepcional del admin (A-5, D-68)."""
    ticket = ticket_service.get_ticket_for_user(db, user, code)
    try:
        ticket_service.close_by_admin(db, ticket, user, reason, expected_version=version)
        flash(request, "success", "Ticket cerrado por el administrador.")
    except RECOVERABLE_ERRORS as exc:
        flash(request, "danger", exc.message)
    return redirect(f"/tickets/{code}")


@router.post("/tickets/{code}/confirmar")
def confirm_submit(
    request: Request,
    code: str,
    user: CurrentUser,
    db: DbSession,
    answer: Annotated[ConfirmationAnswer, Form()],
) -> RedirectResponse:
    ticket = ticket_service.get_ticket_for_user(db, user, code)
    outcome = confirmation_service.register_answer(
        db, ticket=ticket, responder=user, answer=answer, source=ConfirmationSource.WEB
    )
    flash(request, *OUTCOME_MESSAGES[outcome])
    return redirect(f"/tickets/{code}")


# --- Simulador de WhatsApp (sección 13.4) ----------------------------------------------------


@router.get("/simulador", response_class=HTMLResponse)
def simulator_page(
    request: Request, user: CurrentUser, db: DbSession, usuario: int | None = None
) -> Response:
    simulator_service.ensure_enabled()
    recipients = simulator_service.visible_recipients(db, user)
    selected = next((r for r in recipients if r.id == usuario), None)
    if selected is None and recipients:
        selected = recipients[0]
    if selected is not None:
        simulator_service.ensure_can_view_chat(user, selected)
    return templates.TemplateResponse(
        request,
        "simulator.html",
        {
            "user": user,
            "recipients": recipients,
            "selected": selected,
            "messages": simulator_service.chat_for(db, selected) if selected else [],
            "flash": pop_flash(request),
        },
    )


@router.post("/simulador/responder")
def simulator_answer(
    request: Request,
    user: CurrentUser,
    db: DbSession,
    notification_id: Annotated[int, Form()],
    answer: Annotated[ConfirmationAnswer, Form()],
) -> RedirectResponse:
    simulator_service.ensure_enabled()
    try:
        recipient, outcome = simulator_service.answer(db, user, notification_id, answer)
    except BusinessRuleViolation as exc:
        flash(request, "danger", exc.message)
        return redirect("/simulador")
    flash(request, *OUTCOME_MESSAGES[outcome])
    return redirect(f"/simulador?usuario={recipient.id}")
