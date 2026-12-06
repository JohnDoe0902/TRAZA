"""Calendario de atención para los plazos (CP-27).

Fechas de diciembre de 2026 en hora de Lima. El viernes 4 y el lunes 7 son hábiles.
El martes 8 y el miércoles 9 son feriados nacionales.
"""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError

from backend.core.config import PERU_HOLIDAYS_2026, ConfigurationError, Settings
from backend.services.calendar_service import AlwaysOpen, BusinessCalendar, from_settings

LIMA = ZoneInfo("America/Lima")
FERIADOS = frozenset({date(2026, 12, 8), date(2026, 12, 9)})


def lima(day: int, hour: int, minute: int = 0, month: int = 12) -> datetime:
    return datetime(2026, month, day, hour, minute, tzinfo=LIMA)


def fisi(holidays: frozenset[date] = FERIADOS) -> BusinessCalendar:
    """Lunes a viernes de 8 a.m. a 6 p.m."""
    return BusinessCalendar(
        days=frozenset({1, 2, 3, 4, 5}),
        opens=time(8, 0),
        closes=time(18, 0),
        holidays=holidays,
        zone=LIMA,
    )


def settings(**values: object) -> Settings:
    base = {"secret_key": "x" * 16, "database_url": "postgresql+psycopg://u:p@localhost/db"}
    return Settings(_env_file=None, **{**base, **values})  # type: ignore[arg-type]


# --- Plazo en horario hábil -------------------------------------------------------------------


def test_dentro_del_horario_suma_minutos_normales() -> None:
    assert fisi().due_at(lima(7, 10, 0), 15) == lima(7, 10, 15)


def test_cp27_viernes_de_noche_vence_el_lunes() -> None:
    assert fisi().due_at(lima(4, 19, 0), 15) == lima(7, 8, 15)


def test_cp27_salta_la_noche_y_los_feriados() -> None:
    # El lunes quedan 10 minutos. Martes y miércoles son feriado así que sigue el jueves
    assert fisi().due_at(lima(7, 17, 50), 15) == lima(10, 8, 5)


def test_antes_de_abrir_empieza_a_contar_a_la_apertura() -> None:
    assert fisi().due_at(lima(7, 6, 0), 30) == lima(7, 8, 30)


def test_sabado_empieza_a_contar_el_lunes() -> None:
    assert fisi().due_at(lima(5, 11, 0), 120) == lima(7, 10, 0)


def test_plazo_que_termina_justo_al_cierre() -> None:
    assert fisi().due_at(lima(7, 8, 0), 600) == lima(7, 18, 0)


def test_plazo_largo_ocupa_varios_dias() -> None:
    # 1440 minutos son 24 horas de atención. Con 10 horas por día son dos días y medio
    assert fisi().due_at(lima(30, 8, 0, month=11), 1440) == lima(2, 12, 0)


def test_el_resultado_sale_en_utc() -> None:
    due = fisi().due_at(lima(7, 10, 0), 15)

    assert due.tzinfo == UTC
    assert due == datetime(2026, 12, 7, 15, 15, tzinfo=UTC)


def test_sin_feriados_el_martes_es_habil() -> None:
    assert fisi(frozenset()).due_at(lima(7, 17, 50), 15) == lima(8, 8, 5)


# --- Corte para la consulta de vencidos -------------------------------------------------------


def test_corte_dentro_del_horario() -> None:
    assert fisi().latest_start(lima(7, 10, 15), 15) == lima(7, 10, 0)


def test_corte_el_lunes_temprano_retrocede_hasta_el_viernes() -> None:
    assert fisi().latest_start(lima(7, 8, 5), 15) == lima(4, 17, 50)


def test_corte_en_feriado_retrocede_al_ultimo_dia_habil() -> None:
    assert fisi().latest_start(lima(9, 12, 0), 30) == lima(7, 17, 30)


@pytest.mark.parametrize("minutes", [1, 15, 30, 120, 1440])
def test_corte_y_vencimiento_dicen_lo_mismo(minutes: int) -> None:
    """Vencido según due_at es lo mismo que creado antes del corte.

    Así la consulta de vencidos no deja ninguno afuera ni trae de más.
    """
    calendar = fisi()
    starts = [lima(3, 0, 0) + timedelta(minutes=37 * i) for i in range(500)]
    moments = [lima(4, 17, 55), lima(5, 12, 0), lima(7, 8, 1), lima(8, 9, 0), lima(10, 9, 30)]
    for now in moments:
        cutoff = calendar.latest_start(now, minutes)
        for start in starts:
            assert (calendar.due_at(start, minutes) <= now) == (start <= cutoff), (start, now)


# --- Siempre abierto --------------------------------------------------------------------------


def test_siempre_abierto_cuenta_las_24_horas() -> None:
    calendar = AlwaysOpen()

    assert calendar.due_at(lima(4, 19, 0), 15) == lima(4, 19, 15)
    assert calendar.latest_start(lima(4, 19, 15), 15) == lima(4, 19, 0)


# --- Configuración ----------------------------------------------------------------------------


def test_sin_dias_habiles_no_arranca() -> None:
    with pytest.raises(ConfigurationError):
        BusinessCalendar(frozenset(), time(8), time(18), frozenset(), LIMA)


def test_apertura_despues_del_cierre_no_arranca() -> None:
    with pytest.raises(ConfigurationError):
        BusinessCalendar(frozenset({1}), time(18), time(8), frozenset(), LIMA)


def test_por_defecto_el_plazo_corre_las_24_horas() -> None:
    assert isinstance(from_settings(settings()), AlwaysOpen)


def test_encendido_usa_el_horario_y_los_feriados_del_env() -> None:
    calendar = from_settings(
        settings(
            sla_business_hours=True,
            business_days="1,2,3,4,5,6",
            business_open="07:30",
            business_close="13:00",
            holidays="2026-12-07",
        )
    )

    assert isinstance(calendar, BusinessCalendar)
    assert calendar.days == frozenset({1, 2, 3, 4, 5, 6})
    assert calendar.opens == time(7, 30)
    assert calendar.holidays == frozenset({date(2026, 12, 7)})
    # Sábado 5 abre hasta la 1 p.m. y el lunes 7 es feriado en esta configuración
    assert calendar.due_at(lima(5, 12, 50), 15) == lima(8, 7, 35)


def test_por_defecto_trae_los_feriados_nacionales_2026() -> None:
    config = settings()

    assert len(PERU_HOLIDAYS_2026) == 16
    assert date(2026, 7, 28) in config.holidays
    assert date(2026, 12, 9) in config.holidays


def test_holidays_vacio_significa_sin_feriados() -> None:
    assert settings(holidays="").holidays == ()


@pytest.mark.parametrize(
    "values",
    [
        {"business_days": "0,1"},
        {"business_days": "1,8"},
        {"business_days": ""},
        {"business_open": "18:00", "business_close": "08:00"},
        {"holidays": "2026-13-01"},
    ],
)
def test_configuracion_invalida_se_rechaza(values: dict[str, str]) -> None:
    with pytest.raises(ValidationError):
        settings(**values)
