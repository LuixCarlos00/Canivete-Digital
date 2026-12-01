"""Fluxo do botão "Atualizar" na interface, sem abrir janela (widgets e diálogos falsos)."""

import pytest

from analisador import atualizador, gui


class _Widget:
    """Imita o que a Aplicacao usa de um ttk.Button/ttk.Label."""

    def __init__(self):
        self.estados, self.texto = [], None

    def state(self, estados):
        self.estados.append(estados[0])

    def configure(self, text=None, **_kwargs):
        self.texto = text

    @property
    def desligado(self):
        return self.estados[-1] == "disabled"


class _Lista:
    def __init__(self):
        self.botoes, self.bloqueada = [_Widget()], False


class _Root:
    def __init__(self):
        self.destruida = False

    def destroy(self):
        self.destruida = True


class _Dialogos:
    """Substitui messagebox: registra o que foi mostrado e responde o que o teste mandar."""

    def __init__(self, resposta_sim_nao=True):
        self.resposta, self.mostrados = resposta_sim_nao, []

    def askyesno(self, titulo, _texto):
        self.mostrados.append(("pergunta", titulo))
        return self.resposta

    def showinfo(self, titulo, _texto):
        self.mostrados.append(("info", titulo))

    def showerror(self, titulo, texto):
        self.mostrados.append(("erro", titulo, texto))

    def askokcancel(self, titulo, _texto):
        self.mostrados.append(("confirmar", titulo))
        return False


@pytest.fixture
def app():
    aplicacao = gui.Aplicacao.__new__(gui.Aplicacao)
    aplicacao.root = _Root()
    aplicacao.label_status = _Widget()
    aplicacao.botao_atualizar = _Widget()
    aplicacao._botoes_acao = [_Widget()]
    aplicacao._listas = [_Lista()]
    aplicacao._tarefa_atual = aplicacao._thread_atual = None
    aplicacao._atualizacao_em_andamento = False
    aplicacao._aguardando_reinicio = False
    aplicacao._commit_atualizacao = None
    aplicacao._preparar_atualizacao("Atualizando o programa...")
    return aplicacao


def _usar_dialogos(monkeypatch, resposta=True):
    dialogos = _Dialogos(resposta)
    monkeypatch.setattr(gui, "messagebox", dialogos)
    return dialogos


def test_depois_de_atualizar_reinicia_e_fecha_a_janela(app, monkeypatch):
    _usar_dialogos(monkeypatch, resposta=True)
    reinicios = []
    monkeypatch.setattr(atualizador, "reiniciar", lambda: reinicios.append(True))

    app._concluir_atualizacao({"status": atualizador.ATUALIZADO, "commit": "novo"})

    assert reinicios == [True]
    assert app.root.destruida


def test_sem_reiniciar_os_botoes_continuam_desligados(app, monkeypatch):
    _usar_dialogos(monkeypatch, resposta=False)
    monkeypatch.setattr(atualizador, "reiniciar", lambda: pytest.fail("não deveria reiniciar"))

    app._concluir_atualizacao({"status": atualizador.ATUALIZADO, "commit": "novo"})

    assert not app.root.destruida
    assert app._aguardando_reinicio and not app._atualizacao_em_andamento
    assert app.botao_atualizar.desligado and app._botoes_acao[0].desligado
    assert app._listas[0].bloqueada and app._listas[0].botoes[0].desligado
    assert "Reabra" in app.label_status.texto


def test_aguardando_reinicio_o_botao_atualizar_nao_faz_nada(app, monkeypatch):
    _usar_dialogos(monkeypatch, resposta=False)
    app._concluir_atualizacao({"status": atualizador.ATUALIZADO})
    monkeypatch.setattr(gui.threading, "Thread", lambda **_k: pytest.fail("não deveria verificar de novo"))
    app._verificar_atualizacao()


def test_aguardando_reinicio_fechar_nao_pergunta_nada(app, monkeypatch):
    dialogos = _usar_dialogos(monkeypatch, resposta=False)
    app._concluir_atualizacao({"status": atualizador.ATUALIZADO})
    dialogos.mostrados.clear()

    app._ao_fechar()

    assert app.root.destruida
    assert dialogos.mostrados == []


def test_falha_ao_reiniciar_mostra_o_erro_e_mantem_a_janela(app, monkeypatch):
    dialogos = _usar_dialogos(monkeypatch, resposta=True)

    def falhar():
        raise atualizador.ErroAtualizacao("Não consegui abrir o programa de novo. Abra pelo atalho.")

    monkeypatch.setattr(atualizador, "reiniciar", falhar)
    app._concluir_atualizacao({"status": atualizador.ATUALIZADO})

    assert not app.root.destruida
    assert dialogos.mostrados[-1] == ("erro", "Não foi possível reiniciar",
                                      "Não consegui abrir o programa de novo. Abra pelo atalho.")
    assert app._botoes_acao[0].desligado


def test_erro_na_atualizacao_libera_os_botoes_e_mostra_a_mensagem(app, monkeypatch):
    dialogos = _usar_dialogos(monkeypatch)
    app._concluir_atualizacao({"status": atualizador.ERRO, "mensagem": "Sem internet."})

    assert not app._aguardando_reinicio
    assert not app._botoes_acao[0].desligado and not app._listas[0].bloqueada
    assert dialogos.mostrados == [("erro", "Não foi possível atualizar", "Sem internet.")]


def test_verificacao_sem_internet_mostra_mensagem_em_portugues(app, monkeypatch):
    def sem_rede(*_a, **_k):
        raise atualizador.urllib.error.URLError(OSError(-3, "Temporary failure in name resolution"))

    monkeypatch.setattr(atualizador.urllib.request, "urlopen", sem_rede)
    respostas = []
    app._na_ui = lambda funcao, resultado: respostas.append(resultado)

    app._trabalho_verificar_atualizacao()

    assert respostas[0]["status"] == atualizador.ERRO
    assert respostas[0]["mensagem"].startswith("Não foi possível conectar ao GitHub")
