"""Arrastar e soltar arquivos (e links) nas telas, com a biblioteca ``tkinterdnd2``.

O Tkinter não tem arrastar-e-soltar de arquivos nativo. A ``tkinterdnd2`` traz a extensão
``tkdnd`` já compilada para Windows, Linux e macOS. Se ela faltar ou não carregar, ``ativar``
devolve False e o app segue normal, só sem essa opção (os botões "Escolher..." continuam).
"""

import os
import re
import tkinter as tk

_REGEX_LINK = re.compile(r"^https?://", re.IGNORECASE)


def ativar(root):
    """Carrega o suporte a arrastar-e-soltar na janela.

    Args:
        root (tk.Tk): janela principal.

    Returns:
        bool: True se arrastar-e-soltar está disponível.
    """
    try:
        from tkinterdnd2 import TkinterDnD  # import tardio: biblioteca opcional na prática

        TkinterDnD._require(root)  # noqa: SLF001 - forma documentada de usar com um tk.Tk já criado
        return True
    except (ImportError, RuntimeError, tk.TclError):
        return False


def separar_itens(root, dados):
    """Quebra o texto que o sistema entrega ao soltar em itens (caminhos com espaço vêm entre chaves).

    Args:
        root (tk.Misc): qualquer widget (usa o interpretador Tcl dele).
        dados (str): ex.: ``'{C:/a b.mp4} C:/c.mp4'``.

    Returns:
        list[str]: itens, sem vazios.
    """
    try:
        itens = root.tk.splitlist(dados)
    except tk.TclError:
        itens = (dados,)
    return [str(item).strip() for item in itens if str(item).strip()]


def separar_links(itens):
    """Separa links da web dos caminhos de arquivo (arrastar um link do navegador entrega a URL).

    Args:
        itens (Iterable[str]): itens soltos.

    Returns:
        tuple[list[str], list[str]]: (links, caminhos).
    """
    links, caminhos = [], []
    for item in itens:
        (links if _REGEX_LINK.match(item) else caminhos).append(item)
    return links, caminhos


def expandir_pastas(caminhos):
    """Troca cada pasta solta pelos arquivos que estão dentro dela (sem entrar em subpastas).

    Args:
        caminhos (Iterable[str]): arquivos e/ou pastas.

    Returns:
        list[str]: só arquivos, na ordem: os soltos direto, e os de cada pasta em ordem alfabética.
    """
    arquivos = []
    for caminho in caminhos:
        if os.path.isdir(caminho):
            try:
                nomes = sorted(os.listdir(caminho), key=str.lower)
            except OSError:
                continue
            arquivos += [os.path.join(caminho, n) for n in nomes if os.path.isfile(os.path.join(caminho, n))]
        else:
            arquivos.append(caminho)
    return arquivos


def filtrar_por_extensao(caminhos, extensoes):
    """Divide os arquivos entre os aceitos pela ferramenta e os ignorados.

    Args:
        caminhos (Iterable[str]): arquivos.
        extensoes (Iterable[str]): no formato do diálogo de arquivos (ex.: "*.pdf").

    Returns:
        tuple[list[str], list[str]]: (aceitos, ignorados).
    """
    validas = {e.lower() for e in extensoes}
    aceitos, ignorados = [], []
    for caminho in caminhos:
        (aceitos if f"*{os.path.splitext(caminho)[1].lower()}" in validas else ignorados).append(caminho)
    return aceitos, ignorados


def aceitar_soltura(widgets, ao_soltar, ao_entrar=None, ao_sair=None, textos=False, com_original=False):
    """Registra widgets para receber arquivos (e, se pedido, textos/links) soltos neles.

    Args:
        widgets (Iterable[tk.Widget]): alvos.
        ao_soltar (Callable[[list[str]], None]): recebe os itens soltos (já separados).
        ao_entrar (Callable[[], None] | None): o arraste entrou no alvo (para destacar).
        ao_sair (Callable[[], None] | None): o arraste saiu ou terminou.
        textos (bool): também aceita texto (ex.: link arrastado do navegador).
        com_original (bool): chama ``ao_soltar(itens, original)``, com o conteúdo exatamente como veio
            (um texto solto não pode ser quebrado em palavras).
    """
    from tkinterdnd2 import COPY, DND_FILES, DND_TEXT

    tipos = (DND_FILES, DND_TEXT) if textos else (DND_FILES,)

    def soltar(evento):
        if ao_sair:
            ao_sair()
        itens = separar_itens(evento.widget, evento.data)
        if com_original:
            ao_soltar(itens, evento.data)
        else:
            ao_soltar(itens)
        return COPY

    def entrar(evento):
        if ao_entrar:
            ao_entrar()
        return evento.action

    def sair(_evento):
        if ao_sair:
            ao_sair()

    for widget in widgets:
        widget.drop_target_register(*tipos)
        widget.dnd_bind("<<Drop>>", soltar)
        widget.dnd_bind("<<DropEnter>>", entrar)
        widget.dnd_bind("<<DropLeave>>", sair)
