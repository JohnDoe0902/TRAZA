"""Llena una base de carga con N tickets sintéticos repartidos en 90 días.

Uso: python scripts/carga/poblar.py 10000   (con DATABASE_URL apuntando a la base de carga)

Solo escribe en una base local cuyo nombre contenga "carga" y que ya tenga `seed`. Las
clasificaciones "de Gemini" que crea son inventadas para ejercitar las consultas: no miden nada.
"""

import sys

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine, make_url

from backend.core.config import get_settings

ACCOUNTS = 200

STATEMENTS = (
    "SELECT setseed(0.42)",
    # Cuentas de solicitante con la misma contraseña del seed
    """
    INSERT INTO users (full_name, email, password_hash, role, unit_id)
    SELECT 'Carga ' || n, 'carga' || n || '@traza.test', u.password_hash, 'REQUESTER', u.unit_id
    FROM generate_series(1, :accounts) n, users u
    WHERE u.email = 'solicitante1@traza.test'
    ON CONFLICT (email) DO NOTHING
    """,
    """
    CREATE TEMP TABLE nuevos ON COMMIT DROP AS
    SELECT n,
           now() - random() * interval '90 days' AS creado,
           random() AS r_estado,
           random() AS r_prioridad,
           floor(random() * 6)::int + 1 AS categoria,
           random() AS r_clasificador
    FROM generate_series(1, greatest(:total - (SELECT count(*) FROM tickets), 0)) n
    """,
    """
    INSERT INTO tickets (public_code, requester_id, unit_id, title, description, location,
        category, impact, urgency, priority, status, assigned_technician_id, resolution_text,
        reopen_count, created_at, updated_at, first_response_at, closed_at, sla_breached_at,
        escalated_at)
    SELECT 'TRZ-' || lpad(c.code::text, greatest(4, length(c.code::text)), '0'),
        (SELECT id FROM users WHERE email = 'carga' || (n.n % :accounts + 1) || '@traza.test'),
        (SELECT id FROM units WHERE code = 'FISI'),
        'Solicitud de carga ' || n.n,
        'Solicitud sintética para medir el rendimiento, no atender.',
        'Laboratorio ' || (n.n % 8 + 1),
        (ARRAY['REDES','HARDWARE','SOFTWARE','ACCESOS','SEGURIDAD','OTROS'])[n.categoria],
        'INDIVIDUAL', 'MEDIA', p.priority, s.status,
        CASE WHEN s.status <> 'PENDIENTE' THEN
            (SELECT id FROM users WHERE email = 'tecnico' || (n.n % 2 + 1) || '@traza.test') END,
        CASE WHEN s.status IN ('CERRADO', 'PENDIENTE_CONFIRMACION') THEN 'Resuelto.' END,
        CASE WHEN s.status = 'REABIERTO' THEN 1 ELSE 0 END,
        n.creado, n.creado,
        CASE WHEN s.status NOT IN ('PENDIENTE', 'ASIGNADO') THEN n.creado + interval '2 hours' END,
        CASE WHEN s.status = 'CERRADO' THEN least(n.creado + interval '2 days', now()) END,
        CASE WHEN n.n % 9 = 0 THEN n.creado + interval '1 day' END,
        CASE WHEN n.n % 50 = 0 THEN n.creado + interval '3 days' END
    FROM nuevos n
    CROSS JOIN LATERAL (SELECT nextval('ticket_code_seq') + 0 * n.n AS code) c
    CROSS JOIN LATERAL (SELECT CASE
            WHEN n.r_estado < 0.60 THEN 'CERRADO'
            WHEN n.r_estado < 0.75 THEN 'ASIGNADO'
            WHEN n.r_estado < 0.83 THEN 'EN_PROCESO'
            WHEN n.r_estado < 0.90 THEN 'PENDIENTE_CONFIRMACION'
            WHEN n.r_estado < 0.95 THEN 'PENDIENTE'
            ELSE 'REABIERTO' END AS status) s
    CROSS JOIN LATERAL (SELECT CASE
            WHEN n.r_prioridad < 0.20 THEN 'BAJA'
            WHEN n.r_prioridad < 0.70 THEN 'MEDIA'
            WHEN n.r_prioridad < 0.93 THEN 'ALTA'
            ELSE 'CRITICA' END AS priority) p
    """,
    """
    CREATE TEMP TABLE cargados ON COMMIT DROP AS
    SELECT t.id, t.created_at, t.status, t.category, t.priority, t.requester_id,
           t.assigned_technician_id AS tecnico, n.r_clasificador AS r
    FROM nuevos n JOIN tickets t ON t.title = 'Solicitud de carga ' || n.n
    """,
    """
    INSERT INTO classifications (ticket_id, provider, category_suggested, impact_suggested,
        urgency_suggested, priority_computed, review_required, rules_version, created_at)
    SELECT id, CASE WHEN r < 0.85 THEN 'gemini' ELSE 'rules' END, category, 'INDIVIDUAL',
        'MEDIA', priority, false, 'carga', created_at
    FROM cargados
    """,
    """
    INSERT INTO assignments (ticket_id, technician_id, reason, assigned_at, created_at)
    SELECT id, tecnico, 'Carga', created_at, created_at FROM cargados WHERE tecnico IS NOT NULL
    """,
    """
    INSERT INTO ticket_events (ticket_id, event_type, actor_type, safe_details_json,
        correlation_id, created_at)
    SELECT c.id, e.tipo, 'SYSTEM', e.detalle, gen_random_uuid(), c.created_at + e.despues
    FROM cargados c
    CROSS JOIN LATERAL (VALUES
        (true, 'TICKET_CREATED', '{}'::jsonb, interval '0'),
        (true, 'TICKET_CLASSIFIED', jsonb_build_object('category', c.category,
                'impact', 'INDIVIDUAL', 'urgency', 'MEDIA', 'priority', c.priority,
                'provider', CASE WHEN c.r < 0.85 THEN 'gemini' ELSE 'rules' END)
            || CASE WHEN c.r < 0.85 THEN jsonb_build_object('ai', jsonb_build_object(
                'provider', 'gemini', 'model', 'sintetico-carga', 'ok', true,
                'latency_ms', 300 + (c.id % 900), 'requests', 1, 'input_tokens', 400,
                'output_tokens', 60, 'total_tokens', 460))
            ELSE '{}'::jsonb END, interval '5 seconds'),
        (c.r >= 0.85, 'CLASSIFICATION_FALLBACK',
            '{"reason": "timeout", "failed_provider": "gemini"}'::jsonb, interval '5 seconds'),
        (c.tecnico IS NOT NULL, 'TICKET_ASSIGNED', '{}'::jsonb, interval '10 seconds'),
        (c.status IN ('CERRADO', 'PENDIENTE_CONFIRMACION', 'REABIERTO'),
            'CONFIRMATION_REQUESTED', '{}'::jsonb, interval '3 hours'),
        (c.status = 'CERRADO', 'CONFIRMATION_ACCEPTED', '{}'::jsonb, interval '4 hours')
    ) AS e(aplica, tipo, detalle, despues)
    WHERE e.aplica
    """,
    """
    INSERT INTO notifications (ticket_id, channel, recipient_user_id, message_type, body,
        status, idempotency_key, created_at)
    SELECT id, 'SIMULATED', requester_id, 'A1', 'Aviso de carga.',
        CASE WHEN id % 100 = 0 THEN 'FAILED' ELSE 'SIMULATED' END, 'carga:' || id, created_at
    FROM cargados
    """,
)


def ensure_load_database(database_url: str) -> None:
    url = make_url(database_url)
    if url.host not in ("localhost", "127.0.0.1") or "carga" not in (url.database or ""):
        sys.exit("Solo se puebla una base local cuyo nombre contenga 'carga'.")


def populate(engine: Engine, total: int) -> int:
    with engine.begin() as connection:
        for statement in STATEMENTS:
            connection.execute(text(statement), {"total": total, "accounts": ACCOUNTS})
    with engine.connect() as connection:
        connection.exec_driver_sql("ANALYZE")
        connection.commit()
        return connection.execute(text("SELECT count(*) FROM tickets")).scalar_one()


def main() -> None:
    if len(sys.argv) != 2 or not sys.argv[1].isdigit():
        sys.exit("Uso: python scripts/carga/poblar.py CANTIDAD")
    database_url = get_settings().database_url
    ensure_load_database(database_url)
    print("Tickets en la base:", populate(create_engine(database_url), int(sys.argv[1])))


if __name__ == "__main__":
    main()
