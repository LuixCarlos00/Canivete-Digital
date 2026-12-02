import pytest

from analisador.gui_previa import MARGEM_LINHA, segundo_para_x, x_para_segundo


def test_pontas_da_linha_do_tempo():
    assert segundo_para_x(0, 60, 400) == MARGEM_LINHA
    assert segundo_para_x(60, 60, 400) == 400 - MARGEM_LINHA


@pytest.mark.parametrize("segundo", [0, 12.5, 30, 59.9])
def test_ida_e_volta(segundo):
    assert x_para_segundo(segundo_para_x(segundo, 60, 500), 60, 500) == pytest.approx(segundo)


def test_fora_da_linha_fica_nas_pontas():
    assert segundo_para_x(-5, 60, 400) == MARGEM_LINHA
    assert segundo_para_x(999, 60, 400) == 400 - MARGEM_LINHA
    assert x_para_segundo(-50, 60, 400) == 0
    assert x_para_segundo(5000, 60, 400) == 60


def test_sem_duracao_ou_largura_minima_nao_quebra():
    assert segundo_para_x(10, 0, 400) == MARGEM_LINHA
    assert x_para_segundo(10, 60, 5) >= 0
