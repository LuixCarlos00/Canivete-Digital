from types import SimpleNamespace

import pytest

from analisador.resumo import (
    MODELO_CLAUDE,
    MODO_CLAUDE,
    MODO_LOCAL,
    ErroResumo,
    Resumidor,
    ResumoCancelado,
    chave_do_ambiente,
    dividir_frases,
    resumir_com_claude,
    resumir_local,
)

TEXTO = (
    "O Python é uma linguagem de programação muito usada. "
    "Hoje o tempo está nublado. "
    "A linguagem Python tem bibliotecas para dados e para programação web. "
    "Eu almocei cedo. "
    "Muitos cursos de programação começam pela linguagem Python. "
    "O gato dormiu."
)


def test_dividir_frases_com_e_sem_pontuacao():
    assert dividir_frases("Oi. Tudo bem? Sim!") == ["Oi.", "Tudo bem?", "Sim!"]
    sem_pontuacao = " ".join(["palavra"] * 100)
    assert [len(f.split()) for f in dividir_frases(sem_pontuacao)] == [25, 25, 25, 25]
    assert dividir_frases("   ") == []


def test_resumo_local_escolhe_frases_do_assunto_na_ordem_original():
    resumo = resumir_local(TEXTO, max_frases=3)
    assert resumo == ("O Python é uma linguagem de programação muito usada. "
                      "A linguagem Python tem bibliotecas para dados e para programação web. "
                      "Muitos cursos de programação começam pela linguagem Python.")


def test_resumo_local_texto_curto_volta_inteiro():
    assert resumir_local("Uma frase só.", max_frases=5) == "Uma frase só."


@pytest.mark.parametrize("texto, maximo", [("", 3), ("   ", 3), ("Algo.", 0)])
def test_resumo_local_invalido(texto, maximo):
    with pytest.raises(ErroResumo):
        resumir_local(texto, maximo)


class _ClienteFalso:
    def __init__(self, resposta):
        self.pedidos = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._criar))
        self._resposta = resposta

    def _criar(self, **kwargs):
        self.pedidos.append(kwargs)
        return self._resposta


def _resposta(texto="Resumo pronto.", stop_reason="end_turn"):
    return SimpleNamespace(stop_reason=stop_reason, content=[
        SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text=texto)])


def test_resumo_claude_monta_pedido_e_le_texto():
    cliente = _ClienteFalso(_resposta())
    assert resumir_com_claude("texto longo", " chave ", criar_cliente=lambda chave: cliente) == "Resumo pronto."
    pedido = cliente.pedidos[0]
    assert pedido["model"] == MODELO_CLAUDE
    assert pedido["fallbacks"] == "default" and pedido["betas"] == ["server-side-fallback-2026-07-01"]
    assert "texto longo" in pedido["messages"][0]["content"]


def test_resumo_claude_recusa_e_vazio():
    with pytest.raises(ErroResumo, match="não aceitou"):
        resumir_com_claude("t", "k", criar_cliente=lambda c: _ClienteFalso(_resposta(stop_reason="refusal")))
    with pytest.raises(ErroResumo, match="nenhum texto"):
        resumir_com_claude("t", "k", criar_cliente=lambda c: _ClienteFalso(_resposta(texto="  ")))


@pytest.mark.parametrize("texto, chave, mensagem", [("", "k", "Não há texto"), ("t", " ", "chave de API")])
def test_resumo_claude_validacoes(texto, chave, mensagem):
    with pytest.raises(ErroResumo, match=mensagem):
        resumir_com_claude(texto, chave, criar_cliente=pytest.fail)


def test_chave_do_ambiente(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", " sk-teste ")
    assert chave_do_ambiente() == "sk-teste"
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    assert chave_do_ambiente() == ""


def test_resumidor_escolhe_o_modo():
    local = Resumidor(MODO_LOCAL, resumir_local_=lambda t: f"L:{t}")
    claude = Resumidor(MODO_CLAUDE, "k", resumir_claude=lambda t, c: f"C:{t}:{c}")
    assert local.resumir("x") == "L:x" and claude.resumir("x") == "C:x:k"
    with pytest.raises(ValueError):
        Resumidor("outro")


def test_resumidor_cancelado_descarta_resultado():
    resumidor = Resumidor(MODO_LOCAL)
    resumidor._local = lambda t: (resumidor.cancelar(), "resumo")[1]
    with pytest.raises(ResumoCancelado):
        resumidor.resumir("texto")
