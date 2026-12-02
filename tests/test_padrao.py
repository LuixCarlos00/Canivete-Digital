"""Garante o padrão do projeto (CLAUDE.md / DESIGN.md): falha se uma tela ou módulo novo fugir dele."""

import pathlib
import re

import pytest

RAIZ = pathlib.Path(__file__).resolve().parent.parent / "analisador"
PAGINAS = sorted(RAIZ.glob("gui_paginas_*.py"))
BOTOES_GENERICOS = {"ok", "processar", "aplicar", "executar", "enviar", "confirmar"}
_EMOJI = re.compile("[\U0001F300-\U0001FAFF☀-➿⭐⭕]")


def _textos(widget):
    """Todos os textos visíveis de uma tela (Labels, botões, opções), percorrendo os filhos."""
    for filho in widget.winfo_children():
        try:
            texto = filho.cget("text")
        except Exception:  # noqa: BLE001 - widget sem opção "text"
            texto = ""
        if texto:
            yield filho, str(texto)
        yield from _textos(filho)


def _telas(app):
    return [(chave, pagina) for chave, pagina in app._paginas.items() if chave != "inicio"]


# ------------------------------------------------------------------ código-fonte (sem janela)

@pytest.mark.parametrize("arquivo", PAGINAS, ids=lambda p: p.name)
def test_telas_nao_finalizam_tarefa_por_conta_propria(arquivo):
    # _iniciar_tarefa já destrava a tela no fim, mesmo com erro; chamar de novo destravaria outra coisa.
    assert "_finalizar_tarefa" not in arquivo.read_text(encoding="utf-8")


@pytest.mark.parametrize("arquivo", PAGINAS, ids=lambda p: p.name)
def test_telas_sem_janela_modal(arquivo):
    assert "Toplevel(" not in arquivo.read_text(encoding="utf-8"), "opções cabem na tela: sem janela extra"


@pytest.mark.parametrize("arquivo", sorted(RAIZ.glob("gui*.py")), ids=lambda p: p.name)
def test_sem_emoji_como_icone(arquivo):
    assert not _EMOJI.search(arquivo.read_text(encoding="utf-8")), "ícones são desenhados, não emoji"


@pytest.mark.parametrize("arquivo", [p for p in RAIZ.glob("*.py") if not p.name.startswith(("gui", "arrastar"))],
                         ids=lambda p: p.name)
def test_logica_nao_importa_tkinter(arquivo):
    assert not re.search(r"^\s*(import tkinter|from tkinter)", arquivo.read_text(encoding="utf-8"), re.M), \
        "regra de negócio fica fora da tela"


def test_paletas_cobrem_as_cores_do_design():
    from analisador.gui_componentes import PALETAS

    design = (RAIZ.parent / "DESIGN.md").read_text(encoding="utf-8")
    for tema, cores in PALETAS.items():
        for chave, valor in cores.items():
            if chave in ("fundo", "destaque_ativo", "perigo_ativo"):
                continue  # apelidos internos (mesmo valor de outra chave ou só estado de clique)
            assert valor.upper() in design.upper(), f"{tema}.{chave} ({valor}) não está no DESIGN.md"


# ------------------------------------------------------------------ telas (com janela)

def test_toda_tela_segue_o_molde(app):
    for chave, pagina in _telas(app):
        assert pagina.titulo and pagina.ajuda, chave
        assert pagina.resumo.endswith(".") and "\n" not in pagina.resumo and len(pagina.resumo) <= 90, \
            f"{chave}: resumo deve ser uma linha curta"
        principais = [b for b in pagina.barra.pack_slaves() if str(b.cget("style")) == "Destaque.TButton"]
        assert principais == [pagina.botao_principal], f"{chave}: exatamente um botão principal"
        assert pagina.botao_principal.cget("text").lower() not in BOTOES_GENERICOS, \
            f"{chave}: o botão diz a ação"


def test_sem_numeracao_de_secao(app):
    for chave, pagina in _telas(app):
        for _, texto in _textos(pagina.quadro):
            assert not re.match(r"^\s*\d+\.\s", texto), f"{chave}: '{texto}' numerado"


def test_toda_lista_ensina_e_aceita_arrastar(app):
    for chave, pagina in _telas(app):
        for lista in pagina.listas:
            vazio = lista.label_vazio.cget("text")
            assert vazio, f"{chave}: lista sem estado vazio"
            if app._arrastar:
                assert "arrastar" in vazio, f"{chave}: lista sem arrastar-e-soltar"


def test_botao_da_senha_acompanha_a_escolha(app):
    from analisador.conversor import PROTEGER, REMOVER_SENHA

    botao = app._paginas["senha_pdf"].botao_principal
    assert botao.cget("text") == "Colocar senha"
    radio = next(w for w, t in _textos(app._paginas["senha_pdf"].quadro) if t == "Tirar senha")
    radio.invoke()
    assert app.acao_senha.get() == REMOVER_SENHA and botao.cget("text") == "Tirar senha"
    next(w for w, t in _textos(app._paginas["senha_pdf"].quadro) if t == "Colocar senha").invoke()
    assert app.acao_senha.get() == PROTEGER and botao.cget("text") == "Colocar senha"
