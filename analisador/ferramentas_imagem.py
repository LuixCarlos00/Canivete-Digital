"""Ferramentas de imagem (converter formato, comprimir e redimensionar), sem interface gráfica.

As funções seguem o padrão das ferramentas de PDF: recebem caminhos e os callbacks opcionais
``ao_progredir(percentual)`` e ``verificar_cancelamento()``. Erros que o usuário precisa ver
saem como ``ErroImagem``, já com mensagem em português claro.
"""

import os

from PIL import Image, ImageOps, UnidentifiedImageError

from .lote import ProcessadorEmLote
from .utils import formatar_tamanho

# Formato de saída -> (extensão, nome do formato no Pillow).
FORMATOS_SAIDA = {
    "jpg": (".jpg", "JPEG"),
    "png": (".png", "PNG"),
    "webp": (".webp", "WEBP"),
    "bmp": (".bmp", "BMP"),
    "ico": (".ico", "ICO"),
}

EXTENSOES_IMAGEM = ("*.jpg", "*.jpeg", "*.png", "*.webp", "*.bmp", "*.ico")

CONVERTER = "converter"
COMPRIMIR = "comprimir"

# Formatos que não guardam transparência: o fundo transparente vira branco.
_SEM_TRANSPARENCIA = ("JPEG",)
# O ICO só aceita até 256 px; o Pillow gera os tamanhos menores a partir da imagem.
_TAMANHOS_ICO = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]

AVISO_SEM_GANHO = "a imagem já estava otimizada, nenhuma cópia gerada"
GANHO_MINIMO_COMPRESSAO = 0.05


class ErroImagem(Exception):
    """Problema com uma imagem; ``str(erro)`` é a mensagem para o usuário."""


def _nada(*_args):
    """Callback vazio, usado quando quem chama não quer progresso/cancelamento."""


def arquivo_e_imagem(caminho):
    """Diz se o arquivo tem extensão de imagem aceita (sem diferenciar maiúsculas).

    Args:
        caminho (str): arquivo.

    Returns:
        bool: True se a extensão está em ``EXTENSOES_IMAGEM``.
    """
    return f"*{os.path.splitext(caminho)[1].lower()}" in EXTENSOES_IMAGEM


def validar_qualidade(qualidade):
    """Garante que a qualidade está entre 1 e 100.

    Args:
        qualidade (int): qualidade JPEG/WEBP desejada.

    Returns:
        int: a própria qualidade.

    Raises:
        ErroImagem: fora da faixa ou não numérica.
    """
    try:
        valor = int(qualidade)
    except (TypeError, ValueError) as erro:
        raise ErroImagem("A qualidade deve ser um número de 1 a 100.") from erro
    if not 1 <= valor <= 100:
        raise ErroImagem("A qualidade deve ser um número de 1 a 100.")
    return valor


def interpretar_largura_maxima(texto):
    """Converte o texto da largura máxima em número (vazio = não redimensionar).

    Args:
        texto (str | int | None): ex.: "1080".

    Returns:
        int | None: largura em pixels, ou None.

    Raises:
        ErroImagem: texto não numérico ou menor que 1.
    """
    if texto is None or str(texto).strip() == "":
        return None
    try:
        largura = int(str(texto).strip())
    except ValueError as erro:
        raise ErroImagem("A largura máxima deve ser um número inteiro de pixels (ex.: 1080).") from erro
    if largura < 1:
        raise ErroImagem("A largura máxima deve ser maior que zero.")
    return largura


def _abrir(caminho):
    """Abre a imagem já girada como o usuário a vê (EXIF) e carregada na memória."""
    nome = os.path.basename(caminho)
    if not os.path.isfile(caminho):
        raise ErroImagem(f"Arquivo não encontrado: {nome}")
    try:
        with Image.open(caminho) as original:
            formato = original.format
            imagem = ImageOps.exif_transpose(original)
            imagem.load()
    except Image.DecompressionBombError as erro:
        raise ErroImagem(f"{nome}: A imagem é grande demais para ser aberta com segurança.") from erro
    except (UnidentifiedImageError, OSError, ValueError) as erro:
        raise ErroImagem(f"{nome}: Não foi possível abrir esta imagem.") from erro
    # MPO = JPEG com várias imagens (comum em fotos de celular): salva como JPEG normal.
    return imagem, "JPEG" if formato == "MPO" else formato


def _preparar_modo(imagem, formato_pillow):
    """Ajusta o modo de cor ao formato de destino (ex.: JPEG não tem transparência)."""
    if imagem.mode.startswith("I"):  # 16/32 bits por canal (ex.: PNG de 16 bits): reduz para 8 bits
        imagem = imagem.point(lambda v: v / 256).convert("L")
    if formato_pillow in _SEM_TRANSPARENCIA:
        if imagem.mode in ("RGBA", "LA", "P"):
            imagem = imagem.convert("RGBA")
            fundo = Image.new("RGB", imagem.size, "white")
            fundo.paste(imagem, mask=imagem.getchannel("A"))
            return fundo
        return imagem.convert("RGB") if imagem.mode != "RGB" else imagem
    if imagem.mode not in ("RGB", "RGBA", "L", "LA", "P"):
        return imagem.convert("RGBA")
    return imagem


def _redimensionar(imagem, largura_maxima):
    """Reduz proporcionalmente se a imagem for mais larga que o limite (nunca aumenta)."""
    if not largura_maxima or imagem.width <= largura_maxima:
        return imagem
    altura = max(1, round(imagem.height * largura_maxima / imagem.width))
    return imagem.resize((largura_maxima, altura), Image.Resampling.LANCZOS)


def _opcoes_salvar(formato_pillow, qualidade):
    if formato_pillow in ("JPEG", "WEBP"):
        opcoes = {"quality": qualidade if qualidade is not None else 90}
        return {**opcoes, "optimize": True} if formato_pillow == "JPEG" else {**opcoes, "method": 6}
    if formato_pillow == "PNG":
        return {"optimize": True}  # PNG não tem perda: a qualidade não se aplica
    if formato_pillow == "ICO":
        return {"sizes": _TAMANHOS_ICO}
    return {}


def processar_imagem(caminho, destino, formato=None, qualidade=None, largura_maxima=None,
                     ao_progredir=None, verificar_cancelamento=None):
    """Converte e/ou comprime uma imagem, gravando o resultado em ``destino``.

    Args:
        caminho (str): imagem de entrada (nunca é alterada).
        destino (str): arquivo a ser criado.
        formato (str | None): chave de ``FORMATOS_SAIDA``; None = mesmo formato da entrada.
        qualidade (int | None): 1-100, vale para JPG e WEBP; None = padrão (90).
        largura_maxima (int | None): reduz proporcionalmente até essa largura; None = mantém.
        ao_progredir (Callable[[float], None] | None): recebe o percentual (0-100).
        verificar_cancelamento (Callable[[], None] | None): levanta ``ConversaoCancelada``.

    Returns:
        tuple[int, int]: (tamanho original em bytes, tamanho gerado em bytes).

    Raises:
        ErroImagem: imagem ilegível, formato ou parâmetros inválidos.
        ConversaoCancelada: o usuário cancelou.
    """
    progredir = ao_progredir or _nada
    verificar = verificar_cancelamento or _nada
    if qualidade is not None:
        qualidade = validar_qualidade(qualidade)
    verificar()
    imagem, formato_original = _abrir(caminho)
    if formato is None:
        formato_pillow = formato_original or "PNG"
    elif formato in FORMATOS_SAIDA:
        formato_pillow = FORMATOS_SAIDA[formato][1]
    else:
        raise ErroImagem(f"Formato de saída desconhecido: {formato}")
    progredir(30)
    perfil_cor = imagem.info.get("icc_profile")
    try:
        imagem = _preparar_modo(_redimensionar(imagem, largura_maxima), formato_pillow)
    except (OSError, ValueError) as erro:
        raise ErroImagem(f"{os.path.basename(caminho)}: Não foi possível converter esta imagem.") from erro
    progredir(60)
    verificar()
    opcoes = _opcoes_salvar(formato_pillow, qualidade)
    if perfil_cor and formato_pillow in ("JPEG", "PNG", "WEBP"):
        opcoes["icc_profile"] = perfil_cor  # mantém as cores de fotos em Display P3 (iPhone)
    try:
        imagem.save(destino, format=formato_pillow, **opcoes)
    except (OSError, ValueError) as erro:
        if os.path.exists(destino):
            os.remove(destino)
        raise ErroImagem(f"{os.path.basename(caminho)}: Não foi possível salvar a imagem.") from erro
    progredir(100)
    return os.path.getsize(caminho), os.path.getsize(destino)


def _formato_pela_extensao(caminho):
    """Formato de saída a partir da extensão (o arquivo gerado bate com o nome, mesmo que o original minta)."""
    extensao = os.path.splitext(caminho)[1].lower().lstrip(".")
    return "jpg" if extensao == "jpeg" else extensao


def _ficou_menor(gerado, original):
    """True se a imagem gerada tem dimensões menores (redimensionar já é o objetivo, mesmo sem ganho de peso)."""
    # Compara a área: a rotação EXIF troca largura e altura, mas não muda a quantidade de pixels.
    with Image.open(gerado) as a, Image.open(original) as b:
        return a.width * a.height < b.width * b.height


class ProcessadorImagensEmLote(ProcessadorEmLote):
    """Converte ou comprime várias imagens, salvando os resultados em ``pasta_saida``."""

    def converter(self, arquivos, formato, ao_progredir=None, ao_iniciar_item=None):
        """Converte todas as imagens para ``formato``.

        Args:
            arquivos (list[str]): imagens de entrada.
            formato (str): chave de ``FORMATOS_SAIDA``.
            ao_progredir (Callable[[float], None] | None): progresso do item atual.
            ao_iniciar_item (Callable[[int, int, str], None] | None): (índice, total, arquivo).

        Returns:
            tuple[list[ItemProcessado], list[tuple[str, str]]]: (sucessos, falhas).

        Raises:
            ErroImagem: formato desconhecido (antes de começar).
            ConversaoCancelada: o usuário cancelou.
        """
        if formato not in FORMATOS_SAIDA:
            raise ErroImagem(f"Formato de saída desconhecido: {formato}")

        def funcao(origem, temp, progredir, verificar):
            nome = os.path.splitext(os.path.basename(origem))[0] + FORMATOS_SAIDA[formato][0]
            destino = os.path.join(temp, nome)
            processar_imagem(origem, destino, formato=formato,
                             ao_progredir=progredir, verificar_cancelamento=verificar)
            return destino, "", ""

        return self.processar(arquivos, funcao, ao_progredir, ao_iniciar_item)

    def comprimir(self, arquivos, qualidade=80, largura_maxima=None, ao_progredir=None, ao_iniciar_item=None):
        """Gera cópias menores das imagens (qualidade e/ou largura máxima), no mesmo formato.

        Cópias que ficariam praticamente do mesmo tamanho (menos de 5% de ganho) e sem
        redimensionamento são descartadas, com aviso.

        Args:
            arquivos (list[str]): imagens de entrada.
            qualidade (int): 1-100 (vale para JPG e WEBP).
            largura_maxima (int | None): largura máxima em pixels; None = não redimensiona.
            ao_progredir (Callable[[float], None] | None): progresso do item atual.
            ao_iniciar_item (Callable[[int, int, str], None] | None): (índice, total, arquivo).

        Returns:
            tuple[list[ItemProcessado], list[tuple[str, str]]]: (sucessos, falhas).

        Raises:
            ErroImagem: qualidade inválida (antes de começar).
            ConversaoCancelada: o usuário cancelou.
        """
        qualidade = validar_qualidade(qualidade)

        def funcao(origem, temp, progredir, verificar):
            base = os.path.splitext(os.path.basename(origem))[0]
            formato = _formato_pela_extensao(origem)
            destino = os.path.join(temp, f"{base} (comprimida){FORMATOS_SAIDA[formato][0]}")
            antes, depois = processar_imagem(origem, destino, formato=formato, qualidade=qualidade,
                                             largura_maxima=largura_maxima,
                                             ao_progredir=progredir, verificar_cancelamento=verificar)
            if depois > antes * (1 - GANHO_MINIMO_COMPRESSAO) and not _ficou_menor(destino, origem):
                return None, "", AVISO_SEM_GANHO
            return destino, f"antes {formatar_tamanho(antes)} → depois {formatar_tamanho(depois)}", ""

        return self.processar(arquivos, funcao, ao_progredir, ao_iniciar_item)
