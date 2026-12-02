import os
import types

import pytest

from analisador import arrastar


class _Tk:
    """Imita root.tk.splitlist (formato de lista do Tcl: itens com espaço vêm entre chaves)."""

    def __init__(self):
        import tkinter

        self._tcl = tkinter.Tcl()

    @property
    def tk(self):
        return self._tcl.tk


@pytest.mark.parametrize("dados, esperado", [
    ("/a/b.pdf", ["/a/b.pdf"]),
    ("{/a/com espaço.pdf} /c.pdf", ["/a/com espaço.pdf", "/c.pdf"]),
    ("{C:/Users/Luiz/Meus Vídeos/aula 1.mp4}", ["C:/Users/Luiz/Meus Vídeos/aula 1.mp4"]),
    ("", []),
])
def test_separar_itens(dados, esperado):
    assert arrastar.separar_itens(_Tk(), dados) == esperado


def test_separar_itens_texto_que_nao_e_lista_tcl():
    assert arrastar.separar_itens(_Tk(), "texto {quebrado") == ["texto {quebrado"]


def test_separar_links():
    assert arrastar.separar_links(["https://youtu.be/x", "/a.mp3", "HTTP://b.com"]) == (
        ["https://youtu.be/x", "HTTP://b.com"], ["/a.mp3"])


def test_expandir_pastas(tmp_path):
    pasta = tmp_path / "fotos"
    (pasta / "sub").mkdir(parents=True)
    for nome in ("b.JPG", "a.png"):
        (pasta / nome).write_text("x")
    (pasta / "sub" / "c.png").write_text("x")
    solto = tmp_path / "z.pdf"
    solto.write_text("x")
    assert arrastar.expandir_pastas([str(solto), str(pasta)]) == [
        str(solto), str(pasta / "a.png"), str(pasta / "b.JPG")]  # não entra em subpastas


def test_expandir_pasta_sem_permissao_e_ignorada(tmp_path, monkeypatch):
    monkeypatch.setattr(os, "listdir", lambda _p: (_ for _ in ()).throw(PermissionError()))
    assert arrastar.expandir_pastas([str(tmp_path)]) == []


def test_filtrar_por_extensao():
    assert arrastar.filtrar_por_extensao(["a.PDF", "b.docx", "c"], ("*.pdf",)) == (["a.PDF"], ["b.docx", "c"])


class _Alvo:
    """Widget falso: guarda os tipos registrados e os eventos ligados."""

    def __init__(self):
        self.tipos, self.eventos = None, {}
        self.tk = _Tk().tk

    def drop_target_register(self, *tipos):
        self.tipos = tipos

    def dnd_bind(self, evento, funcao):
        self.eventos[evento] = funcao


def test_aceitar_soltura_registra_e_entrega_itens():
    from tkinterdnd2 import COPY, DND_FILES, DND_TEXT

    alvo, recebidos, estado = _Alvo(), [], []
    arrastar.aceitar_soltura([alvo], recebidos.append, lambda: estado.append("entrou"),
                             lambda: estado.append("saiu"), textos=True)
    assert alvo.tipos == (DND_FILES, DND_TEXT)
    evento = types.SimpleNamespace(widget=alvo, data="{/a b.pdf} /c.pdf", action=COPY)
    assert alvo.eventos["<<DropEnter>>"](evento) == COPY
    assert alvo.eventos["<<Drop>>"](evento) == COPY
    assert recebidos == [["/a b.pdf", "/c.pdf"]] and estado == ["entrou", "saiu"]


def test_aceitar_soltura_com_original():
    alvo, recebidos = _Alvo(), []
    arrastar.aceitar_soltura([alvo], lambda itens, original: recebidos.append((itens, original)), com_original=True)
    alvo.eventos["<<Drop>>"](types.SimpleNamespace(widget=alvo, data="uma frase solta", action="copy"))
    assert recebidos == [(["uma", "frase", "solta"], "uma frase solta")]


def test_ativar_sem_biblioteca_nao_quebra(monkeypatch):
    import builtins

    original = builtins.__import__
    monkeypatch.setattr(builtins, "__import__", lambda nome, *a, **k: (
        (_ for _ in ()).throw(ImportError(nome)) if nome == "tkinterdnd2" else original(nome, *a, **k)))
    assert arrastar.ativar(object()) is False
