"""Calendario de atención para los plazos (B-8 y CP-27).

Un plazo de 15 minutos creado un viernes a las 7 p.m. no puede vencer esa misma noche
si nadie atiende hasta el lunes. Con el horario hábil encendido los minutos solo corren
dentro del horario de atención y se saltan los fines de semana y los feriados.

Hay dos calendarios con la misma interfaz:
- AlwaysOpen cuenta las 24 horas. Es el de la demo y el de siempre.
- BusinessCalendar cuenta solo el horario hábil en la hora de Lima.

Hoy el horario sale del .env. Cuando existan las tablas business_hours y holidays
de la migración 0005 bastará con armar el BusinessCalendar de cada facultad desde la base.
"""

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Protocol
from zoneinfo import ZoneInfo

from backend.core.config import ConfigurationError, Settings, get_settings

# Tope de días a recorrer. Solo se alcanza si el horario no deja ningún día hábil
MAX_DAYS = 400


class Calendar(Protocol):
    def due_at(self, start: datetime, minutes: int) -> datetime:
        """Momento en que se cumplen esos minutos de atención contados desde start."""
        ...

    def latest_start(self, now: datetime, minutes: int) -> datetime:
        """Lo creado hasta este momento ya cumplió esos minutos de atención a la hora now."""
        ...


@dataclass(frozen=True)
class AlwaysOpen:
    def due_at(self, start: datetime, minutes: int) -> datetime:
        return start + timedelta(minutes=minutes)

    def latest_start(self, now: datetime, minutes: int) -> datetime:
        return now - timedelta(minutes=minutes)


@dataclass(frozen=True)
class BusinessCalendar:
    """Un horario por día igual para todos los días hábiles. Las fechas salen en UTC."""

    days: frozenset[int]
    opens: time
    closes: time
    holidays: frozenset[date]
    zone: ZoneInfo

    def __post_init__(self) -> None:
        if not self.days:
            raise ConfigurationError("El horario de atención no tiene ningún día hábil.")
        if self.opens >= self.closes:
            raise ConfigurationError("La hora de apertura debe ser antes que la de cierre.")

    def is_business_day(self, day: date) -> bool:
        return day.isoweekday() in self.days and day not in self.holidays

    def due_at(self, start: datetime, minutes: int) -> datetime:
        remaining = timedelta(minutes=minutes)
        cursor = start.astimezone(self.zone)
        day = cursor.date()
        for _ in range(MAX_DAYS):
            if self.is_business_day(day):
                opens, closes = self._window(day)
                begin = max(opens, cursor)
                if begin < closes:
                    if remaining <= closes - begin:
                        return (begin + remaining).astimezone(UTC)
                    remaining -= closes - begin
            day += timedelta(days=1)
        raise ConfigurationError("No se encontró un día hábil para calcular el plazo.")

    def latest_start(self, now: datetime, minutes: int) -> datetime:
        # El mismo recorrido de due_at pero hacia atrás desde now
        remaining = timedelta(minutes=minutes)
        cursor = now.astimezone(self.zone)
        day = cursor.date()
        for _ in range(MAX_DAYS):
            if self.is_business_day(day):
                opens, closes = self._window(day)
                end = min(closes, cursor)
                if end > opens:
                    if remaining <= end - opens:
                        return (end - remaining).astimezone(UTC)
                    remaining -= end - opens
            day -= timedelta(days=1)
        raise ConfigurationError("No se encontró un día hábil para calcular el plazo.")

    def _window(self, day: date) -> tuple[datetime, datetime]:
        return (
            datetime.combine(day, self.opens, tzinfo=self.zone),
            datetime.combine(day, self.closes, tzinfo=self.zone),
        )


def from_settings(settings: Settings) -> Calendar:
    if not settings.sla_business_hours:
        return AlwaysOpen()
    return BusinessCalendar(
        days=frozenset(settings.business_days),
        opens=settings.business_open,
        closes=settings.business_close,
        holidays=frozenset(settings.holidays),
        zone=ZoneInfo(settings.timezone),
    )


def current_calendar() -> Calendar:
    """El calendario que usan los plazos según el .env."""
    return from_settings(get_settings())
