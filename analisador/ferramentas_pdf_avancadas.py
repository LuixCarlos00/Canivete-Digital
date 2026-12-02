"""Ferramentas de PDF da fase 1: texto, imagens, organizar páginas, metadados e comparação.

Mesmo contrato das outras ferramentas: caminhos de entrada e saída, callbacks opcionais
``ao_progredir(percentual)`` e ``verificar_cancelamento()``, e ``ErroDocumento`` com mensagem
em português claro. O PDF original nunca é alterado.
"""

import difflib
import os
from dataclasses import dataclass, field
from datetime import datetime

import pymupdf

from .ferramentas_pdf import ErroDocumento, abrir_pdf

# Abaixo disso o "texto" de uma página costuma ser só número de página/cabeçalho: ela é tratada como escaneada.
MINIMO_CARACTERES_TEXTO = 20


def _nada(*_args):
    """Callback vazio."""


def _largura(total):
    return max(2, len(str(total)))


# ---------------------------------------------------------------- PDF para texto

def pdf_para_texto(caminho, destino, separar_paginas=True, ao_progredir=None, verificar_cancelamento=None):
    """Salva o texto do PDF num .txt, na ordem de leitura (colunas e blocos ordenados).

    Args:
        caminho (str): PDF de entrada.
        destino (str): .txt a ser criado (UTF-8).
        separar_paginas (bool): escreve "===== Página N =====" antes de cada página.
        ao_progredir (Callable[[float], None] | None): recebe o percentual (0-100).
        verificar_cancelamento (Callable[[], None] | None): levanta ``ConversaoCancelada``.

    Returns:
        int: quantas páginas não tinham texto (provavelmente escaneadas: use o OCR).

    Raises:
        ErroDocumento: PDF ilegível ou protegido.
        ConversaoCancelada: o usuário cancelou.
    """
    progredir = ao_progredir or _nada
    verificar = verificar_cancelamento or _nada
    partes, sem_texto = [], 0
    with abrir_pdf(caminho) as doc:
        for numero, pagina in enumerate(doc, start=1):
            verificar()
            texto = pagina.get_text("text", sort=True).strip()  # sort: ordem de leitura, não a do arquivo
            if len(texto) < MINIMO_CARACTERES_TEXTO:
                sem_texto += 1
            partes.append(f"===== Página {numero} =====\n{texto}" if separar_paginas else texto)
            progredir(numero / doc.page_count * 100)
    with open(destino, "w", encoding="utf-8") as arquivo:
        arquivo.write("\n\n".join(partes).strip() + "\n")
    return sem_texto


# ---------------------------------------------------------------- extrair imagens

TAMANHO_MINIMO_IMAGEM = 64  # px: menores que isso costumam ser ícones, marcadores e enfeites


def extrair_imagens(caminho, pasta_saida, ignorar_pequenas=True, ao_progredir=None, verificar_cancelamento=None):
    """Salva as imagens que estão dentro do PDF, no formato original sempre que possível.

    Imagens repetidas (ex.: o logotipo em todas as páginas) são salvas uma vez só.

    Args:
        caminho (str): PDF de entrada.
        pasta_saida (str): pasta onde as imagens serão criadas (criada se não existir).
        ignorar_pequenas (bool): pula imagens com menos de ``TAMANHO_MINIMO_IMAGEM`` px de lado.
        ao_progredir (Callable[[float], None] | None): recebe o percentual (0-100).
        verificar_cancelamento (Callable[[], None] | None): levanta ``ConversaoCancelada``.

    Returns:
        list[str]: imagens criadas (ex.: "pagina 03 - imagem 1.jpeg").

    Raises:
        ErroDocumento: PDF ilegível ou protegido.
        ConversaoCancelada: o usuário cancelou.
    """
    progredir = ao_progredir or _nada
    verificar = verificar_cancelamento or _nada
    os.makedirs(pasta_saida, exist_ok=True)
    salvas, vistas = [], set()
    with abrir_pdf(caminho) as doc:
        largura = _largura(doc.page_count)
        for numero, pagina in enumerate(doc, start=1):
            contador = 0
            for info in pagina.get_images(full=True):
                verificar()
                xref, smask, largura_img, altura_img = info[0], info[1], info[2], info[3]
                if xref in vistas:
                    continue
                vistas.add(xref)
                if ignorar_pequenas and min(largura_img, altura_img) < TAMANHO_MINIMO_IMAGEM:
                    continue
                contador += 1
                base = os.path.join(pasta_saida, f"pagina {numero:0{largura}d} - imagem {contador}")
                salvas.append(_salvar_imagem(doc, xref, smask, base))
            progredir(numero / doc.page_count * 100)
    return salvas


def _salvar_imagem(doc, xref, smask, base):
    """Salva a imagem ``xref``; com transparência (smask) ou em formato que ninguém abre, vira PNG."""
    dados = doc.extract_image(xref)
    extensao = dados.get("ext", "png")
    if not smask and extensao in ("jpeg", "jpg", "png", "bmp", "gif", "tiff"):
        destino = f"{base}.{'jpg' if extensao == 'jpeg' else extensao}"
        with open(destino, "wb") as arquivo:
            arquivo.write(dados["image"])
        return destino
    imagem = pymupdf.Pixmap(doc, xref)
    if smask:
        imagem = pymupdf.Pixmap(imagem, pymupdf.Pixmap(doc, smask))  # junta a transparência
    if imagem.colorspace and imagem.colorspace.n > 3:  # CMYK: PNG não aceita
        imagem = pymupdf.Pixmap(pymupdf.csRGB, imagem)
    destino = f"{base}.png"
    imagem.save(destino)
    return destino


# --------------------------------------------------------------- organizar páginas

def resumo_das_paginas(caminho, palavras=8):
    """Uma descrição curta de cada página (ajuda a reconhecer a página na lista).

    Args:
        caminho (str): PDF.
        palavras (int): quantas palavras do começo do texto mostrar.

    Returns:
        list[str]: ex.: ["Contrato de prestação de serviços entre as partes…", "(sem texto)"].

    Raises:
        ErroDocumento: PDF ilegível ou protegido.
    """
    resumos = []
    with abrir_pdf(caminho) as doc:
        for pagina in doc:
            texto = pagina.get_text("text", sort=True).split()
            resumos.append(" ".join(texto[:palavras]) + ("…" if len(texto) > palavras else "") if texto
                           else "(sem texto)")
    return resumos


def miniatura_da_pagina(caminho, indice, largura=180):
    """Imagem PNG pequena de uma página (prévia na tela).

    Args:
        caminho (str): PDF.
        indice (int): página, a partir de 0.
        largura (int): largura da imagem em px.

    Returns:
        bytes: PNG.

    Raises:
        ErroDocumento: PDF ilegível, protegido ou página inexistente.
    """
    with abrir_pdf(caminho) as doc:
        if not 0 <= indice < doc.page_count:
            raise ErroDocumento(f"O arquivo tem {doc.page_count} páginas; a página {indice + 1} não existe.")
        pagina = doc[indice]
        escala = largura / max(1, pagina.rect.width)
        return pagina.get_pixmap(matrix=pymupdf.Matrix(escala, escala)).tobytes("png")


def organizar_paginas(caminho, destino, ordem, ao_progredir=None, verificar_cancelamento=None):
    """Monta um PDF novo com as páginas na ordem pedida: repetir duplica, deixar de fora exclui.

    Args:
        caminho (str): PDF de entrada.
        destino (str): PDF a ser criado.
        ordem (list[int]): páginas (a partir de 1), na ordem final. Ex.: [3, 1, 1, 2].
        ao_progredir (Callable[[float], None] | None): recebe o percentual (0-100).
        verificar_cancelamento (Callable[[], None] | None): levanta ``ConversaoCancelada``.

    Raises:
        ErroDocumento: lista vazia, página inexistente, PDF ilegível ou protegido.
        ConversaoCancelada: o usuário cancelou.
    """
    if not ordem:
        raise ErroDocumento("O PDF precisa ficar com pelo menos uma página.")
    progredir = ao_progredir or _nada
    verificar = verificar_cancelamento or _nada
    with abrir_pdf(caminho) as doc:
        fora = next((p for p in ordem if not 1 <= p <= doc.page_count), None)
        if fora is not None:
            raise ErroDocumento(f"O arquivo tem {doc.page_count} páginas; a página {fora} não existe.")
        with pymupdf.open() as novo:
            for feitas, numero in enumerate(ordem, start=1):
                verificar()
                novo.insert_pdf(doc, from_page=numero - 1, to_page=numero - 1)
                progredir(feitas / len(ordem) * 90)
            verificar()
            novo.set_metadata(doc.metadata or {})
            novo.save(destino, garbage=3, deflate=True)
    progredir(100)


# --------------------------------------------------------------------- metadados

CAMPOS_EDITAVEIS = {"title": "Título", "author": "Autor", "subject": "Assunto", "keywords": "Palavras-chave"}


@dataclass
class InfoPdf:
    """Propriedades de um PDF.

    Attributes:
        campos (dict[str, str]): os editáveis (``CAMPOS_EDITAVEIS``): título, autor, assunto, palavras-chave.
        criador (str): programa que criou o documento original.
        produtor (str): programa que gerou o PDF.
        criado_em (str): data de criação formatada (dd/mm/aaaa hh:mm) ou "".
        modificado_em (str): data de modificação formatada ou "".
        paginas (int): quantidade de páginas.
        tamanho_pagina (str): ex.: "A4 (21,0 × 29,7 cm)".
        versao (str): versão do formato (ex.: "PDF 1.7").
        tamanho_arquivo (int): bytes.
        protegido (bool): tem criptografia/permissões.
    """

    campos: dict = field(default_factory=dict)
    criador: str = ""
    produtor: str = ""
    criado_em: str = ""
    modificado_em: str = ""
    paginas: int = 0
    tamanho_pagina: str = ""
    versao: str = ""
    tamanho_arquivo: int = 0
    protegido: bool = False


def formatar_data_pdf(valor):
    """Converte a data do PDF ("D:20240131142500-03'00'") em "31/01/2024 14:25".

    Args:
        valor (str | None): data no formato do PDF.

    Returns:
        str: data legível, ou "" se ausente/inválida.
    """
    texto = (valor or "").strip()
    if texto.startswith("D:"):
        texto = texto[2:]
    digitos = "".join(c for c in texto[:14] if c.isdigit())
    for formato, tamanho in (("%Y%m%d%H%M%S", 14), ("%Y%m%d%H%M", 12), ("%Y%m%d", 8)):
        if len(digitos) >= tamanho:
            try:
                data = datetime.strptime(digitos[:tamanho], formato)
            except ValueError:
                continue
            return data.strftime("%d/%m/%Y %H:%M") if tamanho > 8 else data.strftime("%d/%m/%Y")
    return ""


_TAMANHOS_PAPEL = {"A4": (210, 297), "A3": (297, 420), "A5": (148, 210), "Carta": (216, 279), "Ofício": (216, 356)}


def _descrever_tamanho(rect):
    largura_cm, altura_cm = rect.width / 72 * 2.54, rect.height / 72 * 2.54
    menor, maior = sorted((largura_cm * 10, altura_cm * 10))
    nome = next((n for n, (l, a) in _TAMANHOS_PAPEL.items() if abs(menor - l) < 3 and abs(maior - a) < 3), "")
    medidas = f"{largura_cm:.1f} × {altura_cm:.1f} cm".replace(".", ",")
    return f"{nome} ({medidas})" if nome else medidas


def ler_metadados(caminho):
    """Lê as propriedades do PDF.

    Args:
        caminho (str): PDF.

    Returns:
        InfoPdf: propriedades.

    Raises:
        ErroDocumento: PDF ilegível ou protegido por senha.
    """
    with abrir_pdf(caminho) as doc:
        meta = doc.metadata or {}
        return InfoPdf(
            campos={chave: (meta.get(chave) or "") for chave in CAMPOS_EDITAVEIS},
            criador=meta.get("creator") or "", produtor=meta.get("producer") or "",
            criado_em=formatar_data_pdf(meta.get("creationDate")),
            modificado_em=formatar_data_pdf(meta.get("modDate")),
            paginas=doc.page_count,
            tamanho_pagina=_descrever_tamanho(doc[0].rect) if doc.page_count else "",
            versao=meta.get("format") or "",
            tamanho_arquivo=os.path.getsize(caminho),
            protegido=bool(doc.is_encrypted or meta.get("encryption")),
        )


def gravar_metadados(caminho, destino, campos, ao_progredir=None, verificar_cancelamento=None):
    """Grava uma cópia do PDF com título, autor, assunto e palavras-chave novos.

    Campos vazios ficam vazios no PDF (serve para apagar informações antes de compartilhar).

    Args:
        caminho (str): PDF de entrada.
        destino (str): PDF a ser criado.
        campos (dict[str, str]): chaves de ``CAMPOS_EDITAVEIS``.
        ao_progredir (Callable[[float], None] | None): recebe o percentual (0-100).
        verificar_cancelamento (Callable[[], None] | None): levanta ``ConversaoCancelada``.

    Raises:
        ErroDocumento: PDF ilegível ou protegido.
        ConversaoCancelada: o usuário cancelou.
    """
    (verificar_cancelamento or _nada)()
    with abrir_pdf(caminho) as doc:
        meta = dict(doc.metadata or {})
        for chave in CAMPOS_EDITAVEIS:
            meta[chave] = (campos.get(chave) or "").strip()
        meta["modDate"] = pymupdf.get_pdf_now()
        doc.set_metadata(meta)
        doc.save(destino, garbage=3, deflate=True)
    (ao_progredir or _nada)(100)


# -------------------------------------------------------------------- comparação

_COR_REMOVIDO = (1.0, 0.55, 0.55)  # vermelho claro: o que saiu do original
_COR_INCLUIDO = (0.55, 0.9, 0.55)  # verde claro: o que entrou na versão nova


@dataclass
class Diferenca:
    """Um trecho diferente entre os dois documentos.

    Attributes:
        tipo (str): "alterado", "removido" ou "incluido".
        pagina_original (int | None): página no original (a partir de 1), se o trecho existe lá.
        pagina_nova (int | None): página na versão nova, se o trecho existe lá.
        antes (str): texto no original.
        depois (str): texto na versão nova.
    """

    tipo: str
    pagina_original: object
    pagina_nova: object
    antes: str
    depois: str


def _palavras(doc, verificar):
    """Todas as palavras do documento, na ordem de leitura: [(texto normalizado, página, retângulo)]."""
    palavras = []
    for numero, pagina in enumerate(doc):
        verificar()
        for x0, y0, x1, y1, texto, *_ in pagina.get_text("words", sort=True):
            palavras.append((texto.strip().lower(), numero, pymupdf.Rect(x0, y0, x1, y1)))
    return palavras


def _destacar(doc, palavras, cor):
    """Marca-texto nas palavras indicadas, um destaque por página (menos anotações, arquivo menor)."""
    por_pagina = {}
    for _, numero, retangulo in palavras:
        por_pagina.setdefault(numero, []).append(retangulo)
    for numero, retangulos in por_pagina.items():
        pagina = doc[numero]  # guardar a página: se ela sair da memória, a anotação "se solta" e dá erro
        anotacao = pagina.add_highlight_annot(retangulos)
        anotacao.set_colors(stroke=cor)
        anotacao.update()


def comparar_pdfs(original, novo, destino_original, destino_novo, ao_progredir=None, verificar_cancelamento=None):
    """Compara o TEXTO de dois PDFs e gera cópias com as diferenças marcadas.

    A comparação é feita no documento inteiro (não página por página), então um parágrafo que
    mudou de página não aparece como diferença. No original, o que saiu fica em vermelho; na
    versão nova, o que entrou fica em verde. Imagens e formatação não são comparadas.

    Args:
        original (str): PDF de referência (versão antiga).
        novo (str): PDF a comparar (versão nova).
        destino_original (str): cópia do original com o que foi removido/alterado marcado.
        destino_novo (str): cópia da versão nova com o que foi incluído/alterado marcado.
        ao_progredir (Callable[[float], None] | None): recebe o percentual (0-100).
        verificar_cancelamento (Callable[[], None] | None): levanta ``ConversaoCancelada``.

    Returns:
        list[Diferenca]: os trechos diferentes, na ordem em que aparecem (vazia = mesmo texto).

    Raises:
        ErroDocumento: algum PDF ilegível/protegido (a mensagem diz qual).
        ConversaoCancelada: o usuário cancelou.
    """
    progredir = ao_progredir or _nada
    verificar = verificar_cancelamento or _nada
    documentos = []
    try:
        for caminho in (original, novo):
            try:
                documentos.append(abrir_pdf(caminho))
            except ErroDocumento as erro:
                raise ErroDocumento(f"{os.path.basename(caminho)}: {erro}", arquivo=caminho) from erro
        doc_a, doc_b = documentos
        palavras_a, palavras_b = _palavras(doc_a, verificar), _palavras(doc_b, verificar)
        progredir(30)
        comparador = difflib.SequenceMatcher(None, [p[0] for p in palavras_a], [p[0] for p in palavras_b],
                                             autojunk=False)
        diferencas, marcar_a, marcar_b = [], [], []
        for tipo, i1, i2, j1, j2 in comparador.get_opcodes():
            verificar()
            if tipo == "equal":
                continue
            trecho_a, trecho_b = palavras_a[i1:i2], palavras_b[j1:j2]
            marcar_a += trecho_a
            marcar_b += trecho_b
            diferencas.append(Diferenca(
                tipo={"replace": "alterado", "delete": "removido", "insert": "incluido"}[tipo],
                pagina_original=trecho_a[0][1] + 1 if trecho_a else None,
                pagina_nova=trecho_b[0][1] + 1 if trecho_b else None,
                antes=_texto_original(doc_a, trecho_a), depois=_texto_original(doc_b, trecho_b)))
        progredir(70)
        _destacar(doc_a, marcar_a, _COR_REMOVIDO)
        _destacar(doc_b, marcar_b, _COR_INCLUIDO)
        verificar()
        doc_a.save(destino_original, garbage=3, deflate=True)
        doc_b.save(destino_novo, garbage=3, deflate=True)
    finally:
        for doc in documentos:
            doc.close()
    progredir(100)
    return diferencas


def _texto_original(doc, trecho):
    """As palavras do trecho como estão no documento (com maiúsculas), limitado para caber no relatório."""
    if not trecho:
        return ""
    palavras = []
    for _, numero, retangulo in trecho[:60]:
        palavras.append(doc[numero].get_textbox(retangulo).strip())
    return " ".join(p for p in palavras if p) + (" …" if len(trecho) > 60 else "")


def relatorio_diferencas(diferencas, nome_original, nome_novo):
    """Texto do relatório de comparação (vai num .txt junto com os PDFs marcados).

    Args:
        diferencas (list[Diferenca]): resultado de ``comparar_pdfs``.
        nome_original (str): nome do arquivo original.
        nome_novo (str): nome do arquivo novo.

    Returns:
        str: relatório legível.
    """
    linhas = [f"Comparação: {nome_original}  →  {nome_novo}", ""]
    if not diferencas:
        return "\n".join(linhas + ["Os dois documentos têm o mesmo texto."]) + "\n"
    linhas.append(f"{len(diferencas)} trecho(s) diferente(s):")
    for numero, d in enumerate(diferencas, start=1):
        onde = f"pág. {d.pagina_original or '-'} → pág. {d.pagina_nova or '-'}"
        if d.tipo == "alterado":
            linhas.append(f"\n{numero}. Alterado ({onde})\n   antes:  {d.antes}\n   depois: {d.depois}")
        elif d.tipo == "removido":
            linhas.append(f"\n{numero}. Removido ({onde})\n   {d.antes}")
        else:
            linhas.append(f"\n{numero}. Incluído ({onde})\n   {d.depois}")
    return "\n".join(linhas) + "\n"
