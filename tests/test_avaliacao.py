import json
import os
import subprocess

import pytest

from analisador import avaliacao
from analisador.avaliacao import EstadoAvaliacao


def _criar(pasta, total=3, usados=0):
    (pasta / avaliacao.ARQUIVO).write_text(json.dumps({"total": total, "usados": usados}), encoding="utf-8")


def test_sem_arquivo_e_versao_completa(tmp_path):
    assert avaliacao.ler(str(tmp_path)) is None
    assert avaliacao.registrar_uso(str(tmp_path)) is None
    assert not (tmp_path / avaliacao.ARQUIVO).exists()


def test_conta_um_uso_por_abertura_e_avisa_o_ultimo(tmp_path):
    _criar(tmp_path, total=3)
    estados = [avaliacao.registrar_uso(str(tmp_path)) for _ in range(3)]
    assert [e.usados for e in estados] == [1, 2, 3]
    assert [e.ultimo_uso for e in estados] == [False, False, True]
    assert [e.restantes for e in estados] == [2, 1, 0]
    assert estados[1].texto == "Versão de avaliação: uso 2 de 3"
    assert json.loads((tmp_path / avaliacao.ARQUIVO).read_text()) == {"total": 3, "usados": 3}


def test_reabrir_pela_atualizacao_nao_gasta_uso(tmp_path):
    _criar(tmp_path, total=3, usados=1)
    assert avaliacao.registrar_uso(str(tmp_path), contar=False).usados == 1
    assert avaliacao.foi_reinicio(["main.py", "--reinicio"]) and not avaliacao.foi_reinicio(["main.py"])


def test_abrir_depois_de_acabar_fica_esgotada(tmp_path):
    _criar(tmp_path, total=3, usados=3)
    estado = avaliacao.registrar_uso(str(tmp_path))
    assert estado.esgotada and estado.ultimo_uso and estado.texto == "Versão de avaliação: uso 3 de 3"


@pytest.mark.parametrize("conteudo", ["lixo", '{"total": 0, "usados": 0}', '{"total": 3}', '{"total": "x", "usados": 1}',
                                      '{"total": 3, "usados": -9}'])
def test_arquivo_adulterado_conta_como_encerrada(tmp_path, conteudo):
    (tmp_path / avaliacao.ARQUIVO).write_text(conteudo, encoding="utf-8")
    assert avaliacao.ler(str(tmp_path)).esgotada


def test_gravacao_nao_deixa_temporario(tmp_path):
    avaliacao.gravar(str(tmp_path), EstadoAvaliacao(3, 1))
    assert os.listdir(tmp_path) == [avaliacao.ARQUIVO]


def test_comando_remocao_windows_e_linux(tmp_path):
    assert avaliacao.comando_remocao(str(tmp_path), 42, "nt") is None  # sem desinstalador (rodando pelo código)
    assert avaliacao.comando_remocao(str(tmp_path), 42, "posix") is None
    (tmp_path / avaliacao.DESINSTALADOR_WINDOWS).write_text("")
    (tmp_path / avaliacao.DESINSTALADOR_UNIX).write_text("")
    windows = avaliacao.comando_remocao(str(tmp_path), 42, "nt")
    assert windows[0] == "powershell.exe" and "Wait-Process -Id 42" in windows[-1]
    linux = avaliacao.comando_remocao(str(tmp_path), 42, "posix")
    assert linux[:2] == ["bash", "-c"] and "kill -0 42" in linux[2]
    assert linux[3] == str(tmp_path / avaliacao.DESINSTALADOR_UNIX)


def test_comando_windows_escapa_apostrofo(tmp_path):
    pasta = tmp_path / "D'Avila"
    pasta.mkdir()
    (pasta / avaliacao.DESINSTALADOR_WINDOWS).write_text("")
    assert "D''Avila" in avaliacao.comando_remocao(str(pasta), 1, "nt")[-1]


def test_agendar_remocao_processo_independente(tmp_path):
    chamadas = []
    assert not avaliacao.agendar_remocao(str(tmp_path), 7, executar=lambda *a, **k: chamadas.append(a))
    (tmp_path / avaliacao.DESINSTALADOR_UNIX).write_text("")
    (tmp_path / avaliacao.DESINSTALADOR_WINDOWS).write_text("")
    assert avaliacao.agendar_remocao(str(tmp_path), 7, executar=lambda cmd, **k: chamadas.append((cmd, k)))
    _, opcoes = chamadas[0]
    assert opcoes["cwd"] != str(tmp_path)  # não fica "dentro" da pasta que será apagada
    assert opcoes.get("start_new_session") or opcoes.get("creationflags")

    def recusar(*_a, **_k):
        raise OSError("sem permissão")
    assert not avaliacao.agendar_remocao(str(tmp_path), 7, executar=recusar)


@pytest.mark.skipif(os.name == "nt", reason="teste real com bash")
def test_remocao_real_espera_o_processo_terminar(tmp_path):
    app = tmp_path / "app"
    app.mkdir()
    (app / avaliacao.DESINSTALADOR_UNIX).write_text(f'rm -rf "{app}"\n')
    dormindo = subprocess.Popen(["sleep", "1"])
    assert avaliacao.agendar_remocao(str(app), dormindo.pid)
    assert app.exists()  # ainda não: o processo está vivo
    dormindo.wait()
    import time
    limite = time.monotonic() + 5
    while app.exists() and time.monotonic() < limite:
        time.sleep(0.1)
    assert not app.exists()
