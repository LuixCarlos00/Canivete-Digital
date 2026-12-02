import os

import pytest

from analisador.ferramentas_pdf import ConversaoCancelada
from analisador.lote import ProcessadorEmLote


def _arquivos(tmp_path, *nomes):
    caminhos = []
    for nome in nomes:
        (tmp_path / nome).write_text(nome)
        caminhos.append(str(tmp_path / nome))
    return caminhos


def _copiar(origem, temp, progredir, _verificar):
    destino = os.path.join(temp, "copia de " + os.path.basename(origem))
    with open(origem) as a, open(destino, "w") as b:
        b.write(a.read())
    progredir and progredir(100)
    return destino, "ok", ""


def test_move_resultado_sem_sobrescrever(tmp_path):
    saida = tmp_path / "saida"
    saida.mkdir()
    (saida / "copia de a.txt").write_text("antigo")
    (a,) = _arquivos(tmp_path, "a.txt")
    sucessos, falhas = ProcessadorEmLote(str(saida)).processar([a], _copiar)
    assert falhas == [] and os.path.basename(sucessos[0].saida) == "copia de a (2).txt"
    assert (saida / "copia de a.txt").read_text() == "antigo"
    assert sucessos[0].origens == (a,) and sucessos[0].saidas == [sucessos[0].saida]


def test_falha_de_um_nao_para_os_outros(tmp_path):
    a, b = _arquivos(tmp_path, "a.txt", "b.txt")

    def funcao(origem, temp, progredir, verificar):
        if origem == a:
            raise ValueError("deu ruim")
        return _copiar(origem, temp, progredir, verificar)
    sucessos, falhas = ProcessadorEmLote(str(tmp_path / "s")).processar([a, b, str(tmp_path / "x")], funcao)
    assert [s.origem for s in sucessos] == [b]
    assert falhas == [(a, "deu ruim"), (str(tmp_path / "x"), "Arquivo não encontrado: x")]


def test_sem_saida_nao_move_nada(tmp_path):
    (a,) = _arquivos(tmp_path, "a.txt")
    sucessos, _ = ProcessadorEmLote(str(tmp_path / "s")).processar([a], lambda *_: (None, "", "aviso"))
    assert sucessos[0].saida == "" and sucessos[0].saidas == [] and sucessos[0].aviso == "aviso"
    assert not (tmp_path / "s").exists()


def test_cancelar_durante_item_nao_salva_e_leva_concluidos(tmp_path):
    a, b = _arquivos(tmp_path, "a.txt", "b.txt")
    lote = ProcessadorEmLote(str(tmp_path / "s"))

    def funcao(origem, temp, progredir, verificar):
        resultado = _copiar(origem, temp, progredir, verificar)
        if origem == b:
            lote.cancelar()  # cancelado depois de gerar, antes de mover
        return resultado
    with pytest.raises(ConversaoCancelada) as erro:
        lote.processar([a, b], funcao)
    assert [s.origem for s in erro.value.concluidos] == [a]
    assert os.listdir(tmp_path / "s") == ["copia de a.txt"]
