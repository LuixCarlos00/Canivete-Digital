import os
import shutil
import subprocess
import threading

import pytest

from analisador.ferramentas_midia import (
    COMPRIMIR_VIDEO,
    CORTAR,
    EXTRAIR_AUDIO,
    ErroMidia,
    ProcessadorMidiaEmLote,
    arquivo_compativel_midia,
    comprimir_video,
    cortar_trecho,
    duracao_da_midia,
    executar_ffmpeg,
    extrair_audio,
    formatar_tempo,
    interpretar_tempo,
    validar_intervalo_de_tempo,
)
from analisador.ferramentas_pdf import ConversaoCancelada

tem_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg não instalado")


@pytest.mark.parametrize("texto, esperado", [
    ("00:01:30", 90), ("1:30", 90), ("90", 90), ("01:00:00", 3600), ("0:0:1.5", 1.5), ("00:00:02,25", 2.25)])
def test_interpretar_tempo(texto, esperado):
    assert interpretar_tempo(texto) == pytest.approx(esperado)


@pytest.mark.parametrize("texto", ["", "abc", "1:60", "00:61:00", "1::2", "-5", "1:2:3:4"])
def test_interpretar_tempo_invalido(texto):
    with pytest.raises(ErroMidia):
        interpretar_tempo(texto)


def test_formatar_tempo():
    assert formatar_tempo(3725.4) == "01:02:05"


def test_intervalo_fim_antes_do_inicio():
    with pytest.raises(ErroMidia, match="maior que o tempo inicial"):
        validar_intervalo_de_tempo("00:01:00", "00:00:30")


def test_compatibilidade_por_ferramenta():
    assert arquivo_compativel_midia(EXTRAIR_AUDIO, "a.MKV")
    assert not arquivo_compativel_midia(COMPRIMIR_VIDEO, "a.mp3")
    assert arquivo_compativel_midia(CORTAR, "a.mp3")


def test_duracao_lida_da_saida_do_ffmpeg(monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda _n: "/bin/ffmpeg")
    falso = lambda *_a, **_k: subprocess.CompletedProcess([], 1, "", "  Duration: 00:02:03.50, start: 0")
    assert duracao_da_midia("x.mp4", executar=falso) == pytest.approx(123.5)
    sem = lambda *_a, **_k: subprocess.CompletedProcess([], 1, "", "lixo")
    assert duracao_da_midia("x.mp4", executar=sem) is None


def test_sem_ffmpeg_mensagem_reconhecivel(monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda _n: None)
    with pytest.raises(FileNotFoundError, match="ffmpeg"):
        duracao_da_midia("x.mp4")


class _ProcessoFalso:
    def __init__(self, linhas, codigo=0):
        self.stdout, self.returncode, self.morto = iter(linhas), None, False
        self._codigo = codigo

    def wait(self):
        self.returncode = -9 if self.morto else self._codigo

    def kill(self):
        self.morto = True


def test_executar_ffmpeg_progresso_e_erro(monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda _n: "/bin/ffmpeg")
    progresso = []
    processo = _ProcessoFalso(["out_time_us=5000000\n", "out_time_us=N/A\n", "progress=end\n"])
    executar_ffmpeg(["-i", "a"], duracao=10, ao_progredir=progresso.append, criar_processo=lambda *a, **k: processo)
    assert progresso == [50.0, 100]
    with pytest.raises(ErroMidia, match="não conseguiu"):
        executar_ffmpeg([], criar_processo=lambda *a, **k: _ProcessoFalso([], codigo=1))


def test_executar_ffmpeg_cancelado_mata_processo(monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda _n: "/bin/ffmpeg")
    processo = _ProcessoFalso(["out_time_us=1\n"])

    def cancelar():
        raise ConversaoCancelada()
    with pytest.raises(ConversaoCancelada):
        executar_ffmpeg([], verificar_cancelamento=cancelar, criar_processo=lambda *a, **k: processo)
    assert processo.morto


def test_validacoes_antes_de_rodar(tmp_path):
    with pytest.raises(ErroMidia):
        extrair_audio("a.mp4", "b.ogg", formato="ogg", executar=None, medir_duracao=None)
    with pytest.raises(ErroMidia):
        comprimir_video("a.mp4", "b.mp4", perfil="extremo", executar=None, medir_duracao=None)
    with pytest.raises(ErroMidia, match="fica depois do fim"):
        cortar_trecho("a.mp4", "b.mp4", "00:02:00", "00:03:00", executar=None, medir_duracao=lambda _c: 60)


def test_cortar_limita_ao_fim_do_arquivo():
    chamadas = []
    cortar_trecho("a.mp4", "b.mp4", "00:00:10", "00:10:00",
                  executar=lambda args, duracao, *_: chamadas.append((args, duracao)), medir_duracao=lambda _c: 30)
    args, duracao = chamadas[0]
    assert duracao == pytest.approx(20)
    assert args[args.index("-t") + 1] == "20.000"


def test_lote_nomes_e_falhas(tmp_path):
    video = tmp_path / "aula.mp4"
    video.write_bytes(b"x")

    def extrair(origem, destino, formato, **_k):
        open(destino, "w").close()

    lote = ProcessadorMidiaEmLote(str(tmp_path / "saida"), extrair=extrair)
    sucessos, falhas = lote.extrair_audios([str(video), str(tmp_path / "some.mp4")], "m4a")
    assert os.path.basename(sucessos[0].saida) == "aula.m4a"
    assert falhas[0][1] == "Arquivo não encontrado: some.mp4"


def test_lote_compressao_sem_ganho(tmp_path):
    video = tmp_path / "v.mp4"
    video.write_bytes(b"x")
    lote = ProcessadorMidiaEmLote(str(tmp_path / "s"), comprimir=lambda o, d, p, **_k: (open(d, "w").close() or (10, 10)))
    sucessos, _ = lote.comprimir_videos([str(video)])
    assert sucessos[0].saida == "" and "já estava" in sucessos[0].aviso


def test_lote_cortar_nome_do_trecho(tmp_path):
    audio = tmp_path / "musica.mp3"
    audio.write_bytes(b"x")
    lote = ProcessadorMidiaEmLote(str(tmp_path / "s"), cortar=lambda o, d, i, f, **_k: open(d, "w").close())
    sucessos, _ = lote.cortar_trechos([str(audio)], "0:10", "1:05")
    assert os.path.basename(sucessos[0].saida) == "musica (trecho 00.00.10-00.01.05).mp3"
    with pytest.raises(ErroMidia):
        lote.cortar_trechos([str(audio)], "1:00", "0:10")


# ------------------------------------------------------------ integração (ffmpeg real)

@pytest.fixture
def video_teste(tmp_path):
    caminho = str(tmp_path / "teste.mp4")
    subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=15:duration=4",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=4", "-shortest",
                    "-c:v", "libx264", "-c:a", "aac", caminho], check=True)
    return caminho


@tem_ffmpeg
@pytest.mark.parametrize("formato", ["mp3", "m4a"])
def test_integracao_extrair_audio(video_teste, tmp_path, formato):
    destino = str(tmp_path / f"a.{formato}")
    progresso = []
    extrair_audio(video_teste, destino, formato, ao_progredir=progresso.append)
    assert os.path.getsize(destino) > 0 and progresso[-1] == 100
    assert duracao_da_midia(destino) == pytest.approx(4, abs=0.3)


@tem_ffmpeg
def test_integracao_cortar_e_comprimir(video_teste, tmp_path):
    trecho = str(tmp_path / "t.mp4")
    cortar_trecho(video_teste, trecho, "00:00:01", "00:00:03")
    assert duracao_da_midia(trecho) == pytest.approx(2, abs=0.3)
    menor = str(tmp_path / "c.mp4")
    antes, depois = comprimir_video(video_teste, menor, "alta")
    assert depois > 0 and antes == os.path.getsize(video_teste)


@tem_ffmpeg
def test_integracao_arquivo_invalido(tmp_path):
    lixo = tmp_path / "lixo.mp4"
    lixo.write_bytes(b"nao sou video")
    with pytest.raises(ErroMidia):
        extrair_audio(str(lixo), str(tmp_path / "a.mp3"))


@tem_ffmpeg
def test_integracao_cancelar_no_meio(video_teste, tmp_path):
    evento = threading.Event()

    def verificar():
        if evento.is_set():
            raise ConversaoCancelada()

    def progredir(_p):
        evento.set()  # cancela no primeiro sinal de progresso
    with pytest.raises(ConversaoCancelada):
        comprimir_video(video_teste, str(tmp_path / "c.mp4"), "leve", ao_progredir=progredir,
                        verificar_cancelamento=verificar)


# ------------------------------------------------------------ regressões da revisão

def test_popen_resolvido_na_hora_da_chamada(monkeypatch):
    """No Windows o app troca subprocess.Popen depois do import (versão sem janela de console)."""
    monkeypatch.setattr(shutil, "which", lambda _n: "/bin/ffmpeg")
    usados = []
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: usados.append(a) or _ProcessoFalso([]))
    executar_ffmpeg(["-i", "a"])
    assert usados


class _ProcessoMudo:
    """ffmpeg travado: não escreve nada até ser morto."""

    def __init__(self):
        self.morto = threading.Event()
        self.returncode = None

    @property
    def stdout(self):
        self.morto.wait(5)
        return iter([])

    def wait(self):
        self.returncode = -9

    def kill(self):
        self.morto.set()


def test_cancelar_mata_ffmpeg_mudo(monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda _n: "/bin/ffmpeg")
    processo, cancelar = _ProcessoMudo(), threading.Event()

    def verificar():
        if cancelar.is_set():
            raise ConversaoCancelada()
    threading.Timer(0.2, cancelar.set).start()
    with pytest.raises(ConversaoCancelada):
        executar_ffmpeg([], verificar_cancelamento=verificar, criar_processo=lambda *a, **k: processo)
    assert processo.morto.is_set()


@pytest.mark.parametrize("extensao, codec", [(".avi", "mpeg4"), (".mkv", "libx264"), (".mp3", None)])
def test_cortar_define_codec_de_video(extensao, codec):
    chamadas = []
    cortar_trecho("a" + extensao, "b" + extensao, "0:01", "0:05",
                  executar=lambda args, *_: chamadas.append(args), medir_duracao=lambda _c: 60)
    args = chamadas[0]
    assert (args[args.index("-c:v") + 1] if "-c:v" in args else None) == codec


# ------------------------------------------------------------ prévia do corte

from analisador.ferramentas_midia import e_video, extrair_quadro, tocar_trecho  # noqa: E402


def test_e_video():
    assert e_video("a.MOV") and not e_video("a.mp3")


def test_extrair_quadro_comando_e_erro(monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda _n: "/bin/ffmpeg")
    chamadas = []

    def ok(cmd, **_k):
        chamadas.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, b"PNG", b"")
    assert extrair_quadro("v.mp4", -3, 200, executar=ok) == b"PNG"
    cmd = chamadas[0]
    assert cmd[cmd.index("-ss") + 1] == "0.000"  # nunca pede instante negativo
    assert "scale=200:-2" in cmd
    with pytest.raises(ErroMidia):
        extrair_quadro("v.mp4", 1, executar=lambda cmd, **_k: subprocess.CompletedProcess(cmd, 1, b"", b"erro"))

    def demora(cmd, **_k):
        raise subprocess.TimeoutExpired(cmd, 20)
    with pytest.raises(ErroMidia, match="demorou"):
        extrair_quadro("v.mp4", 1, executar=demora)


def test_tocar_trecho_corta_exato(monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda _n: "/bin/ffplay")
    abertos = []
    tocar_trecho("v.mp4", "0:07", "0:18", abrir=lambda cmd, **_k: abertos.append(cmd))
    cmd = abertos[0]
    assert cmd[cmd.index("-ss") + 1] == "7.000"
    assert "trim=start=7.000:end=18.000" in cmd[cmd.index("-vf") + 1]
    assert "atrim=start=7.000:end=18.000" in cmd[cmd.index("-af") + 1]
    assert "-t" not in cmd  # o fim vem do trim (o -t contaria a partir do quadro-chave)


def test_tocar_trecho_sem_ffplay_e_tempo_invalido(monkeypatch):
    with pytest.raises(ErroMidia):
        tocar_trecho("v.mp4", "0:10", "0:05", abrir=pytest.fail)
    monkeypatch.setattr(shutil, "which", lambda _n: None)
    with pytest.raises(FileNotFoundError, match="ffplay"):
        tocar_trecho("v.mp4", "0:01", "0:05", abrir=pytest.fail)


@tem_ffmpeg
def test_integracao_extrair_quadro_png(video_teste):
    from io import BytesIO

    from PIL import Image

    imagem = Image.open(BytesIO(extrair_quadro(video_teste, 2, 160)))
    assert imagem.format == "PNG" and imagem.width == 160
