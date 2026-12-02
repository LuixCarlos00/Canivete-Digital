import os

import pymupdf
import pytest
from PIL import Image

from analisador.ferramentas_pdf import ConversaoCancelada, ErroDocumento
from analisador.ferramentas_pdf_avancadas import (
    comparar_pdfs,
    extrair_imagens,
    formatar_data_pdf,
    gravar_metadados,
    ler_metadados,
    miniatura_da_pagina,
    organizar_paginas,
    pdf_para_texto,
    relatorio_diferencas,
    resumo_das_paginas,
)


def _cancelar():
    raise ConversaoCancelada()


def _pdf_com_textos(caminho, textos):
    doc = pymupdf.open()
    for texto in textos:
        pagina = doc.new_page()
        if texto:
            pagina.insert_text((72, 72), texto, fontsize=12)
    doc.save(caminho)
    doc.close()
    return str(caminho)


def _textos(caminho):
    with pymupdf.open(caminho) as doc:
        return [p.get_text().strip() for p in doc]


# --------------------------------------------------------------------- texto

def test_pdf_para_texto_separa_paginas_e_conta_escaneadas(tmp_path):
    pdf = _pdf_com_textos(tmp_path / "a.pdf", ["Primeira pagina com bastante texto", "", "Terceira pagina com texto aqui"])
    destino = tmp_path / "a.txt"
    progresso = []
    assert pdf_para_texto(pdf, str(destino), ao_progredir=progresso.append) == 1
    conteudo = destino.read_text(encoding="utf-8")
    assert "===== Página 1 =====\nPrimeira pagina" in conteudo and "===== Página 3 =====" in conteudo
    assert progresso[-1] == 100


def test_pdf_para_texto_corrido_e_cancelado(criar_pdf, tmp_path):
    destino = tmp_path / "a.txt"
    pdf_para_texto(criar_pdf(paginas=2), str(destino), separar_paginas=False)
    assert "=====" not in destino.read_text(encoding="utf-8")
    with pytest.raises(ConversaoCancelada):
        pdf_para_texto(criar_pdf("b.pdf"), str(tmp_path / "b.txt"), verificar_cancelamento=_cancelar)


def test_pdf_para_texto_com_senha(criar_pdf, tmp_path):
    with pytest.raises(ErroDocumento, match="senha"):
        pdf_para_texto(criar_pdf(senha="x"), str(tmp_path / "a.txt"))


# ------------------------------------------------------------------- imagens

def _pdf_com_imagens(tmp_path):
    grande, pequena = tmp_path / "grande.png", tmp_path / "pequena.png"
    Image.new("RGB", (300, 200), "red").save(grande)
    Image.new("RGBA", (20, 20), (0, 0, 255, 128)).save(pequena)
    doc = pymupdf.open()
    for _ in range(2):  # a mesma imagem nas duas páginas: deve sair uma vez só
        pagina = doc.new_page()
        pagina.insert_image(pymupdf.Rect(50, 50, 350, 250), filename=str(grande))
        pagina.insert_image(pymupdf.Rect(400, 50, 420, 70), filename=str(pequena))
    caminho = tmp_path / "fotos.pdf"
    doc.save(caminho)
    return str(caminho)


def test_extrair_imagens_sem_repetir_e_ignorando_pequenas(tmp_path):
    salvas = extrair_imagens(_pdf_com_imagens(tmp_path), str(tmp_path / "saida"))
    assert [os.path.basename(s) for s in salvas] == ["pagina 01 - imagem 1.png"]
    assert Image.open(salvas[0]).size == (300, 200)


def test_extrair_imagens_inclui_pequenas_com_transparencia(tmp_path):
    salvas = extrair_imagens(_pdf_com_imagens(tmp_path), str(tmp_path / "saida"), ignorar_pequenas=False)
    assert len(salvas) == 2
    assert Image.open(salvas[1]).mode in ("RGBA", "LA")  # a transparência veio junto


def test_extrair_imagens_pdf_sem_imagens(criar_pdf, tmp_path):
    assert extrair_imagens(criar_pdf(), str(tmp_path / "saida")) == []


# ---------------------------------------------------------------- organizar

def test_organizar_reordena_duplica_e_exclui(tmp_path):
    pdf = _pdf_com_textos(tmp_path / "a.pdf", ["P1", "P2", "P3"])
    destino = str(tmp_path / "org.pdf")
    organizar_paginas(pdf, destino, [3, 1, 1])
    assert _textos(destino) == ["P3", "P1", "P1"]


@pytest.mark.parametrize("ordem, mensagem", [([], "pelo menos uma"), ([1, 4], "página 4 não existe"),
                                             ([0], "página 0 não existe")])
def test_organizar_invalido(tmp_path, ordem, mensagem):
    pdf = _pdf_com_textos(tmp_path / "a.pdf", ["P1", "P2", "P3"])
    with pytest.raises(ErroDocumento, match=mensagem):
        organizar_paginas(pdf, str(tmp_path / "x.pdf"), ordem)


def test_resumo_e_miniatura(tmp_path):
    pdf = _pdf_com_textos(tmp_path / "a.pdf", ["um dois tres quatro cinco seis sete oito nove dez", ""])
    assert resumo_das_paginas(pdf) == ["um dois tres quatro cinco seis sete oito…", "(sem texto)"]
    png = miniatura_da_pagina(pdf, 0, largura=120)
    assert png.startswith(b"\x89PNG")
    with pytest.raises(ErroDocumento, match="página 5 não existe"):
        miniatura_da_pagina(pdf, 4)


# ---------------------------------------------------------------- metadados

@pytest.mark.parametrize("valor, esperado", [("D:20240131142500-03'00'", "31/01/2024 14:25"),
                                             ("D:20240131", "31/01/2024"), ("", ""), ("lixo", ""),
                                             ("D:20241399", "")])
def test_formatar_data_pdf(valor, esperado):
    assert formatar_data_pdf(valor) == esperado


def test_ler_e_gravar_metadados(tmp_path):
    caminho = tmp_path / "a.pdf"
    doc = pymupdf.open()
    doc.new_page(width=595, height=842)
    doc.set_metadata({"title": "Antigo", "author": "Fulano", "creator": "Word"})
    doc.save(caminho)
    info = ler_metadados(str(caminho))
    assert info.campos["title"] == "Antigo" and info.campos["author"] == "Fulano"
    assert info.paginas == 1 and info.tamanho_pagina.startswith("A4") and info.criador == "Word"
    destino = tmp_path / "b.pdf"
    gravar_metadados(str(caminho), str(destino), {"title": " Novo ", "author": ""})
    nova = ler_metadados(str(destino))
    assert nova.campos["title"] == "Novo" and nova.campos["author"] == "" and nova.modificado_em
    assert ler_metadados(str(caminho)).campos["title"] == "Antigo"  # o original não muda


# --------------------------------------------------------------- comparação

def test_comparar_marca_incluido_removido_e_alterado(tmp_path):
    a = _pdf_com_textos(tmp_path / "a.pdf", ["O prazo e de trinta dias corridos.", "Clausula antiga removida."])
    b = _pdf_com_textos(tmp_path / "b.pdf", ["O prazo e de sessenta dias corridos.", "Clausula nova incluida."])
    marcado_a, marcado_b = str(tmp_path / "ma.pdf"), str(tmp_path / "mb.pdf")
    diferencas = comparar_pdfs(a, b, marcado_a, marcado_b)
    tipos = [(d.tipo, d.antes, d.depois) for d in diferencas]
    assert ("alterado", "trinta", "sessenta") in tipos
    assert any(d.pagina_original == 2 and "antiga" in d.antes for d in diferencas)
    with pymupdf.open(marcado_b) as doc:
        assert [a.type[1] for a in doc[0].annots()] == ["Highlight"]
    relatorio = relatorio_diferencas(diferencas, "a.pdf", "b.pdf")
    assert "antes:  trinta" in relatorio and "depois: sessenta" in relatorio


def test_comparar_textos_iguais_mesmo_mudando_de_pagina(tmp_path):
    a = _pdf_com_textos(tmp_path / "a.pdf", ["um dois", "tres quatro"])
    b = _pdf_com_textos(tmp_path / "b.pdf", ["um dois tres quatro"])
    assert comparar_pdfs(a, b, str(tmp_path / "x.pdf"), str(tmp_path / "y.pdf")) == []
    assert "mesmo texto" in relatorio_diferencas([], "a", "b")


def test_comparar_avisa_qual_arquivo_falhou(tmp_path, criar_pdf):
    bom = criar_pdf("bom.pdf")
    with pytest.raises(ErroDocumento, match="trancado.pdf"):
        comparar_pdfs(bom, criar_pdf("trancado.pdf", senha="x"), str(tmp_path / "x.pdf"), str(tmp_path / "y.pdf"))


def test_comparar_cancelado(tmp_path, criar_pdf):
    with pytest.raises(ConversaoCancelada):
        comparar_pdfs(criar_pdf("a.pdf"), criar_pdf("b.pdf"), str(tmp_path / "x.pdf"), str(tmp_path / "y.pdf"),
                      verificar_cancelamento=_cancelar)
