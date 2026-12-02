"""Download em várias conexões ao mesmo tempo (pedaços do arquivo baixados em paralelo).

O YouTube limita a velocidade de cada conexão. Baixando o arquivo em vários pedaços
simultâneos (cada um pela sua própria conexão), o download chega perto da velocidade total da
internet do usuário: na medição feita no desenvolvimento, de 0,27 MB/s (uma conexão, como a
pytubefix faz) para ~1,8 MB/s (12 conexões).
"""

import os
import threading
import urllib.request
from concurrent.futures import FIRST_EXCEPTION, ThreadPoolExecutor, wait

CONEXOES = 8
TAMANHO_PEDACO = 1024 * 1024  # 1 MB: pequeno o bastante para dividir bem, grande o bastante para pouca sobrecarga
TAMANHO_LEITURA = 64 * 1024  # lê a resposta aos poucos para o Cancelar agir no meio de um pedaço
TENTATIVAS = 3
TIMEOUT_S = 30
_CABECALHOS = {"User-Agent": "Mozilla/5.0", "Accept-Language": "en-US,en"}


class FalhaDownloadParalelo(Exception):
    """O download em partes falhou (quem chama pode tentar do jeito tradicional)."""


def _nada(*_args):
    """Callback vazio."""


def dividir_em_pedacos(total, tamanho_pedaco=TAMANHO_PEDACO):
    """Faixas de bytes (início, fim inclusivo) que cobrem o arquivo inteiro.

    Args:
        total (int): tamanho do arquivo em bytes (> 0).
        tamanho_pedaco (int): tamanho de cada faixa (> 0).

    Returns:
        list[tuple[int, int]]: faixas contíguas de 0 a ``total - 1``.

    Raises:
        ValueError: total ou tamanho inválidos.
    """
    if total <= 0 or tamanho_pedaco <= 0:
        raise ValueError("Tamanho do arquivo ou do pedaço inválido.")
    return [(inicio, min(inicio + tamanho_pedaco, total) - 1) for inicio in range(0, total, tamanho_pedaco)]


def _url_da_faixa(url, inicio, fim):
    # O YouTube aceita a faixa como parâmetro "range" na própria URL (é o que a pytubefix usa).
    return f"{url}{'&' if '?' in url else '?'}range={inicio}-{fim}"


def baixar_em_partes(url, total, destino, ao_receber=None, verificar_cancelamento=None,
                     conexoes=CONEXOES, tamanho_pedaco=TAMANHO_PEDACO, abrir=None, tentativas=TENTATIVAS):
    """Baixa ``url`` para ``destino`` em pedaços paralelos, gravando cada um na sua posição.

    Args:
        url (str): endereço do arquivo (stream do YouTube).
        total (int): tamanho esperado em bytes.
        destino (str): arquivo a ser criado (é apagado se o download não terminar).
        ao_receber (Callable[[int], None] | None): chamado com a quantidade de bytes recém-recebidos
            (sempre de uma thread por vez).
        verificar_cancelamento (Callable[[], None] | None): levanta a exceção de cancelamento.
        conexoes (int): quantos pedaços ao mesmo tempo.
        tamanho_pedaco (int): bytes por pedaço.
        abrir (Callable | None): abre a requisição (``urllib.request.urlopen``); injetável para testes.
        tentativas (int): tentativas por pedaço antes de desistir.

    Raises:
        FalhaDownloadParalelo: um pedaço falhou em todas as tentativas ou o tamanho final não bate.
        Exception: a exceção levantada por ``verificar_cancelamento`` (cancelamento).
    """
    receber = ao_receber or _nada
    verificar = verificar_cancelamento or _nada
    abrir = abrir or urllib.request.urlopen
    parar = threading.Event()
    trava = threading.Lock()

    with open(destino, "wb") as arquivo:
        arquivo.truncate(total)  # reserva o tamanho: cada pedaço grava direto na sua posição

    def baixar_pedaco(faixa):
        inicio, fim = faixa
        ultimo_erro = None
        for _ in range(tentativas):
            if parar.is_set():
                return
            verificar()
            recebidos = 0
            try:
                pedido = urllib.request.Request(_url_da_faixa(url, inicio, fim), headers=_CABECALHOS)
                with abrir(pedido, timeout=TIMEOUT_S) as resposta, open(destino, "r+b") as arquivo:
                    arquivo.seek(inicio)
                    while True:
                        if parar.is_set():
                            return
                        verificar()
                        bloco = resposta.read(TAMANHO_LEITURA)
                        if not bloco:
                            break
                        arquivo.write(bloco)
                        recebidos += len(bloco)
                        with trava:
                            receber(len(bloco))
                if recebidos == fim - inicio + 1:
                    return
                ultimo_erro = FalhaDownloadParalelo(f"pedaço {inicio}-{fim} veio incompleto ({recebidos} bytes)")
            except OSError as erro:  # inclui HTTPError, timeout e conexão recusada
                ultimo_erro = erro
            if recebidos:
                with trava:
                    receber(-recebidos)  # a nova tentativa baixa o pedaço inteiro de novo
        raise FalhaDownloadParalelo(f"Não foi possível baixar o pedaço {inicio}-{fim}: {ultimo_erro}")

    try:
        with ThreadPoolExecutor(max_workers=conexoes) as executor:
            tarefas = [executor.submit(baixar_pedaco, faixa) for faixa in dividir_em_pedacos(total, tamanho_pedaco)]
            feitas, _ = wait(tarefas, return_when=FIRST_EXCEPTION)
            erro = next((t.exception() for t in feitas if t.exception() is not None), None)
            if erro is not None:
                parar.set()  # os outros pedaços param no próximo bloco
                for tarefa in tarefas:
                    tarefa.cancel()
                raise erro
        if os.path.getsize(destino) != total:
            raise FalhaDownloadParalelo("O arquivo baixado ficou com tamanho diferente do esperado.")
    except BaseException:
        parar.set()
        if os.path.exists(destino):
            os.remove(destino)
        raise
