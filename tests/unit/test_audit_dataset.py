"""C-8: auditoría del dataset sin llamar a ninguna API."""

import csv
from pathlib import Path

from backend.integrations.base import TicketText
from backend.models.enums import Category, Impact, Urgency
from ml import audit_dataset, evaluate

ROOT = Path(__file__).parents[2]


def make_row(title: str, description: str, category: Category, impact: Impact) -> evaluate.Row:
    return evaluate.Row(
        TicketText(title, description), evaluate.make_labels(category, impact, Urgency.MEDIA)
    )


def test_c8_el_dataset_no_tiene_duplicados_ni_filtra_ejemplos_ni_textos_del_seed() -> None:
    rows = evaluate.load_rows(ROOT / evaluate.DATASET)
    examples = evaluate.load_rows(ROOT / evaluate.EXAMPLES)

    result = audit_dataset.audit(rows, examples)

    assert result["rows"] == 200
    assert result["exact_duplicates"] == []
    assert result["near_duplicates"] == []
    assert result["example_leaks"] == []
    assert result["seed_leaks"] == []
    assert result["personal_data"] == []


def test_c8_detecta_casi_duplicados_y_filtraciones() -> None:
    a = make_row(
        "Sin internet", "El laboratorio no tiene internet hoy", Category.REDES, Impact.AREA
    )
    b = make_row(
        "Sin internet", "El laboratorio no tiene internet ahora", Category.REDES, Impact.AREA
    )

    result = audit_dataset.audit([a, b], [a])

    assert result["same_title"] == [(0, 1)]
    assert len(result["near_duplicates"]) == 1
    assert len(result["example_leaks"]) == 2


def test_c8_marca_la_ambiguedad_de_trz_0004_sin_cambiar_la_etiqueta() -> None:
    row = make_row(
        "Oficina sin sistema",
        "Nadie de la oficina puede iniciar sesión en el sistema contable.",
        Category.ACCESOS,
        Impact.EQUIPO,
    )

    flags = audit_dataset.label_flags(row)

    assert any("TRZ-0004" in flag for flag in flags)
    assert row.labels["category"] == "ACCESOS"


def test_c8_la_lista_de_revision_deja_la_decision_al_equipo(tmp_path: Path) -> None:
    out = tmp_path / "revision.csv"
    args = ["--revision", str(out), "--salida", str(tmp_path / "a.md")]

    assert audit_dataset.main([*args, "--gemini", str(tmp_path / "no-existe.jsonl")]) == 0

    with out.open(encoding="utf-8") as file:
        reviewed = list(csv.DictReader(file))
    assert reviewed
    assert all(r["motivos"] and not r["decision_equipo"] for r in reviewed)
