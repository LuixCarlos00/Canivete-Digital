import os

import pymupdf
import pytest
from PIL import Image, ImageDraw, ImageFont

from analisador import ocr
from analisador.ferramentas_pdf import ConversaoCancelada, ErroDocumento

# OCR real só onde já existe o arquivo do português (o teste não depende de internet).
TESSDATA = os.environ.get("CANIVETE_TESSDATA") or os.environ.get("TESSDATA_PREFIX") or ""
tem_idioma = pytest.mark.skipif(not os.path.exists(os.path.join(TESSDATA, "por.traineddata")),
                                reason="defina CANIVETE_TESSDATA com por.traineddata para o OCR real")


def test_baixa_o_idioma_so_uma_vez(tmp_path, monkeypatch):
    monkeypatch.delenv("TESSDATA_PREFIX", raising=False)
    baixados = []

    def baixar(url, destino):
        baixados.append(url)
        open(destino, "wb").write(b"dados")
    pasta = ocr.garantir_idiomas("por+eng", str(tmp_path), baixar)
    assert pasta == str(tmp_path) and sorted(os.listdir(tmp_path)) == ["eng.traineddata", "por.traineddata"]
    ocr.garantir_idiomas("por", str(tmp_path), baixar)
    assert len(baixados) == 2 and baixados[0].endswith("/por.traineddata")


def test_download_que_falha_nao_deixa_arquivo_pela_metade(tmp_path, monkeypatch):
    monkeypatch.delenv("TESSDATA_PREFIX", raising=False)

    def falhar(_url, destino):
        open(destino, "wb").write(b"meio")
        raise OSError("sem internet")
    with pytest.raises(ErroDocumento, match="primeira vez"):
        ocr.garantir_idiomas("por", str(tmp_path), falhar)
    assert os.listdir(tmp_path) == []


def test_usa_os_idiomas_do_tesseract_do_sistema(tmp_path, monkeypatch):
    (tmp_path / "por.traineddata").write_bytes(b"x")
    monkeypatch.setenv("TESSDATA_PREFIX", str(tmp_path))
    assert ocr.garantir_idiomas("por", str(tmp_path / "outra"), baixar=pytest.fail) == str(tmp_path)


def test_idioma_e_saida_invalidos(tmp_path):
    with pytest.raises(ErroDocumento, match="Idioma"):
        ocr.garantir_idiomas("klingon", str(tmp_path), pytest.fail)
    with pytest.raises(ErroDocumento, match="Saída"):
        ocr.ocr_arquivo("a.pdf", str(tmp_path / "x"), saida="docx", tessdata=str(tmp_path))


def test_imagem_inexistente_ou_corrompida(tmp_path):
    with pytest.raises(ErroDocumento, match="não encontrado"):
        ocr.ocr_arquivo(str(tmp_path / "some.png"), str(tmp_path / "x.pdf"), tessdata=str(tmp_path))
    lixo = tmp_path / "lixo.png"
    lixo.write_bytes(b"nao sou imagem")
    with pytest.raises(ErroDocumento, match="abrir esta imagem"):
        ocr.ocr_arquivo(str(lixo), str(tmp_path / "x.pdf"), tessdata=str(tmp_path))


def _foto_de_documento(caminho):
    imagem = Image.new("RGB", (1400, 260), "white")
    try:
        fonte = ImageFont.truetype("DejaVuSans.ttf", 48)
    except OSError:
        pytest.skip("fonte DejaVuSans indisponível para desenhar o texto de teste")
    ImageDraw.Draw(imagem).text((40, 90), "Contrato de prestação de serviços", fill="black", font=fonte)
    imagem.save(caminho)
    return str(caminho)


@tem_idioma
def test_ocr_real_imagem_para_texto_e_pdf(tmp_path):
    foto = _foto_de_documento(tmp_path / "foto.png")
    assert ocr.ocr_arquivo(foto, str(tmp_path / "f.txt"), ocr.SAIDA_TEXTO, tessdata=TESSDATA) == 1
    assert "prestação de serviços" in (tmp_path / "f.txt").read_text(encoding="utf-8")
    escaneado = tmp_path / "esc.pdf"
    with pymupdf.open() as doc:
        pagina = doc.new_page()
        pagina.insert_image(pagina.rect, filename=foto)
        doc.save(escaneado)
    ocr.ocr_arquivo(str(escaneado), str(tmp_path / "pesquisavel.pdf"), tessdata=TESSDATA)
    with pymupdf.open(tmp_path / "pesquisavel.pdf") as doc:
        assert "Contrato" in doc[0].get_text()


@tem_idioma
def test_ocr_pula_paginas_que_ja_tem_texto(tmp_path):
    caminho = tmp_path / "texto.pdf"
    with pymupdf.open() as doc:
        for _ in range(2):
            doc.new_page().insert_text((72, 72), "Esta página já tem um texto de verdade nela.")
        doc.save(caminho)
    assert ocr.ocr_arquivo(str(caminho), str(tmp_path / "x.pdf"), tessdata=TESSDATA) == 0


@tem_idioma
def test_ocr_cancelado(criar_pdf, tmp_path):
    def cancelar():
        raise ConversaoCancelada()
    with pytest.raises(ConversaoCancelada):
        ocr.ocr_arquivo(criar_pdf(), str(tmp_path / "x.pdf"), tessdata=TESSDATA, verificar_cancelamento=cancelar)
