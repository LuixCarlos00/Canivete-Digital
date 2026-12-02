import string
from datetime import datetime

import pytest
from PIL import Image

from analisador.utilitarios import (
    SIMBOLOS,
    TAMANHO_MAXIMO_QR,
    ErroUtilitario,
    contar_texto,
    gerar_qrcode,
    gerar_senha,
    nome_arquivo_qrcode,
    remover_quebras_de_linha,
)


def test_gerar_qrcode_cria_png_legivel(tmp_path):
    destino = gerar_qrcode("https://exemplo.com", str(tmp_path / "sub" / "qr.png"))
    with Image.open(destino) as imagem:
        assert imagem.format == "PNG" and imagem.width == imagem.height > 100


@pytest.mark.parametrize("texto", ["", "   ", None, "x" * (TAMANHO_MAXIMO_QR + 1)])
def test_gerar_qrcode_rejeita(tmp_path, texto):
    with pytest.raises(ErroUtilitario):
        gerar_qrcode(texto, str(tmp_path / "qr.png"))


def test_nome_arquivo_qrcode():
    agora = datetime(2026, 12, 2, 10, 30, 0)
    assert nome_arquivo_qrcode("https://www.exemplo.com/a?b", agora) == "QR exemplo.com_a_b_2026-12-02_10-30-00.png"
    assert nome_arquivo_qrcode("///", agora).startswith("QR qrcode_")


def test_contar_texto():
    e = contar_texto("Olá mundo\nsegunda linha\n\nnovo parágrafo")
    assert (e.palavras, e.linhas, e.paragrafos) == (6, 4, 2)
    assert e.caracteres == len("Olá mundo\nsegunda linha\n\nnovo parágrafo")
    assert e.caracteres_sem_espacos == len("Olámundosegundalinhanovoparágrafo")


def test_contar_texto_vazio():
    e = contar_texto("")
    assert (e.caracteres, e.palavras, e.linhas, e.paragrafos) == (0, 0, 0, 0)


def test_remover_quebras_mantendo_paragrafos():
    texto = "Linha um\nquebrada  no meio\r\n\r\nOutro compu-\ntador"
    assert remover_quebras_de_linha(texto) == "Linha um quebrada no meio\n\nOutro computador"


def test_remover_quebras_tudo_numa_linha():
    assert remover_quebras_de_linha("a\nb\n\nc", manter_paragrafos=False) == "a b c"
    assert remover_quebras_de_linha("") == ""


def test_gerar_senha_tem_todos_os_grupos():
    for _ in range(50):
        senha = gerar_senha(8)
        assert len(senha) == 8
        assert any(c in string.ascii_lowercase for c in senha)
        assert any(c in string.ascii_uppercase for c in senha)
        assert any(c in string.digits for c in senha)
        assert any(c in SIMBOLOS for c in senha)


def test_gerar_senha_so_numeros():
    assert gerar_senha(12, minusculas=False, maiusculas=False, simbolos=False).isdigit()


def test_gerar_senha_nao_repete():
    assert len({gerar_senha(16) for _ in range(20)}) == 20


@pytest.mark.parametrize("kwargs", [
    {"tamanho": 3}, {"tamanho": 129}, {"tamanho": "16"},
    {"minusculas": False, "maiusculas": False, "numeros": False, "simbolos": False}])
def test_gerar_senha_invalida(kwargs):
    with pytest.raises(ErroUtilitario):
        gerar_senha(**kwargs)


def test_qrcode_texto_acentuado_longo_vira_erro_amigavel(tmp_path):
    with pytest.raises(ErroUtilitario):
        gerar_qrcode("ã" * 1500, str(tmp_path / "qr.png"))  # 1500 letras, 3000 bytes
