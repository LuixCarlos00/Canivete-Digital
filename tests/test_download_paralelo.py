import io
import os
import re
import threading

import pytest

from analisador.download_paralelo import FalhaDownloadParalelo, baixar_em_partes, dividir_em_pedacos
from analisador.downloader import TIPO_AUDIO, DownloadCancelado, Downloader

CONTEUDO = bytes(range(256)) * 41  # 10 496 bytes: não é múltiplo do pedaço (testa o último pedaço menor)


class Servidor:
    """Imita o YouTube: responde à faixa pedida em "range=a-b" da URL."""

    def __init__(self, conteudo=CONTEUDO, falhas=None, sempre_falha=False, corta=False):
        self.conteudo, self.pedidos = conteudo, []
        self.falhas = dict(falhas or {})  # início do pedaço -> quantas vezes falhar
        self.sempre_falha, self.corta = sempre_falha, corta
        self.trava = threading.Lock()

    def __call__(self, pedido, timeout):
        inicio, fim = map(int, re.search(r"range=(\d+)-(\d+)", pedido.full_url).groups())
        with self.trava:
            self.pedidos.append(inicio)
            if self.sempre_falha or self.falhas.get(inicio, 0) > 0:
                self.falhas[inicio] = self.falhas.get(inicio, 0) - 1
                raise OSError("conexão recusada")
        dados = self.conteudo[inicio:fim + 1]
        return io.BytesIO(dados[:-1] if self.corta else dados)


def test_dividir_em_pedacos():
    assert dividir_em_pedacos(10, 4) == [(0, 3), (4, 7), (8, 9)]
    assert dividir_em_pedacos(4, 4) == [(0, 3)]
    with pytest.raises(ValueError):
        dividir_em_pedacos(0, 4)


def test_monta_o_arquivo_na_ordem_certa(tmp_path):
    destino, recebido = str(tmp_path / "a.bin"), []
    baixar_em_partes("http://x/v?id=1", len(CONTEUDO), destino, recebido.append, conexoes=4,
                     tamanho_pedaco=1000, abrir=Servidor())
    assert open(destino, "rb").read() == CONTEUDO
    assert sum(recebido) == len(CONTEUDO)


def test_url_sem_interrogacao_recebe_range(tmp_path):
    servidor = Servidor()
    baixar_em_partes("http://x/v", len(CONTEUDO), str(tmp_path / "a"), abrir=servidor, tamanho_pedaco=5000)
    assert sorted(servidor.pedidos) == [0, 5000, 10000]


def test_pedaco_que_falha_e_tentado_de_novo(tmp_path):
    destino, recebido = str(tmp_path / "a.bin"), []
    servidor = Servidor(falhas={2000: 2})
    baixar_em_partes("http://x/v?", len(CONTEUDO), destino, recebido.append, tamanho_pedaco=1000, abrir=servidor)
    assert open(destino, "rb").read() == CONTEUDO
    assert servidor.pedidos.count(2000) == 3 and sum(recebido) == len(CONTEUDO)


@pytest.mark.parametrize("servidor", [Servidor(sempre_falha=True), Servidor(corta=True)])
def test_falha_definitiva_apaga_o_arquivo(tmp_path, servidor):
    destino = str(tmp_path / "a.bin")
    with pytest.raises(FalhaDownloadParalelo):
        baixar_em_partes("http://x/v?", len(CONTEUDO), destino, tamanho_pedaco=1000, abrir=servidor)
    assert not os.path.exists(destino)


def test_cancelamento_para_tudo_e_apaga(tmp_path):
    destino, evento = str(tmp_path / "a.bin"), threading.Event()

    def verificar():
        if evento.is_set():
            raise DownloadCancelado()

    def receber(_n):
        evento.set()  # cancela assim que o primeiro bloco chega
    with pytest.raises(DownloadCancelado):
        baixar_em_partes("http://x/v?", len(CONTEUDO), destino, receber, verificar, tamanho_pedaco=1000,
                         abrir=Servidor())
    assert not os.path.exists(destino)


# ------------------------------------------------------------ dentro do Downloader

class StreamComUrl:
    url, filesize, title = "http://x/audio?id=1", len(CONTEUDO), "Titulo"

    def __init__(self, callback):
        self.callback, self.download_chamado = callback, False

    def get_file_path(self, filename=None, output_path=None):
        return os.path.join(output_path, filename or "Titulo.m4a")

    def download(self, output_path, filename=None, skip_existing=False):
        self.download_chamado = True
        caminho = self.get_file_path(filename, output_path)
        open(caminho, "wb").write(CONTEUDO)
        return caminho


def _downloader(stream_box, baixar_partes):
    def fabrica(_url, callback):
        stream_box.append(StreamComUrl(callback))
        streams = type("S", (), {"get_audio_only": lambda self: stream_box[0]})()
        return type("Yt", (), {"streams": streams})()
    return Downloader(youtube_factory=fabrica, baixar_partes=baixar_partes)


def test_downloader_usa_o_paralelo_e_reporta_progresso(tmp_path):
    caixa, progresso = [], []
    partes = lambda url, total, destino, receber, verificar: (  # noqa: E731
        baixar_em_partes(url, total, destino, receber, verificar, tamanho_pedaco=1000, abrir=Servidor()))
    arquivo = _downloader(caixa, partes).baixar("https://youtu.be/dQw4w9WgXcQ", TIPO_AUDIO, str(tmp_path / "s"),
                                                progresso.append)
    assert open(arquivo, "rb").read() == CONTEUDO and not caixa[0].download_chamado
    assert progresso[-1] == pytest.approx(100)


def test_downloader_volta_para_o_tradicional_se_o_paralelo_falhar(tmp_path):
    caixa = []

    def partes(*_a):
        raise FalhaDownloadParalelo("403")
    arquivo = _downloader(caixa, partes).baixar("https://youtu.be/dQw4w9WgXcQ", TIPO_AUDIO, str(tmp_path / "s"))
    assert caixa[0].download_chamado and open(arquivo, "rb").read() == CONTEUDO


def test_downloader_cancelado_no_paralelo_nao_cai_no_tradicional(tmp_path):
    caixa = []
    downloader = _downloader(caixa, None)

    def partes(url, total, destino, receber, verificar):
        downloader.cancelar()
        verificar()
    downloader._baixar_partes = partes
    with pytest.raises(DownloadCancelado):
        downloader.baixar("https://youtu.be/dQw4w9WgXcQ", TIPO_AUDIO, str(tmp_path / "s"))
    assert not caixa[0].download_chamado
