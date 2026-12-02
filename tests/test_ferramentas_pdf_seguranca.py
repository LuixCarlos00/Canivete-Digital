import pymupdf
import pytest

from analisador.ferramentas_pdf import (
    ConversaoCancelada,
    ErroDocumento,
    adicionar_marca_dagua,
    proteger_pdf,
    remover_senha_pdf,
    rotacionar_paginas,
)


def test_proteger_e_remover_senha(criar_pdf, tmp_path):
    protegido, livre = str(tmp_path / "p.pdf"), str(tmp_path / "l.pdf")
    proteger_pdf(criar_pdf(), protegido, "  s3nha ")  # espaços nas pontas são ignorados
    with pymupdf.open(protegido) as doc:
        assert doc.needs_pass and doc.authenticate("s3nha")
    remover_senha_pdf(protegido, livre, "s3nha")
    with pymupdf.open(livre) as doc:
        assert not doc.needs_pass and doc.page_count == 3


def test_proteger_sem_senha(criar_pdf, tmp_path):
    with pytest.raises(ErroDocumento, match="Digite uma senha"):
        proteger_pdf(criar_pdf(), str(tmp_path / "p.pdf"), "   ")


def test_proteger_pdf_ja_protegido(criar_pdf, tmp_path):
    with pytest.raises(ErroDocumento, match="protegido por senha"):
        proteger_pdf(criar_pdf(senha="x"), str(tmp_path / "p.pdf"), "y")


def test_remover_senha_errada_e_pdf_sem_senha(criar_pdf, tmp_path):
    with pytest.raises(ErroDocumento, match="Senha incorreta"):
        remover_senha_pdf(criar_pdf("t.pdf", senha="certa"), str(tmp_path / "s.pdf"), "errada")
    with pytest.raises(ErroDocumento, match="não tem senha"):
        remover_senha_pdf(criar_pdf("livre.pdf"), str(tmp_path / "s.pdf"), "x")
    with pytest.raises(ErroDocumento, match="não encontrado"):
        remover_senha_pdf(str(tmp_path / "some.pdf"), str(tmp_path / "s.pdf"), "x")


def test_rotacionar_paginas_escolhidas_soma_ao_giro(criar_pdf, tmp_path):
    origem, destino = criar_pdf(paginas=3), str(tmp_path / "g.pdf")
    rotacionar_paginas(origem, destino, 90, paginas=[1, 3])
    with pymupdf.open(destino) as doc:
        assert [p.rotation for p in doc] == [90, 0, 90]
    destino2 = str(tmp_path / "g2.pdf")
    rotacionar_paginas(destino, destino2, 270)
    with pymupdf.open(destino2) as doc:
        assert [p.rotation for p in doc] == [0, 270, 0]


@pytest.mark.parametrize("angulo", [0, 45, 360])
def test_rotacionar_angulo_invalido(criar_pdf, tmp_path, angulo):
    with pytest.raises(ErroDocumento, match="90, 180 ou 270"):
        rotacionar_paginas(criar_pdf(), str(tmp_path / "g.pdf"), angulo)


def test_rotacionar_pagina_inexistente(criar_pdf, tmp_path):
    with pytest.raises(ErroDocumento, match="a página 9 não existe"):
        rotacionar_paginas(criar_pdf(paginas=2), str(tmp_path / "g.pdf"), 180, paginas=[9])


def test_marca_dagua_em_todas_as_paginas_inclusive_giradas(criar_pdf, tmp_path):
    girado = str(tmp_path / "girado.pdf")
    rotacionar_paginas(criar_pdf(paginas=2), girado, 90, paginas=[2])
    destino, progresso = str(tmp_path / "m.pdf"), []
    adicionar_marca_dagua(girado, destino, "CONFIDENCIAL", ao_progredir=progresso.append)
    with pymupdf.open(destino) as doc:
        for pagina in doc:
            assert "CONFIDENCIAL" in pagina.get_text()
            # o texto fica dentro da área visível da página
            assert all(pagina.rect.contains(b[:4]) or pagina.rect.intersects(b[:4])
                       for b in pagina.get_text("blocks") if "CONFIDENCIAL" in b[4])
    assert progresso[-1] == 100


def test_marca_dagua_vazia_e_cancelada(criar_pdf, tmp_path):
    with pytest.raises(ErroDocumento, match="marca d'água"):
        adicionar_marca_dagua(criar_pdf(), str(tmp_path / "m.pdf"), "  ")

    def cancelar():
        raise ConversaoCancelada()
    with pytest.raises(ConversaoCancelada):
        adicionar_marca_dagua(criar_pdf("b.pdf"), str(tmp_path / "m.pdf"), "X", verificar_cancelamento=cancelar)
    assert not (tmp_path / "m.pdf").exists()
