import io
import json
import os

import pytest

from analisador import atualizador


def _criar_app(pasta, commit="antigo"):
    os.makedirs(os.path.join(pasta, "analisador"), exist_ok=True)
    with open(os.path.join(pasta, "analisador", "velho.py"), "w", encoding="utf-8") as f:
        f.write("velho = True\n")
    with open(os.path.join(pasta, "main.py"), "w", encoding="utf-8") as f:
        f.write("# app antigo\n")
    with open(os.path.join(pasta, "requirements.txt"), "w", encoding="utf-8") as f:
        f.write("pytest\n")
    os.makedirs(os.path.join(pasta, "ffmpeg", "bin"), exist_ok=True)
    with open(os.path.join(pasta, "ffmpeg", "bin", "ffmpeg.exe"), "wb") as f:
        f.write(b"ffmpeg")
    atualizador.escrever_versao(pasta, commit)
    return pasta


def _criar_fonte(pasta):
    os.makedirs(os.path.join(pasta, "analisador"), exist_ok=True)
    with open(os.path.join(pasta, "analisador", "novo.py"), "w", encoding="utf-8") as f:
        f.write("novo = True\n")
    with open(os.path.join(pasta, "main.py"), "w", encoding="utf-8") as f:
        f.write("# app novo\n")
    with open(os.path.join(pasta, "requirements.txt"), "w", encoding="utf-8") as f:
        f.write("pytest>=8\n")
    return pasta


def test_commit_local_le_versao_json(tmp_path):
    _criar_app(str(tmp_path / "app"), commit="abc123")
    assert atualizador.commit_local(str(tmp_path / "app")) == "abc123"


def test_commit_local_le_head_do_git(tmp_path):
    git = tmp_path / "repo" / ".git"
    (git / "refs" / "heads").mkdir(parents=True)
    (git / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    (git / "refs" / "heads" / "main").write_text("sha-local\n", encoding="utf-8")
    assert atualizador.commit_local(str(tmp_path / "repo")) == "sha-local"


def test_verificar_atualizacao_quando_esta_na_versao(tmp_path):
    _criar_app(str(tmp_path / "app"), commit="igual")
    resultado = atualizador.verificar_atualizacao(
        str(tmp_path / "app"), consultar_commit=lambda: "igual")
    assert resultado["status"] == atualizador.ATUALIZADO


def test_verificar_atualizacao_quando_ha_versao_nova(tmp_path):
    _criar_app(str(tmp_path / "app"), commit="velho")
    resultado = atualizador.verificar_atualizacao(
        str(tmp_path / "app"), consultar_commit=lambda: "novo")
    assert resultado["status"] == atualizador.DESATUALIZADO
    assert resultado["local"] == "velho" and resultado["remoto"] == "novo"


def test_verificar_atualizacao_sem_consultar_versao(tmp_path):
    _criar_app(str(tmp_path / "app"))
    resultado = atualizador.verificar_atualizacao(
        str(tmp_path / "app"), consultar_commit=lambda: None)
    assert resultado["status"] == atualizador.ERRO


def test_atualizar_substitui_codigo_mantem_ffmpeg_e_grava_versao(tmp_path):
    app = _criar_app(str(tmp_path / "app"), commit="velho")
    fonte = _criar_fonte(str(tmp_path / "fonte"))
    dependencias = []

    resultado = atualizador.atualizar(
        app, fonte=fonte, commit="novo", instalar_dependencias=dependencias.append)

    assert resultado["status"] == atualizador.ATUALIZADO
    assert dependencias == [os.path.join(fonte, "requirements.txt")]
    assert os.path.exists(os.path.join(app, "analisador", "novo.py"))
    assert not os.path.exists(os.path.join(app, "analisador", "velho.py"))
    assert os.path.exists(os.path.join(app, "ffmpeg", "bin", "ffmpeg.exe"))
    assert atualizador.commit_local(app) == "novo"
    with open(os.path.join(app, "versao.json"), encoding="utf-8") as f:
        assert json.load(f)["repositorio"] == atualizador.REPOSITORIO


def test_atualizar_falha_nas_dependencias_nao_substitui_codigo(tmp_path):
    app = _criar_app(str(tmp_path / "app"))
    fonte = _criar_fonte(str(tmp_path / "fonte"))

    def falhar(_requirements):
        raise RuntimeError("pip falhou")

    with pytest.raises(RuntimeError, match="pip falhou"):
        atualizador.atualizar(app, fonte=fonte, commit="novo", instalar_dependencias=falhar)

    assert os.path.exists(os.path.join(app, "analisador", "velho.py"))
    assert atualizador.commit_local(app) == "antigo"


def test_atualizar_em_codigo_fonte_nao_se_auto_modifica(tmp_path):
    app = _criar_app(str(tmp_path / "repo"))
    os.makedirs(os.path.join(app, ".git"), exist_ok=True)
    fonte = _criar_fonte(str(tmp_path / "fonte"))

    resultado = atualizador.atualizar(app, fonte=fonte, commit="novo",
                                      instalar_dependencias=lambda _r: None)

    assert resultado["status"] == atualizador.CODIGO_FONTE
    assert os.path.exists(os.path.join(app, "analisador", "velho.py"))
    assert not os.path.exists(os.path.join(app, "analisador", "novo.py"))


def test_baixar_fonte_usa_url_do_commit_quando_informado(tmp_path, monkeypatch):
    urls = []

    def abrir(url, timeout=15):
        urls.append(url)
        return io.BytesIO(b"conteudo do zip")

    monkeypatch.setattr(atualizador, "_abrir_url", abrir)
    destino = tmp_path / "fonte.zip"
    atualizador.baixar_arquivo_fonte(str(destino), commit="abc123")

    assert urls == ["https://github.com/LuixCarlos00/Canivete-Digital/archive/abc123.zip"]
    assert destino.read_bytes() == b"conteudo do zip"


def test_substituir_codigo_restaura_backup_se_copia_falhar(tmp_path, monkeypatch):
    app = _criar_app(str(tmp_path / "app"))
    fonte = _criar_fonte(str(tmp_path / "fonte"))
    original = atualizador.shutil.copy2

    def falhar_depois_da_primeira(*args, **kwargs):
        if str(args[0]).endswith("main.py"):
            raise OSError("falha simulada")
        return original(*args, **kwargs)

    monkeypatch.setattr(atualizador.shutil, "copy2", falhar_depois_da_primeira)
    with pytest.raises(OSError, match="falha simulada"):
        atualizador._substituir_codigo(app, fonte)

    assert os.path.exists(os.path.join(app, "analisador", "velho.py"))
    assert os.path.exists(os.path.join(app, "main.py"))


# ------------------------------------------------------------- mensagens de erro de rede

def _http_error(codigo):
    return atualizador.urllib.error.HTTPError(atualizador.URL_API_COMMIT, codigo, "erro", None, None)


def _urlopen_que_falha(erro):
    def abrir(*_args, **_kwargs):
        raise erro
    return abrir


@pytest.mark.parametrize("erro, trecho", [
    (_http_error(403), "limitou temporariamente as consultas"),
    (_http_error(429), "limitou temporariamente as consultas"),
    (_http_error(404), "Não encontrei o programa no GitHub"),
    (_http_error(502), "O GitHub está com problemas agora"),
    (_http_error(418), "erro 418"),
    (atualizador.urllib.error.URLError(OSError(-3, "Temporary failure in name resolution")),
     "Verifique se o computador está com internet"),
    (atualizador.urllib.error.URLError(TimeoutError("timed out")), "demorou demais para responder"),
    (TimeoutError("timed out"), "demorou demais para responder"),
    (ConnectionResetError("conexão resetada"), "Verifique se o computador está com internet"),
])
def test_commit_remoto_traduz_erros_de_rede(monkeypatch, erro, trecho):
    monkeypatch.setattr(atualizador.urllib.request, "urlopen", _urlopen_que_falha(erro))
    with pytest.raises(atualizador.ErroAtualizacao) as excinfo:
        atualizador.commit_remoto()
    mensagem = str(excinfo.value)
    assert trecho in mensagem
    assert "Detalhe técnico:" in mensagem  # o texto original continua lá para quem for dar suporte


def test_commit_remoto_resposta_que_nao_e_json(monkeypatch):
    monkeypatch.setattr(atualizador.urllib.request, "urlopen", lambda *_a, **_k: io.BytesIO(b"<html>"))
    with pytest.raises(atualizador.ErroAtualizacao, match="jeito inesperado"):
        atualizador.commit_remoto()


def test_commit_remoto_resposta_sem_sha(monkeypatch):
    monkeypatch.setattr(atualizador.urllib.request, "urlopen", lambda *_a, **_k: io.BytesIO(b'{"mensagem": "oi"}'))
    with pytest.raises(atualizador.ErroAtualizacao, match="não informou qual é a versão"):
        atualizador.commit_remoto()


def test_commit_remoto_devolve_o_sha(monkeypatch):
    monkeypatch.setattr(atualizador.urllib.request, "urlopen", lambda *_a, **_k: io.BytesIO(b'{"sha": "abc"}'))
    assert atualizador.commit_remoto() == "abc"


def test_baixar_fonte_traduz_falta_de_internet(tmp_path, monkeypatch):
    monkeypatch.setattr(atualizador, "_abrir_url",
                        _urlopen_que_falha(atualizador.urllib.error.URLError("sem rede")))
    with pytest.raises(atualizador.ErroAtualizacao, match="baixar a atualização"):
        atualizador.baixar_arquivo_fonte(str(tmp_path / "fonte.zip"), commit="abc")


def test_baixar_fonte_nao_confunde_disco_com_internet(tmp_path, monkeypatch):
    monkeypatch.setattr(atualizador, "_abrir_url", lambda *_a, **_k: io.BytesIO(b"zip"))
    destino = tmp_path / "pasta-que-nao-existe" / "fonte.zip"
    with pytest.raises(FileNotFoundError):
        atualizador.baixar_arquivo_fonte(str(destino), commit="abc")


# ------------------------------------------------------------- pip com tempo máximo

class _ResultadoPip:
    def __init__(self, codigo, stderr=""):
        self.returncode, self.stderr, self.stdout = codigo, stderr, ""


def test_instalar_dependencias_passa_tempo_maximo_e_sem_janela():
    chamadas = []

    def executar(comando, **kwargs):
        chamadas.append((comando, kwargs))
        return _ResultadoPip(0)

    atualizador._instalar_dependencias("req.txt", executar=executar, tempo_maximo=123)

    comando, kwargs = chamadas[0]
    assert comando[1:4] == ["-m", "pip", "install"] and "req.txt" in comando
    assert kwargs["timeout"] == 123
    assert kwargs["creationflags"] == atualizador._SEM_JANELA


def test_instalar_dependencias_que_passa_do_tempo_vira_mensagem():
    def executar(comando, **kwargs):
        raise atualizador.subprocess.TimeoutExpired(comando, kwargs["timeout"])

    with pytest.raises(atualizador.ErroAtualizacao, match="passou de 15 minutos"):
        atualizador._instalar_dependencias("req.txt", executar=executar, tempo_maximo=900)


def test_instalar_dependencias_com_erro_do_pip():
    with pytest.raises(atualizador.ErroAtualizacao, match="continua na versão anterior") as excinfo:
        atualizador._instalar_dependencias("req.txt", executar=lambda *_a, **_k: _ResultadoPip(1, "ERROR: x" * 100))
    assert len(str(excinfo.value).split("Detalhe técnico: ")[1]) == 300  # só o fim da saída do pip


def test_pip_que_passa_do_tempo_nao_troca_o_codigo(tmp_path):
    app = _criar_app(str(tmp_path / "app"))
    fonte = _criar_fonte(str(tmp_path / "fonte"))

    def pip_travado(_requirements):
        atualizador._instalar_dependencias(
            _requirements, tempo_maximo=60,
            executar=lambda comando, **kw: (_ for _ in ()).throw(atualizador.subprocess.TimeoutExpired(comando, 60)))

    with pytest.raises(atualizador.ErroAtualizacao):
        atualizador.atualizar(app, fonte=fonte, commit="novo", instalar_dependencias=pip_travado)
    assert os.path.exists(os.path.join(app, "analisador", "velho.py"))
    assert atualizador.commit_local(app) == "antigo"


# ------------------------------------------------------------- reiniciar

def test_reiniciar_abre_o_main_da_pasta_do_app(tmp_path):
    app = _criar_app(str(tmp_path / "app"))
    chamadas = []
    atualizador.reiniciar(app, executar=lambda comando, **kw: chamadas.append((comando, kw)))

    comando, kwargs = chamadas[0]
    assert comando == [atualizador.sys.executable, os.path.join(app, "main.py"), "--reinicio"]
    assert kwargs["cwd"] == app


def test_reiniciar_sem_main_py(tmp_path):
    with pytest.raises(atualizador.ErroAtualizacao, match="Abra pelo atalho"):
        atualizador.reiniciar(str(tmp_path), executar=lambda *_a, **_k: None)


def test_reiniciar_quando_o_sistema_recusa_abrir(tmp_path):
    app = _criar_app(str(tmp_path / "app"))

    def recusar(*_a, **_k):
        raise PermissionError("bloqueado")

    with pytest.raises(atualizador.ErroAtualizacao, match="Não consegui abrir o programa de novo"):
        atualizador.reiniciar(app, executar=recusar)
