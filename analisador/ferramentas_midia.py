"""Ferramentas de mídia local com ffmpeg: extrair áudio, comprimir vídeo e cortar trechos.

O ffmpeg roda com ``-progress pipe:1``: ele escreve o tempo já processado na saída padrão,
o que dá progresso real; o cancelamento mata o processo na hora. Usa o ffmpeg que o app
coloca no PATH (``config.configurar_ffmpeg_local``).
"""

import os
import re
import shutil
import subprocess
import tempfile
import threading

from .lote import ProcessadorEmLote
from .utils import formatar_tamanho

EXTENSOES_VIDEO = ("*.mp4", "*.mkv", "*.avi", "*.mov")
EXTENSOES_AUDIO_LOCAL = ("*.mp3", "*.m4a", "*.wav", "*.ogg", "*.aac", "*.flac")

EXTRAIR_AUDIO = "extrair_audio"
COMPRIMIR_VIDEO = "comprimir_video"
CORTAR = "cortar"

FERRAMENTAS_MIDIA = {
    EXTRAIR_AUDIO: "Extrair áudio de vídeo",
    COMPRIMIR_VIDEO: "Comprimir vídeo",
    CORTAR: "Cortar trecho",
}

# CRF do H.264: quanto maior, menor o arquivo (e pior a imagem). 23 é o padrão do x264.
PERFIS_COMPRESSAO = {
    "leve": ("Leve (melhor imagem)", 23),
    "medio": ("Médio", 28),
    "alta": ("Alta compressão (menor arquivo)", 32),
}

_CODECS_AUDIO = {
    "mp3": ["-codec:a", "libmp3lame", "-q:a", "2"],
    "m4a": ["-codec:a", "aac", "-b:a", "192k"],
}

_INTERVALO_VIGIA_S = 0.3  # de quanto em quanto tempo o pedido de cancelar é conferido

# Corte exato precisa recodificar; sem codec explícito o ffmpeg usa padrões fracos (ex.: AVI em MPEG-4
# com bitrate baixo). Vídeo sai com qualidade visualmente igual à do original.
_CODECS_CORTE = {
    ".mp4": ["-c:v", "libx264", "-crf", "18", "-preset", "medium", "-c:a", "aac", "-b:a", "192k"],
    ".mkv": ["-c:v", "libx264", "-crf", "18", "-preset", "medium", "-c:a", "aac", "-b:a", "192k"],
    ".mov": ["-c:v", "libx264", "-crf", "18", "-preset", "medium", "-c:a", "aac", "-b:a", "192k"],
    ".avi": ["-c:v", "mpeg4", "-q:v", "2", "-c:a", "libmp3lame", "-q:a", "2"],
}

_REGEX_DURACAO = re.compile(r"Duration:\s*(\d+):(\d{2}):(\d{2}(?:\.\d+)?)")
_REGEX_TEMPO = re.compile(r"^(?:(\d+):)?(?:(\d{1,2}):)?(\d{1,2}(?:[.,]\d+)?)$")


class ErroMidia(Exception):
    """Problema com um arquivo de mídia; ``str(erro)`` é a mensagem para o usuário."""


def _nada(*_args):
    """Callback vazio, usado quando quem chama não quer progresso/cancelamento."""


def extensoes_da_ferramenta_midia(ferramenta):
    """Extensões aceitas pela ferramenta, no formato do diálogo de abrir arquivo.

    Args:
        ferramenta (str): uma das chaves de ``FERRAMENTAS_MIDIA``.

    Returns:
        tuple[str, ...]: ex.: ("*.mp4", "*.mkv").
    """
    if ferramenta == CORTAR:
        return EXTENSOES_VIDEO + EXTENSOES_AUDIO_LOCAL
    return EXTENSOES_VIDEO


def arquivo_compativel_midia(ferramenta, caminho):
    """Diz se o arquivo serve para a ferramenta (pela extensão, sem diferenciar maiúsculas).

    Args:
        ferramenta (str): uma das chaves de ``FERRAMENTAS_MIDIA``.
        caminho (str): arquivo.

    Returns:
        bool: True se a extensão é aceita.
    """
    return f"*{os.path.splitext(caminho)[1].lower()}" in extensoes_da_ferramenta_midia(ferramenta)


def interpretar_tempo(texto):
    """Converte "HH:MM:SS", "MM:SS" ou "SS" (com fração opcional) em segundos.

    Args:
        texto (str): ex.: "00:01:30", "1:30", "90", "1:30.5".

    Returns:
        float: segundos.

    Raises:
        ErroMidia: formato inválido ou minutos/segundos acima de 59.
    """
    limpo = (texto or "").strip()
    achado = _REGEX_TEMPO.match(limpo)
    if not limpo or not achado:
        raise ErroMidia(f"Tempo inválido: \"{texto}\". Use HH:MM:SS (ex.: 00:01:30).")
    partes = limpo.replace(",", ".").split(":")
    numeros = [float(p) for p in partes]
    if len(numeros) > 1 and any(n >= 60 for n in numeros[1:]):
        raise ErroMidia(f"Tempo inválido: \"{texto}\". Minutos e segundos vão de 00 a 59.")
    segundos = 0.0
    for numero in numeros:
        segundos = segundos * 60 + numero
    return segundos


def formatar_tempo(segundos):
    """Formata segundos como HH:MM:SS (usado em nomes de arquivo e mensagens).

    Args:
        segundos (float): tempo em segundos.

    Returns:
        str: ex.: "00:01:30".
    """
    total = int(round(segundos))
    return f"{total // 3600:02d}:{total % 3600 // 60:02d}:{total % 60:02d}"


def _ffmpeg():
    caminho = shutil.which("ffmpeg")
    if caminho is None:
        # Mesmo texto que o mensagem_de_erro_amigavel reconhece ("ffmpeg" + FileNotFoundError).
        raise FileNotFoundError("ffmpeg não encontrado no computador.")
    return caminho


def duracao_da_midia(caminho, executar=subprocess.run):
    """Lê a duração do arquivo pela saída do ``ffmpeg -i`` (não depende do ffprobe).

    Args:
        caminho (str): arquivo de áudio ou vídeo.
        executar (Callable[..., subprocess.CompletedProcess]): injetável para testes.

    Returns:
        float | None: duração em segundos, ou None se o ffmpeg não informar.
    """
    resultado = executar([_ffmpeg(), "-hide_banner", "-nostdin", "-i", caminho], capture_output=True,
                         stdin=subprocess.DEVNULL, encoding="utf-8", errors="replace")
    achado = _REGEX_DURACAO.search(resultado.stderr or "")
    if not achado:
        return None
    horas, minutos, segundos = achado.groups()
    return int(horas) * 3600 + int(minutos) * 60 + float(segundos)


def executar_ffmpeg(argumentos, duracao=None, ao_progredir=None, verificar_cancelamento=None,
                    criar_processo=None):
    """Roda o ffmpeg mostrando o progresso e permitindo cancelar no meio.

    Args:
        argumentos (list[str]): argumentos depois de ``ffmpeg`` (entrada, filtros, saída).
        duracao (float | None): duração da saída em segundos, para calcular o percentual.
        ao_progredir (Callable[[float], None] | None): recebe o percentual (0-100).
        verificar_cancelamento (Callable[[], None] | None): levanta ``ConversaoCancelada``.
        criar_processo (Callable[..., subprocess.Popen] | None): injetável para testes. None = o
            ``subprocess.Popen`` do momento da chamada (no Windows ele é trocado depois do import
            por uma versão sem janela de console; capturar no padrão do argumento perderia isso).

    Raises:
        ErroMidia: o ffmpeg terminou com erro (a mensagem traz o fim do log dele).
        ConversaoCancelada: o usuário cancelou (o processo é encerrado).
    """
    progredir = ao_progredir or _nada
    verificar = verificar_cancelamento or _nada
    comando = [_ffmpeg(), "-hide_banner", "-nostdin", "-y", "-loglevel", "error",
               "-progress", "pipe:1", "-nostats", *argumentos]
    # O log de erro vai para um arquivo: um PIPE cheio poderia travar o ffmpeg.
    with tempfile.TemporaryFile(mode="w+", encoding="utf-8", errors="replace") as log:
        processo = (criar_processo or subprocess.Popen)(
            comando, stdout=subprocess.PIPE, stderr=log, stdin=subprocess.DEVNULL, encoding="utf-8", errors="replace")
        cancelado = _vigiar_cancelamento(processo, verificar)
        try:
            for linha in processo.stdout:
                verificar()
                if duracao and linha.startswith("out_time_us="):
                    valor = linha.split("=", 1)[1].strip()
                    if valor.isdigit():
                        progredir(max(0.0, min(99.0, int(valor) / 1_000_000 / duracao * 100)))
            processo.wait()
        except BaseException:
            processo.kill()
            processo.wait()
            raise
        finally:
            cancelado["fim"].set()
        if cancelado["sim"]:
            verificar()  # levanta ConversaoCancelada (o vigia já encerrou o ffmpeg)
        if processo.returncode != 0:
            log.seek(0)
            detalhe = log.read().strip()[-300:]
            raise ErroMidia(f"O ffmpeg não conseguiu processar o arquivo. {detalhe}".strip())
    progredir(100)


def _vigiar_cancelamento(processo, verificar):
    """Encerra o ffmpeg assim que o usuário cancelar, mesmo que ele esteja "mudo".

    O laço de leitura só confere o cancelamento quando o ffmpeg escreve algo; travado lendo de um
    pendrive ou de um drive de rede, ele pode ficar muito tempo sem escrever. Este vigia confere
    a cada 0,3 s numa thread à parte.

    Returns:
        dict: ``{"sim": bool, "fim": threading.Event}``; acione ``fim`` para parar o vigia.
    """
    estado = {"sim": False, "fim": threading.Event()}

    def vigiar():
        while not estado["fim"].wait(_INTERVALO_VIGIA_S):
            try:
                verificar()
            except BaseException:  # noqa: BLE001 - qualquer sinal de cancelar encerra o ffmpeg
                estado["sim"] = True
                processo.kill()
                return

    threading.Thread(target=vigiar, daemon=True).start()
    return estado


def extrair_audio(caminho, destino, formato="mp3", ao_progredir=None, verificar_cancelamento=None,
                  executar=executar_ffmpeg, medir_duracao=duracao_da_midia):
    """Extrai a trilha de áudio de um vídeo local em MP3 ou M4A.

    Args:
        caminho (str): vídeo de entrada (.mp4, .mkv, .avi, .mov).
        destino (str): arquivo de áudio a ser criado.
        formato (str): "mp3" ou "m4a".
        ao_progredir (Callable[[float], None] | None): recebe o percentual (0-100).
        verificar_cancelamento (Callable[[], None] | None): levanta ``ConversaoCancelada``.
        executar (Callable): roda o ffmpeg; injetável para testes.
        medir_duracao (Callable[[str], float | None]): injetável para testes.

    Raises:
        ErroMidia: formato desconhecido, vídeo sem áudio ou falha do ffmpeg.
        ConversaoCancelada: o usuário cancelou.
    """
    if formato not in _CODECS_AUDIO:
        raise ErroMidia(f"Formato de áudio desconhecido: {formato}")
    executar(["-i", caminho, "-vn", "-map", "0:a:0", *_CODECS_AUDIO[formato], destino],
             medir_duracao(caminho), ao_progredir, verificar_cancelamento)


def comprimir_video(caminho, destino, perfil="medio", ao_progredir=None, verificar_cancelamento=None,
                    executar=executar_ffmpeg, medir_duracao=duracao_da_midia):
    """Recodifica o vídeo em H.264/AAC (MP4) com o CRF do perfil, para um arquivo menor.

    Args:
        caminho (str): vídeo de entrada.
        destino (str): MP4 a ser criado.
        perfil (str): chave de ``PERFIS_COMPRESSAO``.
        ao_progredir (Callable[[float], None] | None): recebe o percentual (0-100).
        verificar_cancelamento (Callable[[], None] | None): levanta ``ConversaoCancelada``.
        executar (Callable): roda o ffmpeg; injetável para testes.
        medir_duracao (Callable[[str], float | None]): injetável para testes.

    Returns:
        tuple[int, int]: (tamanho original em bytes, tamanho comprimido em bytes).

    Raises:
        ErroMidia: perfil desconhecido ou falha do ffmpeg.
        ConversaoCancelada: o usuário cancelou.
    """
    if perfil not in PERFIS_COMPRESSAO:
        raise ErroMidia(f"Perfil de compressão desconhecido: {perfil}")
    crf = PERFIS_COMPRESSAO[perfil][1]
    # "-vf scale" garante largura/altura pares (exigência do H.264 com yuv420p).
    executar(["-i", caminho, "-map", "0:v:0", "-map", "0:a?", "-c:v", "libx264", "-preset", "medium",
              "-crf", str(crf), "-pix_fmt", "yuv420p", "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2",
              "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", destino],
             medir_duracao(caminho), ao_progredir, verificar_cancelamento)
    return os.path.getsize(caminho), os.path.getsize(destino)


def cortar_trecho(caminho, destino, inicio, fim, ao_progredir=None, verificar_cancelamento=None,
                  executar=executar_ffmpeg, medir_duracao=duracao_da_midia):
    """Corta o trecho entre ``inicio`` e ``fim`` (recodificando, para o corte ser exato).

    Cortar sem recodificar (``-c copy``) é instantâneo, mas só corta em quadros-chave: o trecho
    poderia começar alguns segundos antes do pedido. Aqui a precisão vale mais que a velocidade.

    Args:
        caminho (str): vídeo ou áudio de entrada.
        destino (str): arquivo a ser criado (a extensão define o formato).
        inicio (str): tempo inicial (HH:MM:SS).
        fim (str): tempo final (HH:MM:SS).
        ao_progredir (Callable[[float], None] | None): recebe o percentual (0-100).
        verificar_cancelamento (Callable[[], None] | None): levanta ``ConversaoCancelada``.
        executar (Callable): roda o ffmpeg; injetável para testes.
        medir_duracao (Callable[[str], float | None]): injetável para testes.

    Raises:
        ErroMidia: tempos inválidos, fim antes do início, início depois do fim do arquivo, ou falha do ffmpeg.
        ConversaoCancelada: o usuário cancelou.
    """
    segundo_inicial, segundo_final = validar_intervalo_de_tempo(inicio, fim)
    duracao = medir_duracao(caminho)
    if duracao is not None and segundo_inicial >= duracao:
        raise ErroMidia(f"O arquivo tem só {formatar_tempo(duracao)}; o início {inicio} fica depois do fim.")
    if duracao is not None:
        segundo_final = min(segundo_final, duracao)
    codecs = _CODECS_CORTE.get(os.path.splitext(destino)[1].lower(), [])
    executar(["-ss", f"{segundo_inicial:.3f}", "-i", caminho, "-t", f"{segundo_final - segundo_inicial:.3f}",
              "-map", "0", "-map", "-0:d?", "-map", "-0:s?", *codecs, destino],
             segundo_final - segundo_inicial, ao_progredir, verificar_cancelamento)


def validar_intervalo_de_tempo(inicio, fim):
    """Valida o par início/fim digitado pelo usuário.

    Args:
        inicio (str): tempo inicial (HH:MM:SS).
        fim (str): tempo final (HH:MM:SS).

    Returns:
        tuple[float, float]: (início, fim) em segundos.

    Raises:
        ErroMidia: tempo inválido ou fim menor/igual ao início.
    """
    segundo_inicial, segundo_final = interpretar_tempo(inicio), interpretar_tempo(fim)
    if segundo_final <= segundo_inicial:
        raise ErroMidia("O tempo final precisa ser maior que o tempo inicial.")
    return segundo_inicial, segundo_final


def _nome_base(caminho):
    return os.path.splitext(os.path.basename(caminho))[0]


class ProcessadorMidiaEmLote(ProcessadorEmLote):
    """Aplica uma ferramenta de mídia a vários arquivos, salvando em ``pasta_saida``."""

    def __init__(self, pasta_saida, extrair=extrair_audio, comprimir=comprimir_video, cortar=cortar_trecho):
        """
        Args:
            pasta_saida (str): pasta onde os resultados são salvos.
            extrair (Callable): função de extração; injetável para testes.
            comprimir (Callable): função de compressão; injetável para testes.
            cortar (Callable): função de corte; injetável para testes.
        """
        super().__init__(pasta_saida)
        self._extrair, self._comprimir, self._cortar = extrair, comprimir, cortar

    def extrair_audios(self, arquivos, formato="mp3", ao_progredir=None, ao_iniciar_item=None):
        """Extrai o áudio de cada vídeo.

        Returns:
            tuple[list[ItemProcessado], list[tuple[str, str]]]: (sucessos, falhas).

        Raises:
            ConversaoCancelada: o usuário cancelou.
        """
        def funcao(origem, temp, progredir, verificar):
            destino = os.path.join(temp, f"{_nome_base(origem)}.{formato}")
            self._extrair(origem, destino, formato, ao_progredir=progredir, verificar_cancelamento=verificar)
            return destino, "", ""

        return self.processar(arquivos, funcao, ao_progredir, ao_iniciar_item)

    def comprimir_videos(self, arquivos, perfil="medio", ao_progredir=None, ao_iniciar_item=None):
        """Comprime cada vídeo; se a cópia não ficar menor, ela é descartada com aviso.

        Returns:
            tuple[list[ItemProcessado], list[tuple[str, str]]]: (sucessos, falhas).

        Raises:
            ConversaoCancelada: o usuário cancelou.
        """
        def funcao(origem, temp, progredir, verificar):
            destino = os.path.join(temp, f"{_nome_base(origem)} (comprimido).mp4")
            antes, depois = self._comprimir(origem, destino, perfil, ao_progredir=progredir,
                                            verificar_cancelamento=verificar)
            if depois >= antes:
                return None, "", "o vídeo já estava bem comprimido, nenhuma cópia gerada"
            return destino, f"antes {formatar_tamanho(antes)} → depois {formatar_tamanho(depois)}", ""

        return self.processar(arquivos, funcao, ao_progredir, ao_iniciar_item)

    def cortar_trechos(self, arquivos, inicio, fim, ao_progredir=None, ao_iniciar_item=None):
        """Corta o mesmo trecho (início/fim) de cada arquivo.

        Returns:
            tuple[list[ItemProcessado], list[tuple[str, str]]]: (sucessos, falhas).

        Raises:
            ErroMidia: tempos inválidos (antes de começar).
            ConversaoCancelada: o usuário cancelou.
        """
        segundo_inicial, segundo_final = validar_intervalo_de_tempo(inicio, fim)
        rotulo = f"{formatar_tempo(segundo_inicial)}-{formatar_tempo(segundo_final)}".replace(":", ".")

        def funcao(origem, temp, progredir, verificar):
            extensao = os.path.splitext(origem)[1].lower()
            destino = os.path.join(temp, f"{_nome_base(origem)} (trecho {rotulo}){extensao}")
            self._cortar(origem, destino, inicio, fim, ao_progredir=progredir, verificar_cancelamento=verificar)
            return destino, "", ""

        return self.processar(arquivos, funcao, ao_progredir, ao_iniciar_item)


# --------------------------------------------------------------- prévia do corte

TIMEOUT_QUADRO_S = 20


def e_video(caminho):
    """Diz se o arquivo é um vídeo (pela extensão); áudios não têm quadro para mostrar.

    Args:
        caminho (str): arquivo.

    Returns:
        bool: True para .mp4, .mkv, .avi e .mov.
    """
    return f"*{os.path.splitext(caminho)[1].lower()}" in EXTENSOES_VIDEO


def extrair_quadro(caminho, segundo, largura=320, executar=subprocess.run):
    """Tira uma "foto" (PNG) do vídeo no instante pedido, para a prévia do corte.

    Args:
        caminho (str): vídeo.
        segundo (float): instante do quadro.
        largura (int): largura da imagem em pixels (a altura segue a proporção).
        executar (Callable[..., subprocess.CompletedProcess]): injetável para testes.

    Returns:
        bytes: a imagem PNG.

    Raises:
        ErroMidia: o ffmpeg não conseguiu ler o quadro (arquivo sem vídeo, instante depois do fim...).
    """
    comando = [_ffmpeg(), "-hide_banner", "-nostdin", "-loglevel", "error", "-ss", f"{max(0.0, segundo):.3f}",
               "-i", caminho, "-frames:v", "1", "-vf", f"scale={largura}:-2",
               "-f", "image2pipe", "-c:v", "png", "-"]
    try:
        resultado = executar(comando, capture_output=True, stdin=subprocess.DEVNULL, timeout=TIMEOUT_QUADRO_S)
    except subprocess.TimeoutExpired as erro:
        raise ErroMidia("O vídeo demorou demais para responder.") from erro
    if resultado.returncode != 0 or not resultado.stdout:
        raise ErroMidia("Não foi possível ler um quadro deste vídeo.")
    return resultado.stdout


def ffplay_disponivel():
    """Diz se o ``ffplay`` (player que acompanha o ffmpeg) está instalado.

    Returns:
        bool: True se encontrado no PATH.
    """
    return shutil.which("ffplay") is not None


def tocar_trecho(caminho, inicio, fim, abrir=None):
    """Abre o ``ffplay`` tocando só o trecho escolhido, numa janela própria que fecha sozinha no fim.

    O ``-ss`` do ffplay só pula até o quadro-chave anterior (que pode estar vários segundos antes)
    e começa a tocar dali. Os filtros ``trim``/``atrim`` descartam o que vem antes do início exato
    e param no fim exato, então o que aparece é exatamente o que vai ser cortado.

    Args:
        caminho (str): vídeo ou áudio.
        inicio (str): tempo inicial (HH:MM:SS).
        fim (str): tempo final (HH:MM:SS).
        abrir (Callable[..., subprocess.Popen] | None): injetável para testes; None = ``subprocess.Popen``
            do momento da chamada (no Windows, a versão sem janela de console).

    Returns:
        subprocess.Popen: o processo do player (para poder fechá-lo).

    Raises:
        ErroMidia: tempos inválidos.
        FileNotFoundError: ffplay não instalado.
    """
    segundo_inicial, segundo_final = validar_intervalo_de_tempo(inicio, fim)
    ffplay = shutil.which("ffplay")
    if ffplay is None:
        raise FileNotFoundError("ffplay não encontrado no computador.")
    comando = [ffplay, "-hide_banner", "-loglevel", "error", "-autoexit",
               "-window_title", f"Prévia do corte: {formatar_tempo(segundo_inicial)} a {formatar_tempo(segundo_final)}",
               "-x", "640", "-y", "360", "-ss", f"{segundo_inicial:.3f}",
               "-vf", f"trim=start={segundo_inicial:.3f}:end={segundo_final:.3f},setpts=PTS-STARTPTS",
               "-af", f"atrim=start={segundo_inicial:.3f}:end={segundo_final:.3f},asetpts=PTS-STARTPTS",
               caminho]
    return (abrir or subprocess.Popen)(comando, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                       stderr=subprocess.DEVNULL)
