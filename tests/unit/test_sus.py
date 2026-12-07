"""El puntaje SUS del piloto sale bien: va directo al informe."""

import pytest

from scripts.piloto import sus


def test_sus_en_sus_extremos_y_en_el_centro() -> None:
    assert sus.score([5, 1] * 5) == 100
    assert sus.score([1, 5] * 5) == 0
    assert sus.score([3] * 10) == 50
    assert sus.score([4, 2, 4, 2, 4, 2, 4, 2, 4, 2]) == 75


@pytest.mark.parametrize("answers", [[3] * 9, [3] * 9 + [6], [0] * 10])
def test_sus_rechaza_respuestas_incompletas_o_fuera_de_escala(answers: list[int]) -> None:
    with pytest.raises(ValueError):
        sus.score(answers)


def test_sus_lee_el_csv_del_formulario() -> None:
    header = "Marca temporal," + ",".join(f"{n}. Pregunta" for n in range(1, 11)) + ",Comentario"
    row = "07/12/2026," + ",".join(["5", "1"] * 5) + ",todo bien"

    assert sus.scores([header, row]) == [100]
    with pytest.raises(ValueError):
        sus.scores(["Marca temporal,1. Pregunta", "x,3"])
