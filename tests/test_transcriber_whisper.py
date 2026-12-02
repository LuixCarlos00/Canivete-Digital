from types import SimpleNamespace

import pytest

from analisador.lote_transcricao import TIPO_ARQUIVO, TIPO_LINK, ItemTranscricao, TranscritorEmLote
from analisador.transcricao_youtube import ORIGEM_LEGENDA, ResultadoTranscricao
from analisador.transcriber import (
    MOTOR_GOOGLE,
    MOTOR_WHISPER_BASE,
    MOTOR_WHISPER_TINY,
    MOTORES_TRANSCRICAO,
    PACOTE_WHISPER,
    InstaladorWhisper,
    TranscricaoCancelada,
    TranscritorWhisper,
    WhisperIndisponivel,
    _criar_modelo_whisper,
    whisper_instalado,
)


class ModeloFalso:
    """Imita o WhisperModel: transcribe devolve (gerador de segmentos, info)."""

    criados = []

    def __init__(self, nome):
        self.nome, self.chamadas = nome, []
        ModeloFalso.criados.append(nome)

    def transcribe(self, caminho, language, vad_filter):
        self.chamadas.append((caminho, language, vad_filter))
        segmentos = [SimpleNamespace(text=" Olá, tudo bem?", end=5.0), SimpleNamespace(text=" Sim. ", end=10.0)]
        return iter(segmentos), SimpleNamespace(duration=10.0)


@pytest.fixture(autouse=True)
def limpar_cache():
    TranscritorWhisper._cache_modelos.clear()
    ModeloFalso.criados.clear()
    yield
    TranscritorWhisper._cache_modelos.clear()


def test_motores_na_ordem_da_tela():
    assert list(MOTORES_TRANSCRICAO) == [MOTOR_GOOGLE, MOTOR_WHISPER_TINY, MOTOR_WHISPER_BASE]


def test_transcreve_com_pontuacao_e_progresso():
    progresso = []
    t = TranscritorWhisper(idioma="pt-BR", modelo="tiny", criar_modelo=ModeloFalso)
    assert t.transcrever("aula.mp3", progresso.append) == ("Olá, tudo bem? Sim.", 0)
    assert progresso == [50.0, 100.0, 100]
    modelo = TranscritorWhisper._cache_modelos[(ModeloFalso, "tiny")]
    assert modelo.chamadas == [("aula.mp3", "pt", True)]


def test_modelo_carregado_uma_vez_so():
    for _ in range(3):
        TranscritorWhisper(modelo="base", criar_modelo=ModeloFalso).transcrever("a.mp3")
    assert ModeloFalso.criados == ["base"]


def test_do_motor():
    assert TranscritorWhisper.do_motor(MOTOR_WHISPER_TINY).modelo == "tiny"
    assert TranscritorWhisper.do_motor(MOTOR_WHISPER_BASE).modelo == "base"
    with pytest.raises(ValueError):
        TranscritorWhisper.do_motor(MOTOR_GOOGLE)


def test_cancelado_antes_e_durante():
    t = TranscritorWhisper(criar_modelo=ModeloFalso)
    t.cancelar()
    with pytest.raises(TranscricaoCancelada):
        t.transcrever("a.mp3")

    t2 = TranscritorWhisper(criar_modelo=ModeloFalso)
    with pytest.raises(TranscricaoCancelada):
        t2.transcrever("a.mp3", lambda _p: t2.cancelar())


def test_sem_faster_whisper_mensagem_clara(monkeypatch):
    import builtins

    original = builtins.__import__

    def importar(nome, *args, **kwargs):
        if nome == "faster_whisper":
            raise ImportError(nome)
        return original(nome, *args, **kwargs)
    monkeypatch.setattr(builtins, "__import__", importar)
    with pytest.raises(WhisperIndisponivel, match="não está instalado"):
        _criar_modelo_whisper("tiny")


class _ProcessoFalso:
    """Imita o Popen do pip: termina depois de ``voltas`` verificações com ``codigo``."""

    def __init__(self, codigo=0, saida="", voltas=1):
        self.codigo, self.voltas, self.morto = codigo, voltas, False
        self.stdout = SimpleNamespace(read=lambda: saida)
        self.returncode = None

    def poll(self):
        if self.morto:
            return -9
        self.voltas -= 1
        if self.voltas < 0:
            self.returncode = self.codigo
            return self.codigo
        return None

    def kill(self):
        self.morto = True


def _instalador(processo, **kwargs):
    comandos = []

    def abrir(comando, **_opcoes):
        comandos.append(comando)
        return processo
    return InstaladorWhisper(abrir_processo=abrir, executavel="python-do-app", congelado=False, **kwargs), comandos


def test_instalar_whisper_roda_pip_no_python_do_app(monkeypatch):
    monkeypatch.setattr("analisador.transcriber._INTERVALO_VERIFICACAO_S", 0)
    instalador, comandos = _instalador(_ProcessoFalso(voltas=2))
    instalador.instalar()
    assert comandos[0][:5] == ["python-do-app", "-m", "pip", "install", PACOTE_WHISPER]


def test_instalar_whisper_falha_do_pip_vira_mensagem_clara():
    instalador, _ = _instalador(_ProcessoFalso(codigo=1, saida="ERROR: No matching distribution"))
    with pytest.raises(WhisperIndisponivel, match="Verifique a internet") as erro:
        instalador.instalar()
    assert "No matching distribution" in str(erro.value)


def test_instalar_whisper_na_versao_portatil_nao_tenta():
    instalador = InstaladorWhisper(abrir_processo=lambda *a, **k: pytest.fail("não deveria rodar"),
                                   congelado=True)
    with pytest.raises(WhisperIndisponivel, match="portátil"):
        instalador.instalar()


def test_instalar_whisper_cancelado_encerra_o_pip(monkeypatch):
    monkeypatch.setattr("analisador.transcriber._INTERVALO_VERIFICACAO_S", 0)
    processo = _ProcessoFalso(voltas=10**6)
    instalador, _ = _instalador(processo)
    instalador.cancelar()
    with pytest.raises(TranscricaoCancelada):
        instalador.instalar()
    assert processo.morto


def test_instalar_whisper_passou_do_tempo(monkeypatch):
    monkeypatch.setattr("analisador.transcriber._INTERVALO_VERIFICACAO_S", 0)
    processo = _ProcessoFalso(voltas=10**6)
    instalador, _ = _instalador(processo, tempo_maximo=0)
    with pytest.raises(WhisperIndisponivel, match="passou de"):
        instalador.instalar()
    assert processo.morto


def test_instalar_whisper_sem_python_para_rodar():
    def abrir(*_a, **_k):
        raise FileNotFoundError("python-do-app")
    instalador = InstaladorWhisper(abrir_processo=abrir, congelado=False)
    with pytest.raises(WhisperIndisponivel, match="iniciar a instalação"):
        instalador.instalar()


def test_whisper_instalado_retorna_bool():
    assert isinstance(whisper_instalado(), bool)


class _YoutubeFalso:
    def __init__(self, idioma, transcritor=None):
        self.transcritor = transcritor

    def transcrever(self, url, ao_progredir=None, ao_status=None, usar_legendas=True):
        texto, _ = self.transcritor.transcrever("audio.m4a", ao_progredir)
        return ResultadoTranscricao(titulo="Vídeo", texto=texto, origem=ORIGEM_LEGENDA)

    def cancelar(self):
        pass


def test_lote_com_whisper_usa_whisper_em_arquivos_e_links(tmp_path, monkeypatch):
    original = TranscritorWhisper.do_motor.__func__
    monkeypatch.setattr(TranscritorWhisper, "do_motor",
                        classmethod(lambda cls, motor, idioma: original(cls, motor, idioma, criar_modelo=ModeloFalso)))
    lote = TranscritorEmLote(str(tmp_path), motor=MOTOR_WHISPER_TINY, criar_transcritor_youtube=_YoutubeFalso)
    itens = [ItemTranscricao(TIPO_ARQUIVO, str(tmp_path / "a.mp3")), ItemTranscricao(TIPO_LINK, "https://youtu.be/dQw4w9WgXcQ")]
    sucessos, falhas = lote.transcrever(itens)
    assert falhas == []
    assert [s.resultado.texto for s in sucessos] == ["Olá, tudo bem? Sim."] * 2
    assert ModeloFalso.criados == ["tiny"]
