"""Monta a janela de verdade (pulado onde não há tela, ex.: CI sem display)."""

import os
import threading
import time


from analisador import config, gui
from analisador.gui_componentes import PALETAS, Info


def test_encurtar():
    assert gui.encurtar("curto") == "curto"
    longo = "a" * 40 + "MEIO" + "b" * 40
    resultado = gui.encurtar(longo, 21)
    assert len(resultado) == 21 and resultado.startswith("aaaa") and resultado.endswith("bbbb") and "…" in resultado


def test_caminho_amigavel():
    base = os.path.dirname(config.PASTA_BASE)
    assert gui.caminho_amigavel(config.PASTA_VIDEOS) == f"{os.path.basename(base)} › {config.NOME_APP} › Videos"
    fora = os.path.abspath(os.sep + "outro")
    assert gui.caminho_amigavel(fora) == fora


def test_paletas_tem_as_mesmas_cores():
    assert PALETAS["claro"].keys() == PALETAS["escuro"].keys()


def test_menu_tem_todas_as_ferramentas_e_cada_uma_abre(app):
    esperadas = ["Baixar do YouTube", "Extrair áudio", "Comprimir vídeo", "Cortar trecho", "Transcrever",
                 "Juntar PDFs", "Dividir PDF", "Comprimir PDF", "PDF para Word", "PDF para imagens",
                 "Imagens para PDF", "Senha do PDF", "Girar páginas", "Marca d'água", "Converter formato",
                 "Reduzir tamanho", "QR Code", "Contar e limpar texto", "Gerador de senha"]
    assert [item.cget("text") for item in app._itens_menu.values()] == esperadas
    for chave in app._paginas:
        app._mostrar_pagina(chave)
        app.root.update_idletasks()
        assert app._pagina_atual == chave
        visiveis = [p for p in app._paginas.values() if p.quadro.winfo_manager()]
        assert [p.chave for p in visiveis] == [chave]


def test_toda_tela_tem_ajuda_e_botao_principal(app):
    for chave, pagina in app._paginas.items():
        if chave == "inicio":
            continue  # boas-vindas: só texto
        infos = [i for i in list(Info._instancias) if str(i).startswith(str(pagina.quadro))]
        assert infos, f"{chave} sem (i)"
        principais = [b for b in pagina.barra.pack_slaves() if str(b.cget("style")) == "Destaque.TButton"]
        assert len(principais) == 1, f"{chave} sem botão principal"


def test_comeca_no_modo_escuro_e_troca(app):
    assert app._tema == "escuro" and app.botao_tema.cget("text") == "Modo claro"
    app._alternar_tema()
    assert app.botao_tema.cget("text") == "Modo escuro"
    app._alternar_tema()
    assert app.botao_tema.cget("text") == "Modo claro"


def test_grupos_comecam_fechados_e_abrem_no_clique(app):
    app.root.deiconify()
    app.root.update()
    assert app._pagina_atual == "inicio"
    assert [g.texto for g in app._grupos] == ["Vídeo e áudio", "Transcrição", "PDF", "Imagens", "Utilitários"]
    assert not any(g.aberto for g in app._grupos)
    assert not any(item.winfo_ismapped() for item in app._itens_menu.values())

    pdf = app._grupos[2]
    pdf.rotulo.event_generate("<Button-1>")
    app.root.update()
    assert pdf.aberto and app._itens_menu["juntar"].winfo_ismapped()
    assert not app._itens_menu["youtube"].winfo_ismapped()  # os outros continuam fechados
    pdf.cabecalho.focus_force()  # teclado: chega ao cabeçalho pelo Tab
    app.root.update()
    pdf.cabecalho.event_generate("<Return>")
    app.root.update()
    assert not pdf.aberto and not app._itens_menu["juntar"].winfo_ismapped()


def test_link_da_boas_vindas_abre_o_grupo_e_a_primeira_ferramenta(app):
    app._abrir_grupo_e_primeira(app._grupos[3])
    assert app._grupos[3].aberto and app._pagina_atual == "converter_imagem"


def test_grupo_fechado_avisa_tarefa_em_andamento(app):
    tarefa = _Tarefa()
    video = app._grupos[0]
    app._iniciar_tarefa(tarefa, tarefa.liberar.wait, chave="youtube")
    assert video.contador.cget("text") == "1 ativa"
    app._alternar_grupo(video, aberto=True)
    assert video.contador.cget("text") == ""  # aberto: o próprio item já mostra o percentual
    app._alternar_grupo(video, aberto=False)
    tarefa.liberar.set()
    assert _esperar(app, lambda: not app._tarefas) and video.contador.cget("text") == ""


class _Tarefa:
    def __init__(self):
        self.liberar, self.cancelada = threading.Event(), False

    def cancelar(self):
        self.cancelada = True
        self.liberar.set()


def _esperar(app, condicao, segundos=5):
    limite = time.monotonic() + segundos
    while not condicao() and time.monotonic() < limite:
        app.root.update()
        time.sleep(0.02)
    return condicao()


def _travada(pagina):
    return all(b.instate(["disabled"]) for b in pagina.botoes) and all(l.bloqueada for l in pagina.listas)  # noqa: E741


def test_ferramentas_trabalham_ao_mesmo_tempo(app):
    download, transcricao = _Tarefa(), _Tarefa()
    app._mostrar_pagina("youtube")
    app._iniciar_tarefa(download, download.liberar.wait)
    youtube, senha, transcrever = (app._paginas[c] for c in ("youtube", "senha", "transcrever"))
    assert _travada(youtube)
    assert not any(b.instate(["disabled"]) for b in senha.botoes)  # gerar senha continua livre

    app._mostrar_pagina("senha")
    app._gerar_senha()
    assert len(app.senha_gerada.get()) == 16

    app._iniciar_tarefa(transcricao, transcricao.liberar.wait, chave="transcrever")
    assert _travada(transcrever) and set(app._tarefas) == {"youtube", "transcrever"}
    assert "Baixar do YouTube" in app.label_status.cget("text") and "Transcrever" in app.label_status.cget("text")
    assert app._itens_menu["youtube"].cget("text").startswith("Baixar do YouTube · ")

    download.liberar.set()  # o download termina; a transcrição segue
    assert _esperar(app, lambda: "youtube" not in app._tarefas)
    assert not _travada(youtube) and _travada(transcrever)
    assert app._itens_menu["youtube"].cget("text") == "Baixar do YouTube"

    app._cancelar("transcrever")
    assert transcricao.cancelada and _esperar(app, lambda: not app._tarefas)
    assert app.label_status.cget("text") == "Pronto."


def test_mesma_ferramenta_nao_roda_duas_vezes(app, monkeypatch):
    avisos, tarefa = [], _Tarefa()
    monkeypatch.setattr(gui.messagebox, "showwarning", lambda *a: avisos.append(a))
    app._iniciar_tarefa(tarefa, tarefa.liberar.wait, chave="juntar")
    app._iniciar_tarefa(_Tarefa(), lambda: None, chave="juntar")
    assert len(avisos) == 1 and len(app._tarefas) == 1
    tarefa.liberar.set()
    assert _esperar(app, lambda: not app._tarefas)


def test_progresso_vai_para_a_tela_certa(app):
    tarefa = _Tarefa()
    app._iniciar_tarefa(tarefa, tarefa.liberar.wait, chave="comprimir_pdf")
    app._mostrar_progresso(40, "Convertendo: ", "comprimir_pdf")
    app._mostrar_progresso(99, "ignorado: ", "youtube")  # tela sem tarefa: ignora
    pagina = app._paginas["comprimir_pdf"]
    assert pagina.progresso["value"] == 40 and pagina.status.cget("text") == "Convertendo: 40%"
    assert app._itens_menu["comprimir_pdf"].cget("text").endswith("40%")
    tarefa.liberar.set()
    assert _esperar(app, lambda: not app._tarefas)


def test_erro_no_trabalho_tambem_destrava(app, monkeypatch):
    erros = []
    monkeypatch.setattr(gui.messagebox, "showerror", lambda *a: erros.append(a))

    def explode():
        raise RuntimeError("falhou")
    app._iniciar_tarefa(_Tarefa(), explode, chave="pdf_word")
    assert _esperar(app, lambda: not app._tarefas) and not _travada(app._paginas["pdf_word"])
    assert erros and "falhou" in erros[0][1]


def test_arrastar_arquivos_para_as_listas(app, tmp_path, monkeypatch):
    pdf, foto, audio = (tmp_path / n for n in ("a.pdf", "b.png", "d.mp3"))
    for arquivo in (pdf, foto, audio):
        arquivo.write_text("x")
    lista_pdf = next(lista for lista in app._listas if str(lista).startswith(str(app._paginas["juntar"].quadro)))
    avisos = []
    monkeypatch.setattr(gui.messagebox, "showwarning", lambda *a: avisos.append(a))
    app._adicionar_arquivos(lista_pdf, [str(tmp_path)], (".x",))  # pasta solta: nada compatível
    app._adicionar_arquivos(lista_pdf, [str(pdf), str(foto)], ("*.pdf",))
    assert lista_pdf.valores == [str(pdf)] and len(avisos) == 2

    app._soltar_transcrever(["https://youtu.be/dQw4w9WgXcQ", str(audio), str(foto)])
    rotulos = [v.rotulo for v in app.lista_transcrever.valores]
    assert rotulos == ["[YouTube]  https://youtu.be/dQw4w9WgXcQ", "[arquivo]  d.mp3"]


def test_arrastar_texto_e_arquivo_txt(app, tmp_path):
    txt = tmp_path / "nota.txt"
    txt.write_text("conteúdo do arquivo", encoding="utf-8")
    app._soltar_no_texto([str(txt)], str(txt))
    assert app._texto_utilitario() == "conteúdo do arquivo"
    app.text_utilitario.delete("1.0", "end")
    app._soltar_no_texto(["uma", "frase"], "uma frase")
    assert app._texto_utilitario() == "uma frase"


def test_menu_ganha_rolagem_quando_os_grupos_abertos_nao_cabem(app):
    app.root.geometry("1080x760")
    app.root.deiconify()
    app.root.update()
    assert not app.menu_rolagem.winfo_ismapped()  # tudo fechado: cabe, sem barra

    for grupo in app._grupos:
        app._alternar_grupo(grupo, aberto=True)
    app.root.update()
    assert app.menu_rolagem.winfo_ismapped()

    ultimo = app._itens_menu["senha"]
    app.menu_canvas.yview_moveto(1.0)
    app.root.update()
    fundo_menu = app.menu_canvas.winfo_rooty() + app.menu_canvas.winfo_height()
    assert ultimo.winfo_rooty() + ultimo.winfo_height() <= fundo_menu  # o último item aparece inteiro

    for grupo in app._grupos:
        app._alternar_grupo(grupo, aberto=False)
    app.root.update()
    assert not app.menu_rolagem.winfo_ismapped() and app.menu_canvas.yview()[0] == 0.0


def _escolher_whisper(app):
    from analisador.transcriber import MOTOR_WHISPER_TINY, MOTORES_TRANSCRICAO
    app.motor_transcricao.set(MOTORES_TRANSCRICAO[MOTOR_WHISPER_TINY])


def test_whisper_sem_complemento_recusado_volta_para_google(app, monkeypatch):
    from analisador import gui_paginas_texto
    from analisador.transcriber import MOTOR_GOOGLE
    perguntas = []
    monkeypatch.setattr(gui_paginas_texto, "whisper_instalado", lambda: False)
    monkeypatch.setattr(gui.messagebox, "askyesno", lambda *a: perguntas.append(a) or False)
    _escolher_whisper(app)
    app._oferecer_whisper()
    assert perguntas and "pip" not in perguntas[0][1] and "instalar" in perguntas[0][1]
    assert app._motor_escolhido() == MOTOR_GOOGLE and not app._tarefas


def test_whisper_sem_complemento_aceito_instala_pela_tela(app, monkeypatch):
    from analisador import gui_paginas_texto
    instalacoes, avisos = [], []

    class InstaladorFalso:
        def instalar(self):
            instalacoes.append(True)

        def cancelar(self):
            pass
    monkeypatch.setattr(gui_paginas_texto, "whisper_instalado", lambda: False)
    monkeypatch.setattr(gui_paginas_texto, "InstaladorWhisper", InstaladorFalso)
    monkeypatch.setattr(gui.messagebox, "askyesno", lambda *a: True)
    monkeypatch.setattr(gui.messagebox, "showinfo", lambda *a: avisos.append(a))
    _escolher_whisper(app)
    app._oferecer_whisper()
    assert _esperar(app, lambda: not app._tarefas)
    assert instalacoes and avisos and avisos[0][0] == "Whisper instalado"


def test_falha_ao_instalar_whisper_avisa_e_volta_para_google(app, monkeypatch):
    from analisador import gui_paginas_texto
    from analisador.transcriber import MOTOR_GOOGLE, WhisperIndisponivel
    erros = []

    class InstaladorQueFalha:
        def instalar(self):
            raise WhisperIndisponivel("Sem internet.")

        def cancelar(self):
            pass
    monkeypatch.setattr(gui_paginas_texto, "whisper_instalado", lambda: False)
    monkeypatch.setattr(gui_paginas_texto, "InstaladorWhisper", InstaladorQueFalha)
    monkeypatch.setattr(gui.messagebox, "askyesno", lambda *a: True)
    monkeypatch.setattr(gui.messagebox, "showerror", lambda *a: erros.append(a))
    _escolher_whisper(app)
    app._oferecer_whisper()
    assert _esperar(app, lambda: not app._tarefas)
    assert erros and "Sem internet." in erros[0][1] and app._motor_escolhido() == MOTOR_GOOGLE
