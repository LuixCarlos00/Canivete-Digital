"""OCR: reconhece o texto de PDFs escaneados e de fotos de documentos.

Usa o motor Tesseract que já vem dentro do PyMuPDF: não é preciso instalar programa nenhum. Ele só
precisa do arquivo de cada idioma (``por.traineddata``, ~2 MB), baixado na primeira vez e guardado
na pasta do app (``tessdata``). Se o Tesseract do sistema estiver instalado (``TESSDATA_PREFIX``),
os idiomas dele também servem.
"""

import os
import urllib.request

import pymupdf

from .ferramentas_pdf import ErroDocumento, abrir_pdf

IDIOMAS = {
    "por": "Português",
    "eng": "Inglês",
    "por+eng": "Português + Inglês",
}
DPI_OCR = 300  # resolução recomendada pelo Tesseract: abaixo disso letras pequenas se perdem
MINIMO_CARACTERES_TEXTO = 20  # página com menos texto que isso é tratada como escaneada
URL_IDIOMA = "https://github.com/tesseract-ocr/tessdata_fast/raw/main/{}.traineddata"
TIMEOUT_DOWNLOAD_S = 60

EXTENSOES_OCR = ("*.pdf", "*.png", "*.jpg", "*.jpeg", "*.tif", "*.tiff", "*.bmp", "*.webp")

SAIDA_PDF = "pdf"
SAIDA_TEXTO = "txt"


def _nada(*_args):
    """Callback vazio."""


def pasta_idiomas_padrao():
    """Pasta onde os arquivos de idioma baixados ficam (dentro da pasta do app).

    Returns:
        str: caminho da pasta ``tessdata``.
    """
    from . import config

    return os.path.join(config.pasta_da_aplicacao(), "tessdata")


def _idiomas_do_codigo(idioma):
    if idioma not in IDIOMAS:
        raise ErroDocumento(f"Idioma de OCR desconhecido: {idioma}")
    return idioma.split("+")


def garantir_idiomas(idioma, pasta=None, baixar=None):
    """Garante que os arquivos do idioma existem, baixando o que faltar (só na primeira vez).

    Args:
        idioma (str): chave de ``IDIOMAS`` (ex.: "por+eng").
        pasta (str | None): onde guardar (padrão: ``pasta_idiomas_padrao()``).
        baixar (Callable[[str, str], None] | None): baixa (url, destino); injetável para testes.

    Returns:
        str: a pasta com os arquivos de idioma (a ser passada ao Tesseract).

    Raises:
        ErroDocumento: sem internet ou falha no download (com orientação clara).
    """
    pasta = pasta or pasta_idiomas_padrao()
    sistema = os.environ.get("TESSDATA_PREFIX")
    codigos = _idiomas_do_codigo(idioma)
    if sistema and all(os.path.exists(os.path.join(sistema, f"{c}.traineddata")) for c in codigos):
        return sistema
    os.makedirs(pasta, exist_ok=True)
    for codigo in codigos:
        destino = os.path.join(pasta, f"{codigo}.traineddata")
        if os.path.exists(destino):
            continue
        parcial = f"{destino}.baixando"
        try:
            (baixar or _baixar)(URL_IDIOMA.format(codigo), parcial)
            os.replace(parcial, destino)  # só vira o arquivo final quando o download termina inteiro
        except OSError as erro:
            if os.path.exists(parcial):
                os.remove(parcial)
            raise ErroDocumento(
                f"Na primeira vez o OCR baixa o idioma {IDIOMAS.get(codigo, codigo)} (cerca de 2 MB), "
                f"mas o download falhou. Verifique a internet e tente de novo.\n\nDetalhe técnico: {erro}"
            ) from erro
    return pasta


def _baixar(url, destino):
    pedido = urllib.request.Request(url, headers={"User-Agent": "Canivete Digital"})
    with urllib.request.urlopen(pedido, timeout=TIMEOUT_DOWNLOAD_S) as resposta, open(destino, "wb") as arquivo:
        while True:
            bloco = resposta.read(64 * 1024)
            if not bloco:
                break
            arquivo.write(bloco)


def _pagina_tem_texto(pagina):
    return len(pagina.get_text().strip()) >= MINIMO_CARACTERES_TEXTO


def _ocr_de_pixmap(pixmap, idioma, tessdata):
    """Reconhece o texto de uma imagem e devolve um PDF de 1 página (imagem + texto invisível por cima)."""
    if pixmap.alpha:
        pixmap = pymupdf.Pixmap(pixmap, 0)  # o OCR não aceita transparência
    if pixmap.colorspace and pixmap.colorspace.n not in (1, 3):
        pixmap = pymupdf.Pixmap(pymupdf.csRGB, pixmap)
    return pymupdf.open("pdf", pixmap.pdfocr_tobytes(language=idioma, tessdata=tessdata))


def ocr_arquivo(caminho, destino, saida=SAIDA_PDF, idioma="por", tessdata=None,
                ao_progredir=None, verificar_cancelamento=None):
    """Reconhece o texto de um PDF escaneado ou de uma imagem.

    PDF: só as páginas sem texto passam pelo OCR; as que já têm texto são mantidas como estão.

    Args:
        caminho (str): PDF ou imagem (PNG, JPG, TIFF, BMP, WEBP).
        destino (str): arquivo a ser criado (.pdf pesquisável ou .txt).
        saida (str): ``SAIDA_PDF`` (PDF onde dá para buscar e copiar o texto) ou ``SAIDA_TEXTO``.
        idioma (str): chave de ``IDIOMAS``.
        tessdata (str | None): pasta dos idiomas (padrão: baixa/usa a do app).
        ao_progredir (Callable[[float], None] | None): recebe o percentual (0-100).
        verificar_cancelamento (Callable[[], None] | None): levanta ``ConversaoCancelada``.

    Returns:
        int: quantas páginas passaram pelo OCR.

    Raises:
        ErroDocumento: arquivo ilegível, idioma indisponível ou falha do OCR.
        ConversaoCancelada: o usuário cancelou.
    """
    progredir = ao_progredir or _nada
    verificar = verificar_cancelamento or _nada
    if saida not in (SAIDA_PDF, SAIDA_TEXTO):
        raise ErroDocumento(f"Saída desconhecida: {saida}")
    verificar()
    tessdata = tessdata or garantir_idiomas(idioma)
    nome = os.path.basename(caminho)
    e_pdf = caminho.lower().endswith(".pdf")
    if e_pdf:
        origem = abrir_pdf(caminho)
    else:
        if not os.path.isfile(caminho):
            raise ErroDocumento(f"Arquivo não encontrado: {nome}")
        try:
            origem = pymupdf.open(caminho)  # a imagem vira um "documento" de 1 página
            origem.load_page(0)  # a imagem só é lida de verdade aqui: arquivo corrompido falha agora
        except Exception as erro:  # noqa: BLE001 - o MuPDF tem erros próprios para cada formato inválido
            raise ErroDocumento(f"{nome}: Não foi possível abrir esta imagem.") from erro
    reconhecidas, textos = 0, []
    try:
        with pymupdf.open() as resultado:
            for numero, pagina in enumerate(origem, start=1):
                verificar()
                if e_pdf and _pagina_tem_texto(pagina):
                    resultado.insert_pdf(origem, from_page=numero - 1, to_page=numero - 1)
                else:
                    try:
                        with _ocr_de_pixmap(pagina.get_pixmap(dpi=DPI_OCR), idioma, tessdata) as pagina_ocr:
                            resultado.insert_pdf(pagina_ocr)
                    except RuntimeError as erro:
                        raise ErroDocumento(f"{nome}: o OCR falhou na página {numero}. Detalhe técnico: {erro}") \
                            from erro
                    reconhecidas += 1
                textos.append(resultado[-1].get_text("text", sort=True).strip())
                progredir(numero / origem.page_count * 95)
            verificar()
            if saida == SAIDA_PDF:
                resultado.save(destino, garbage=3, deflate=True)
            else:
                with open(destino, "w", encoding="utf-8") as arquivo:
                    if len(textos) == 1:
                        arquivo.write(textos[0] + "\n")
                    else:
                        arquivo.write("\n\n".join(f"===== Página {i} =====\n{t}" for i, t in enumerate(textos, 1)) + "\n")
    finally:
        origem.close()
    progredir(100)
    return reconhecidas
