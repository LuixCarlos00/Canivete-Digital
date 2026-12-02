import io
import os

import pymupdf
import pytest

from analisador import office
from analisador.ferramentas_pdf import ConversaoCancelada, ErroDocumento

tem_libreoffice = pytest.mark.skipif(office.encontrar_libreoffice() is None, reason="LibreOffice não instalado")


def test_encontrar_libreoffice():
    assert office.encontrar_libreoffice(procurar=lambda n: "/usr/bin/soffice" if n == "soffice" else None) \
        == "/usr/bin/soffice"
    assert office.encontrar_libreoffice(procurar=lambda n: None, existe=lambda c: "x86" in c).endswith("soffice.exe")
    assert office.encontrar_libreoffice(procurar=lambda n: None, existe=lambda c: False) is None


def test_sem_libreoffice_ou_sem_arquivo(tmp_path):
    documento = tmp_path / "a.docx"
    documento.write_bytes(b"x")
    with pytest.raises(ErroDocumento, match="não encontrado"):
        office.converter_para_pdf(str(tmp_path / "some.docx"), str(tmp_path))
    original = office.encontrar_libreoffice
    office.encontrar_libreoffice = lambda: None
    try:
        with pytest.raises(ErroDocumento, match="LibreOffice"):
            office.converter_para_pdf(str(documento), str(tmp_path / "s"))
    finally:
        office.encontrar_libreoffice = original


class _Processo:
    def __init__(self, codigo=0, gerar=None, nunca_termina=False):
        self.codigo, self.gerar, self.nunca = codigo, gerar, nunca_termina
        self.returncode, self.stdout, self.morto = None, io.StringIO("convert ok"), False

    def poll(self):
        if self.nunca and not self.morto:
            return None
        if self.gerar:
            open(self.gerar, "wb").write(b"%PDF")
        self.returncode = -9 if self.morto else self.codigo
        return self.returncode

    def kill(self):
        self.morto = True

    def wait(self):
        self.poll()


def test_comando_usa_perfil_proprio_e_pasta_de_saida(tmp_path):
    documento = tmp_path / "relatório.docx"
    documento.write_bytes(b"x")
    saida, chamadas = tmp_path / "s", []

    def criar(comando, **_k):
        chamadas.append(comando)
        return _Processo(gerar=str(saida / "relatório.pdf"))
    pdf = office.converter_para_pdf(str(documento), str(saida), soffice="soffice", criar_processo=criar)
    assert os.path.basename(pdf) == "relatório.pdf"
    comando = chamadas[0]
    assert comando[1].startswith("-env:UserInstallation=file:///") and "--headless" in comando
    assert comando[comando.index("--outdir") + 1] == str(saida)


def test_falha_do_libreoffice(tmp_path):
    documento = tmp_path / "a.xlsx"
    documento.write_bytes(b"x")
    with pytest.raises(ErroDocumento, match="não conseguiu converter"):
        office.converter_para_pdf(str(documento), str(tmp_path / "s"), soffice="soffice",
                                  criar_processo=lambda *a, **k: _Processo(codigo=1))


def test_cancelar_encerra_o_libreoffice(tmp_path):
    documento = tmp_path / "a.pptx"
    documento.write_bytes(b"x")
    processo = _Processo(nunca_termina=True)
    chamadas = []

    def verificar():
        chamadas.append(1)
        if len(chamadas) > 2:
            raise ConversaoCancelada()
    with pytest.raises(ConversaoCancelada):
        office.converter_para_pdf(str(documento), str(tmp_path / "s"), verificar_cancelamento=verificar,
                                  soffice="soffice", criar_processo=lambda *a, **k: processo)
    assert processo.morto


@tem_libreoffice
def test_converte_docx_de_verdade(tmp_path):
    import docx

    documento = docx.Document()
    documento.add_paragraph("Relatório com acentuação: ção, é.")
    caminho = tmp_path / "relatório.docx"
    documento.save(caminho)
    pdf = office.converter_para_pdf(str(caminho), str(tmp_path / "saida"))
    with pymupdf.open(pdf) as doc:
        assert "Relatório com acentuação" in doc[0].get_text()
