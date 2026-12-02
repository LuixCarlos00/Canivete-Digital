"""Interface gráfica (Tkinter + ttk).

Regra de ouro do Tkinter: widgets só podem ser alterados pela thread principal.
Por isso as threads de trabalho nunca tocam na interface: elas colocam funções
numa fila (``_fila_ui``) que a thread principal esvazia a cada 100 ms.
"""

import os
import queue
import sys
import threading
import tkinter as tk
import traceback
from datetime import datetime
from tkinter import filedialog, font as tkfont, messagebox, ttk

from . import atualizador, config
from .conversor import (
    DIVIDIR,
    FERRAMENTAS,
    IMAGENS_PDF,
    JUNTAR,
    MARCA_DAGUA,
    PROTEGER,
    REMOVER_SENHA,
    ROTACIONAR,
    ConversorEmLote,
    arquivo_compativel,
    extensoes_da_ferramenta,
)
from .downloader import (
    TIPO_AUDIO,
    TIPO_AUDIO_MP3,
    TIPO_VIDEO,
    DownloadCancelado,
    Downloader,
    limpar_sobras_temporarias,
)
from .ferramentas_pdf import ANGULOS_ROTACAO, ConversaoCancelada, IntervaloInvalido, interpretar_intervalo
from .gui_ferramentas import AbasFerramentasMixin
from .lote_transcricao import TIPO_ARQUIVO, TIPO_LINK, ItemTranscricao, TranscritorEmLote
from .transcricao_youtube import ORIGEM_LEGENDA
from .resumo import MODO_CLAUDE, MODO_LOCAL, MODOS_RESUMO, ErroResumo, Resumidor, ResumoCancelado, chave_do_ambiente
from .transcriber import MOTOR_GOOGLE, MOTORES_TRANSCRICAO, TranscricaoCancelada, whisper_instalado
from .utils import (
    abrir_pasta,
    e_url_youtube_valida,
    extrair_urls,
    caminho_sem_conflito,
    garantir_pasta,
    mensagem_de_erro_amigavel,
    mover_itens,
)

INTERVALO_FILA_MS = 100

PALETAS = {
    "claro": {
        "fundo": "#EEF1F6", "painel": "#FFFFFF", "texto": "#1F2937", "suave": "#6B7280",
        "destaque": "#2563EB", "destaque_ativo": "#1D4ED8", "borda": "#D1D5DB",
        "campo": "#FFFFFF", "selecao": "#DBEAFE", "perigo": "#DC2626", "perigo_ativo": "#B91C1C",
    },
    "escuro": {
        "fundo": "#0F172A", "painel": "#1E293B", "texto": "#F1F5F9", "suave": "#94A3B8",
        "destaque": "#3B82F6", "destaque_ativo": "#2563EB", "borda": "#334155",
        "campo": "#0F172A", "selecao": "#1E3A8A", "perigo": "#EF4444", "perigo_ativo": "#DC2626",
    },
}


class Tooltip:
    """Dica flutuante simples para widgets ttk, que não têm opção nativa de tooltip."""

    def __init__(self, widget, texto):
        self.widget = widget
        self.texto = texto
        self.janela = None
        widget.bind("<Enter>", self._mostrar)
        widget.bind("<Leave>", self._ocultar)
        widget.bind("<ButtonPress>", self._ocultar)
        widget.bind("<Destroy>", self._ocultar)

    def _mostrar(self, _evento=None):
        if self.janela is not None or not self.widget.winfo_viewable():
            return
        x = self.widget.winfo_rootx() + self.widget.winfo_width() // 2
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 8
        self.janela = tk.Toplevel(self.widget)
        self.janela.wm_overrideredirect(True)
        self.janela.wm_attributes("-topmost", True)
        self.janela.geometry(f"+{x}+{y}")
        tk.Label(self.janela, text=self.texto, justify=tk.LEFT, background="#0F172A",
                 foreground="#F1F5F9", relief=tk.SOLID, borderwidth=1, padx=8, pady=5,
                 font="TkSmallCaptionFont").pack()

    def _ocultar(self, _evento=None):
        if self.janela is not None:
            self.janela.destroy()
            self.janela = None


class ListaDeItens(ttk.Frame):
    """Lista com barra de rolagem, botões de remover/limpar e contador de itens.

    Guarda o valor real de cada linha (link, caminho ou ``ItemTranscricao``) separado
    do texto exibido, e ignora itens repetidos.
    """

    def __init__(self, pai, nome_item="item", altura=8, com_ordenacao=False, ao_mudar=None):
        """
        Args:
            pai (tk.Widget): widget pai.
            nome_item (str): usado no contador (ex.: "link" -> "3 link(s) na lista").
            altura (int): quantidade de linhas visíveis.
            com_ordenacao (bool): mostra os botões Subir/Descer (quando a ordem importa).
            ao_mudar (Callable[[], None] | None): chamado quando itens entram/saem ou a seleção muda.
        """
        super().__init__(pai, style="Painel.TFrame")
        self._valores = []
        self._ao_mudar = ao_mudar
        self._nome_item = nome_item
        self.bloqueada = False  # durante uma operação a lista não pode ser alterada pelo usuário

        self.listbox = tk.Listbox(self, height=altura, selectmode=tk.EXTENDED, activestyle="none",
                                  relief=tk.FLAT, borderwidth=0, highlightthickness=1)
        rolagem = ttk.Scrollbar(self, orient=tk.VERTICAL, command=self.listbox.yview)
        self.listbox.configure(yscrollcommand=rolagem.set)
        self.listbox.grid(row=0, column=0, sticky="nsew")
        rolagem.grid(row=0, column=1, sticky="ns")
        self.listbox.bind("<Delete>", lambda _e: self.remover_selecionados())
        if ao_mudar:
            self.listbox.bind("<<ListboxSelect>>", lambda _e: ao_mudar())

        barra = ttk.Frame(self, style="Painel.TFrame")
        barra.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(6, 0))
        self._botoes_ordenacao = []
        if com_ordenacao:
            for texto, delta in (("Subir", -1), ("Descer", 1)):
                botao = ttk.Button(barra, text=texto, command=lambda d=delta: self.mover(d))
                botao.pack(side=tk.LEFT, padx=(0, 6))
                self._botoes_ordenacao.append(botao)
        self.botao_remover = ttk.Button(barra, text="Remover selecionados", command=self.remover_selecionados)
        self.botao_remover.pack(side=tk.LEFT)
        self.botao_limpar = ttk.Button(barra, text="Limpar lista", command=self.limpar)
        self.botao_limpar.pack(side=tk.LEFT, padx=6)
        self.contador = ttk.Label(barra, style="Dica.TLabel")
        self.contador.pack(side=tk.RIGHT)

        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        self._atualizar_contador()

    @property
    def valores(self):
        """list: cópia dos valores na ordem da lista."""
        return list(self._valores)

    @property
    def botoes(self):
        """list[ttk.Button]: botões que devem ser travados durante uma operação."""
        return self._botoes_ordenacao + [self.botao_remover, self.botao_limpar]

    def adicionar(self, valor, rotulo):
        """Adiciona um item, se ainda não estiver na lista.

        Args:
            valor (object): valor real do item.
            rotulo (str): texto exibido.

        Returns:
            bool: True se foi adicionado (False se já existia).
        """
        if self.bloqueada or valor in self._valores:
            return False
        self._valores.append(valor)
        self.listbox.insert(tk.END, f"  {rotulo}")  # Listbox não tem padding interno
        self.listbox.see(tk.END)
        self._atualizar_contador()
        return True

    def mover(self, delta):
        """Sobe (-1) ou desce (+1) as linhas selecionadas, mantendo-as selecionadas.

        Args:
            delta (int): -1 sobe, +1 desce.
        """
        if self.bloqueada:
            return
        rotulos = list(self.listbox.get(0, tk.END))
        indices = list(self.listbox.curselection())
        pares, novos_indices = mover_itens(list(zip(self._valores, rotulos)), indices, delta)
        self._valores = [valor for valor, _ in pares]
        self.listbox.delete(0, tk.END)
        for _, rotulo in pares:
            self.listbox.insert(tk.END, rotulo)
        for indice in novos_indices:
            self.listbox.selection_set(indice)
        if novos_indices:
            self.listbox.see(novos_indices[0])

    def remover_selecionados(self):
        """Remove as linhas selecionadas."""
        if self.bloqueada:
            return
        for indice in sorted(self.listbox.curselection(), reverse=True):
            self.listbox.delete(indice)
            del self._valores[indice]
        self._atualizar_contador()

    def remover_valores(self, valores):
        """Remove da lista os valores indicados (ex.: os itens já processados com sucesso).

        Args:
            valores (Iterable): valores a remover; os que não estiverem na lista são ignorados.
        """
        remover = set(valores)
        for indice in range(len(self._valores) - 1, -1, -1):
            if self._valores[indice] in remover:
                self.listbox.delete(indice)
                del self._valores[indice]
        self._atualizar_contador()

    def limpar(self):
        """Esvazia a lista."""
        if self.bloqueada:
            return
        self.listbox.delete(0, tk.END)
        self._valores.clear()
        self._atualizar_contador()

    def selecionado(self):
        """O valor da primeira linha selecionada, ou o primeiro da lista, ou None se vazia.

        Returns:
            object | None: valor escolhido.
        """
        selecao = self.listbox.curselection()
        if selecao:
            return self._valores[selecao[0]]
        return self._valores[0] if self._valores else None

    def _atualizar_contador(self):
        if getattr(self, "_ao_mudar", None):
            self._ao_mudar()
        total = len(self._valores)
        self.contador.configure(
            text=f"{total} {self._nome_item}(s) na lista" if total else f"Nenhum {self._nome_item} na lista ainda")


class Aplicacao(AbasFerramentasMixin):
    """Janela principal com as abas Baixar, Transcrever, Documentos, Imagens, Mídia e Utilitários."""

    def __init__(self, root):
        """
        Args:
            root (tk.Tk): janela raiz do Tkinter.
        """
        self.root = root
        self._fila_ui = queue.Queue()
        self._tarefa_atual = None  # Downloader ou TranscritorEmLote em execução (para cancelar)
        self._thread_atual = None
        self._tema = "escuro"
        self._atualizacao_em_andamento = False
        self._aguardando_reinicio = False  # atualizado, mas ainda rodando o código antigo
        self._commit_atualizacao = None
        self._botoes_acao = []
        self._listas = []
        self._textos = []

        root.title(config.NOME_APP)
        self._definir_icone(root)
        root.geometry("980x800")
        root.minsize(820, 660)
        root.protocol("WM_DELETE_WINDOW", self._ao_fechar)

        self._configurar_fontes()
        self.estilo = ttk.Style(root)
        self.estilo.theme_use("clam")  # o tema "clam" aceita cores personalizadas em todos os sistemas

        self._montar_layout()
        self._aplicar_tema()
        self.root.after(INTERVALO_FILA_MS, self._processar_fila_ui)

    def _definir_icone(self, root):
        """Aplica o ícone do app (canivete) na janela, se os arquivos existirem.

        Falha silenciosa é aceitável: alguns ambientes Linux/Mac não suportam
        ``iconbitmap(default=...)`` e nem todo sistema tem os arquivos presentes.

        Args:
            root (tk.Tk): janela raiz do Tkinter.
        """
        pasta = os.path.join(os.path.dirname(__file__), "assets")
        try:
            ico = os.path.join(pasta, "icone.ico")
            if os.path.exists(ico):  # Windows usa o .ico na barra de título/tarefas
                root.iconbitmap(default=ico)
        except tk.TclError:
            pass
        try:
            png = os.path.join(pasta, "icone-64.png")
            if os.path.exists(png):  # PhotoImage funciona em todos os sistemas (ref. precisa ficar viva)
                self._icone_img = tk.PhotoImage(file=png)
                root.iconphoto(True, self._icone_img)
        except tk.TclError:
            pass

    # ------------------------------------------------------------------ layout

    def _configurar_fontes(self):
        familia = "Segoe UI" if sys.platform == "win32" else tkfont.nametofont("TkDefaultFont").actual("family")
        for nome in ("TkDefaultFont", "TkTextFont", "TkMenuFont"):
            tkfont.nametofont(nome).configure(family=familia, size=10)
        self.fonte_titulo = tkfont.Font(family=familia, size=17, weight="bold")
        self.fonte_secao = tkfont.Font(family=familia, size=11, weight="bold")
        self.fonte_botao_destaque = tkfont.Font(family=familia, size=10, weight="bold")

    def _montar_layout(self):
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(1, weight=1)

        cabecalho = ttk.Frame(self.root, padding=(20, 16, 20, 8))
        cabecalho.grid(row=0, column=0, sticky="ew")
        cabecalho.columnconfigure(0, weight=1)
        ttk.Label(cabecalho, text=config.NOME_APP, style="Titulo.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(cabecalho, text="Baixe e edite vídeos e áudios, transcreva falas, converta PDFs e imagens, e mais.",
                  style="Subtitulo.TLabel").grid(row=1, column=0, sticky="w")

        botoes_cabecalho = ttk.Frame(cabecalho)
        botoes_cabecalho.grid(row=0, column=1, rowspan=2, sticky="e")
        self.botao_atualizar = ttk.Button(botoes_cabecalho, text="Atualizar",
                                          command=self._verificar_atualizacao)
        self.botao_atualizar.pack(side=tk.LEFT, padx=(0, 8))
        Tooltip(self.botao_atualizar,
                "Verifica se há uma versão nova do programa no GitHub e, se houver, atualiza.")
        self.botao_tema = ttk.Button(botoes_cabecalho, text="Modo claro", command=self._alternar_tema)
        self.botao_tema.pack(side=tk.LEFT)

        abas = ttk.Notebook(self.root)
        abas.grid(row=1, column=0, sticky="nsew", padx=20)
        # Rótulos curtos: com 6 abas, os nomes longos não cabem na largura da janela.
        abas.add(self._montar_aba_video_audio(abas), text=" Vídeo e áudio ")
        abas.add(self._montar_aba_transcrever(abas), text=" Transcrever ")
        abas.add(self._montar_aba_converter(abas), text=" Documentos PDF ")
        abas.add(self._montar_aba_imagens(abas), text=" Imagens ")
        abas.add(self._montar_aba_utilitarios(abas), text=" Utilitários ")

        self._montar_rodape()

    def _secao(self, pai, linha, titulo, dica=None):
        ttk.Label(pai, text=titulo, style="Secao.TLabel").grid(row=linha, column=0, sticky="w", pady=(10, 0))
        if dica:
            ttk.Label(pai, text=dica, style="Dica.TLabel", wraplength=820, justify=tk.LEFT) \
                .grid(row=linha + 1, column=0, sticky="w", pady=(2, 6))

    def _campo_de_link(self, pai, linha, ao_adicionar, texto_botao="Adicionar"):
        """Campo para colar links + botões Colar e Adicionar. Retorna (frame, entry)."""
        frame = ttk.Frame(pai, style="Painel.TFrame")
        frame.grid(row=linha, column=0, sticky="ew")
        frame.columnconfigure(0, weight=1)
        entry = ttk.Entry(frame)
        entry.grid(row=0, column=0, sticky="ew", ipady=3)
        entry.bind("<Return>", lambda _e: ao_adicionar())
        self._botao(frame, "Colar", lambda: self._colar_e_adicionar(entry, ao_adicionar)) \
            .grid(row=0, column=1, padx=(8, 0))
        self._botao(frame, texto_botao, ao_adicionar).grid(row=0, column=2, padx=(8, 0))
        return frame, entry

    def _nova_lista(self, pai, nome_item, altura, com_ordenacao=False, ao_mudar=None):
        """Cria uma ``ListaDeItens`` já registrada para tema e travamento durante operações."""
        lista = ListaDeItens(pai, nome_item=nome_item, altura=altura, com_ordenacao=com_ordenacao, ao_mudar=ao_mudar)
        self._listas.append(lista)
        return lista

    def _montar_aba_video_audio(self, abas):
        """Aba única de vídeo e áudio: baixar do YouTube ou editar arquivos do computador.

        As duas partes têm listas diferentes (links x arquivos), então ficam em painéis separados
        e a escolha no topo só alterna qual aparece; o que estiver nas listas é preservado.
        """
        aba = ttk.Frame(abas, style="Painel.TFrame")
        aba.columnconfigure(0, weight=1)
        aba.rowconfigure(1, weight=1)

        seletor = ttk.Frame(aba, style="Painel.TFrame", padding=(18, 16, 18, 0))
        seletor.grid(row=0, column=0, sticky="ew")
        ttk.Label(seletor, text="De onde vem o vídeo ou áudio?", style="Secao.TLabel").pack(side=tk.LEFT)
        self.origem_video_audio = tk.StringVar(value="youtube")
        paineis = {"youtube": self._montar_aba_baixar(aba), "computador": self._montar_aba_midia(aba)}
        for valor, texto in (("youtube", "Baixar do YouTube (link)"), ("computador", "Editar arquivo do computador")):
            ttk.Radiobutton(seletor, text=texto, value=valor, variable=self.origem_video_audio, style="Painel.TRadiobutton",
                            command=lambda: self._alternar_frames(paineis, self.origem_video_audio.get())) \
                .pack(side=tk.LEFT, padx=(24, 0))
        ttk.Separator(aba).grid(row=0, column=0, sticky="sew", padx=18)
        for painel in paineis.values():
            painel.grid(row=1, column=0, sticky="nsew")
        self._alternar_frames(paineis, "youtube")
        return aba

    def _montar_aba_baixar(self, abas):
        aba = ttk.Frame(abas, style="Painel.TFrame", padding=18)
        aba.columnconfigure(0, weight=1)
        aba.rowconfigure(3, weight=1)

        self._secao(aba, 0, "1. Adicione os links",
                    "Cole um ou vários links de uma vez (um por linha, ou separados por espaço/vírgula) "
                    "e clique em Adicionar. O botão Colar já cola e adiciona.")
        _, self.entry_baixar = self._campo_de_link(aba, 2, self._adicionar_links_baixar)

        self.lista_baixar = ListaDeItens(aba, nome_item="link")
        self.lista_baixar.grid(row=3, column=0, sticky="nsew", pady=(10, 0))
        self._listas.append(self.lista_baixar)

        self._secao(aba, 4, "2. Escolha o formato")
        formatos = ttk.Frame(aba, style="Painel.TFrame")
        formatos.grid(row=5, column=0, sticky="w", pady=(4, 0))
        self.formato = tk.StringVar(value=TIPO_VIDEO)
        ttk.Radiobutton(formatos, text="Vídeo  (MP4, até 1080p)", value=TIPO_VIDEO, variable=self.formato,
                        style="Painel.TRadiobutton").pack(side=tk.LEFT)
        ttk.Radiobutton(formatos, text="Áudio  (M4A)", value=TIPO_AUDIO, variable=self.formato,
                        style="Painel.TRadiobutton").pack(side=tk.LEFT, padx=(24, 0))
        ttk.Radiobutton(formatos, text="Áudio  (MP3)", value=TIPO_AUDIO_MP3, variable=self.formato,
                        style="Painel.TRadiobutton").pack(side=tk.LEFT, padx=(24, 0))

        self._botao(aba, "Baixar tudo", self._baixar, destaque=True).grid(row=6, column=0, sticky="e", pady=(14, 0))
        return aba

    def _montar_aba_transcrever(self, abas):
        aba = ttk.Frame(abas, style="Painel.TFrame", padding=18)
        aba.columnconfigure(0, weight=1)
        aba.rowconfigure(4, weight=1)
        aba.rowconfigure(9, weight=2)

        self._secao(aba, 0, "1. Adicione links do YouTube e/ou arquivos de áudio",
                    "Cole links e clique em Adicionar, ou escolha vários arquivos de áudio do computador "
                    "de uma vez (segure Ctrl para selecionar mais de um).")
        frame_link, self.entry_transcrever = self._campo_de_link(
            aba, 2, self._adicionar_links_transcrever, texto_botao="Adicionar link")
        self._botao(frame_link, "Escolher arquivos de áudio...", self._escolher_arquivos) \
            .grid(row=0, column=3, padx=(8, 0))

        ttk.Frame(aba, style="Painel.TFrame", height=10).grid(row=3, column=0)
        self.lista_transcrever = ListaDeItens(aba, nome_item="item", altura=6)
        self.lista_transcrever.grid(row=4, column=0, sticky="nsew")
        self._listas.append(self.lista_transcrever)

        self._secao(aba, 5, "2. Opções",
                    "Arquivos de áudio e vídeos sem legenda usam reconhecimento de voz. O Google precisa de "
                    "internet; o Whisper roda no computador, sem internet, e já pontua o texto.")
        self.usar_legendas = tk.BooleanVar(value=True)
        opcoes = ttk.Frame(aba, style="Painel.TFrame")
        opcoes.grid(row=7, column=0, sticky="w")
        ttk.Checkbutton(opcoes, text="Usar a legenda do YouTube quando o vídeo tiver (muito mais rápido)",
                        variable=self.usar_legendas, style="Painel.TCheckbutton").grid(row=0, column=0, columnspan=2, sticky="w")
        ttk.Label(opcoes, text="Reconhecimento de voz:", style="Dica.TLabel").grid(row=1, column=0, sticky="w", pady=(6, 0))
        self.motor_transcricao = tk.StringVar(value=MOTORES_TRANSCRICAO[MOTOR_GOOGLE])
        ttk.Combobox(opcoes, textvariable=self.motor_transcricao, values=list(MOTORES_TRANSCRICAO.values()),
                     state="readonly", width=38).grid(row=1, column=1, sticky="w", padx=(8, 0), pady=(6, 0))

        self._botao(aba, "Transcrever tudo", self._transcrever, destaque=True) \
            .grid(row=7, column=0, sticky="se")

        cabecalho_resultado = ttk.Frame(aba, style="Painel.TFrame")
        cabecalho_resultado.grid(row=8, column=0, sticky="ew", pady=(14, 4))
        ttk.Label(cabecalho_resultado, text="Resultado", style="Secao.TLabel").pack(side=tk.LEFT)
        ttk.Button(cabecalho_resultado, text="Copiar texto", command=self._copiar_resultado).pack(side=tk.RIGHT)
        self._botao(cabecalho_resultado, "Resumir texto", self._pedir_resumo).pack(side=tk.RIGHT, padx=(0, 6))

        frame_texto = ttk.Frame(aba, style="Painel.TFrame")
        frame_texto.grid(row=9, column=0, sticky="nsew")
        frame_texto.columnconfigure(0, weight=1)
        frame_texto.rowconfigure(0, weight=1)
        self.text_resultado = tk.Text(frame_texto, height=7, wrap=tk.WORD, relief=tk.FLAT, font="TkTextFont",
                                      borderwidth=0, highlightthickness=1, padx=8, pady=6)
        rolagem = ttk.Scrollbar(frame_texto, orient=tk.VERTICAL, command=self.text_resultado.yview)
        self.text_resultado.configure(yscrollcommand=rolagem.set)
        self.text_resultado.grid(row=0, column=0, sticky="nsew")
        rolagem.grid(row=0, column=1, sticky="ns")
        self._textos.append(self.text_resultado)
        return aba

    def _montar_aba_converter(self, abas):
        aba = ttk.Frame(abas, style="Painel.TFrame", padding=18)
        aba.columnconfigure(0, weight=1)
        aba.rowconfigure(5, weight=1)

        self._secao(aba, 0, "1. Escolha o que fazer")
        ferramentas = ttk.Frame(aba, style="Painel.TFrame")
        ferramentas.grid(row=1, column=0, sticky="w", pady=(4, 0))
        self.ferramenta = tk.StringVar(value=JUNTAR)
        self._ferramenta_anterior = JUNTAR
        for posicao, (chave, rotulo) in enumerate(FERRAMENTAS.items()):
            ttk.Radiobutton(ferramentas, text=rotulo, value=chave, variable=self.ferramenta,
                            command=self._ao_trocar_ferramenta, style="Painel.TRadiobutton") \
                .grid(row=posicao // 4, column=posicao % 4, sticky="w", padx=(0, 28), pady=2)

        self._secao(aba, 2, "2. Adicione os arquivos",
                    "Escolha um ou vários arquivos (segure Ctrl para selecionar mais de um). "
                    "Em Juntar e Imagens → PDF, a ordem da lista é a ordem das páginas.")
        self._botao(aba, "Escolher arquivos...", self._escolher_arquivos_converter) \
            .grid(row=4, column=0, sticky="w")

        self.lista_converter = ListaDeItens(aba, nome_item="arquivo", altura=7, com_ordenacao=True)
        self.lista_converter.grid(row=5, column=0, sticky="nsew", pady=(10, 0))
        self._listas.append(self.lista_converter)

        # Opções que só fazem sentido em "Dividir PDF" (aparecem/somem ao trocar de ferramenta).
        self.frame_dividir = ttk.Frame(aba, style="Painel.TFrame")
        self.frame_dividir.grid(row=6, column=0, sticky="w", pady=(10, 0))
        self.modo_dividir = tk.StringVar(value="cada")
        ttk.Radiobutton(self.frame_dividir, text="Cada página vira um PDF", value="cada",
                        variable=self.modo_dividir, style="Painel.TRadiobutton").pack(side=tk.LEFT)
        ttk.Radiobutton(self.frame_dividir, text="Só as páginas:", value="paginas",
                        variable=self.modo_dividir, style="Painel.TRadiobutton").pack(side=tk.LEFT, padx=(24, 6))
        self.entry_paginas = ttk.Entry(self.frame_dividir, width=18)
        self.entry_paginas.pack(side=tk.LEFT)
        # Digitar as páginas já escolhe a opção "Só as páginas".
        self.entry_paginas.bind("<Key>", lambda _e: self.modo_dividir.set("paginas"))

        frame_senha = ttk.Frame(aba, style="Painel.TFrame")
        self.label_senha_pdf = ttk.Label(frame_senha, text="Senha:", style="Dica.TLabel")
        self.label_senha_pdf.pack(side=tk.LEFT)
        self.entry_senha_pdf = ttk.Entry(frame_senha, width=24, show="•")
        self.entry_senha_pdf.pack(side=tk.LEFT, padx=(8, 0))

        frame_girar = ttk.Frame(aba, style="Painel.TFrame")
        self.angulo_rotacao = tk.IntVar(value=90)
        for angulo in ANGULOS_ROTACAO:
            ttk.Radiobutton(frame_girar, text=f"{angulo}°", value=angulo, variable=self.angulo_rotacao,
                            style="Painel.TRadiobutton").pack(side=tk.LEFT, padx=(0, 16))
        ttk.Label(frame_girar, text="Páginas (vazio = todas):", style="Dica.TLabel").pack(side=tk.LEFT, padx=(8, 6))
        self.entry_paginas_girar = ttk.Entry(frame_girar, width=14)
        self.entry_paginas_girar.pack(side=tk.LEFT)

        frame_marca = ttk.Frame(aba, style="Painel.TFrame")
        ttk.Label(frame_marca, text="Texto da marca d'água:", style="Dica.TLabel").pack(side=tk.LEFT)
        self.entry_marca = ttk.Entry(frame_marca, width=30)
        self.entry_marca.insert(0, "CONFIDENCIAL")
        self.entry_marca.pack(side=tk.LEFT, padx=(8, 0))

        # Opções que só aparecem para a ferramenta que as usa.
        self._frames_pdf = {DIVIDIR: self.frame_dividir, PROTEGER: frame_senha, REMOVER_SENHA: frame_senha,
                            ROTACIONAR: frame_girar, MARCA_DAGUA: frame_marca}
        for frame in set(self._frames_pdf.values()):
            frame.grid(row=6, column=0, sticky="w", pady=(10, 0))
            frame.grid_remove()

        self._botao(aba, "Converter", self._converter, destaque=True).grid(row=7, column=0, sticky="e", pady=(14, 0))
        return aba

    def _montar_rodape(self):
        rodape = ttk.Frame(self.root, padding=(20, 10, 20, 14))
        rodape.grid(row=2, column=0, sticky="ew")
        rodape.columnconfigure(0, weight=1)

        self.progresso = ttk.Progressbar(rodape, orient=tk.HORIZONTAL, mode="determinate", maximum=100)
        self.progresso.grid(row=0, column=0, columnspan=3, sticky="ew")
        self.label_status = ttk.Label(rodape, text="Pronto.", style="Subtitulo.TLabel")
        self.label_status.grid(row=1, column=0, sticky="w", pady=(6, 0))

        self.botao_cancelar = ttk.Button(rodape, text="Cancelar", command=self._cancelar, style="Perigo.TButton")
        # O botão Cancelar só aparece (grid) enquanto há uma operação em andamento.
        ttk.Button(rodape, text="Abrir pasta dos arquivos", command=self._abrir_pasta_base) \
            .grid(row=1, column=2, sticky="e", pady=(6, 0))
        ttk.Label(rodape, text=f"Os arquivos são salvos em: {config.PASTA_BASE}", style="Subtitulo.TLabel") \
            .grid(row=2, column=0, columnspan=3, sticky="w", pady=(4, 0))

    def _botao(self, pai, texto, comando, destaque=False):
        botao = ttk.Button(pai, text=texto, command=comando, style="Destaque.TButton" if destaque else "TButton")
        self._botoes_acao.append(botao)
        return botao

    # -------------------------------------------------------------------- tema

    def _alternar_tema(self):
        self._tema = "escuro" if self._tema == "claro" else "claro"
        self._aplicar_tema()

    def _aplicar_tema(self):
        c = PALETAS[self._tema]
        e = self.estilo
        self.root.configure(bg=c["fundo"])

        e.configure(".", background=c["fundo"], foreground=c["texto"], bordercolor=c["borda"],
                    lightcolor=c["borda"], darkcolor=c["borda"], troughcolor=c["fundo"],
                    fieldbackground=c["campo"], selectbackground=c["selecao"], selectforeground=c["texto"])
        e.configure("TFrame", background=c["fundo"])
        e.configure("Painel.TFrame", background=c["painel"])
        e.configure("TLabel", background=c["fundo"], foreground=c["texto"])
        e.configure("Titulo.TLabel", background=c["fundo"], font=self.fonte_titulo)
        e.configure("Subtitulo.TLabel", background=c["fundo"], foreground=c["suave"])
        e.configure("Secao.TLabel", background=c["painel"], font=self.fonte_secao)
        e.configure("Dica.TLabel", background=c["painel"], foreground=c["suave"])

        e.configure("TButton", padding=(12, 6), background=c["painel"], foreground=c["texto"])
        e.map("TButton", background=[("disabled", c["fundo"]), ("active", c["selecao"])],
              foreground=[("disabled", c["suave"])])
        e.configure("Destaque.TButton", padding=(22, 8), background=c["destaque"], foreground="white",
                    bordercolor=c["destaque"], font=self.fonte_botao_destaque)
        e.map("Destaque.TButton", background=[("disabled", c["borda"]), ("active", c["destaque_ativo"])],
              foreground=[("disabled", c["suave"])])
        e.configure("Perigo.TButton", background=c["perigo"], foreground="white", bordercolor=c["perigo"])
        e.map("Perigo.TButton", background=[("active", c["perigo_ativo"])])

        e.configure("TEntry", fieldbackground=c["campo"], foreground=c["texto"], insertcolor=c["texto"], padding=5)
        e.map("TEntry", bordercolor=[("focus", c["destaque"])],
              fieldbackground=[("readonly", c["campo"])], foreground=[("readonly", c["texto"])])
        for estilo in ("TCombobox", "TSpinbox"):
            e.configure(estilo, fieldbackground=c["campo"], foreground=c["texto"], background=c["painel"],
                        arrowcolor=c["texto"], insertcolor=c["texto"], padding=4)
            e.map(estilo, fieldbackground=[("readonly", c["campo"])], foreground=[("readonly", c["texto"])],
                  selectbackground=[("readonly", c["campo"])], selectforeground=[("readonly", c["texto"])],
                  bordercolor=[("focus", c["destaque"])])
        # A lista que abre no Combobox é um Listbox "clássico": só aceita cor via option database.
        for opcao, cor in (("background", c["campo"]), ("foreground", c["texto"]),
                           ("selectBackground", c["selecao"]), ("selectForeground", c["texto"])):
            self.root.option_add(f"*TCombobox*Listbox.{opcao}", cor)
        for estilo in ("Painel.TRadiobutton", "Painel.TCheckbutton"):
            e.configure(estilo, background=c["painel"], foreground=c["texto"], indicatorbackground=c["campo"],
                        indicatorforeground=c["destaque"])
            e.map(estilo, background=[("active", c["painel"])], indicatorbackground=[("selected", c["campo"])])

        e.configure("TNotebook", background=c["fundo"], borderwidth=0, tabmargins=(0, 0, 0, 0))
        e.configure("TNotebook.Tab", padding=(16, 8), background=c["fundo"], foreground=c["suave"],
                    font=self.fonte_secao)
        e.map("TNotebook.Tab", background=[("selected", c["painel"])], foreground=[("selected", c["texto"])],
              expand=[("selected", (0, 0, 0, 0))])
        e.configure("Horizontal.TProgressbar", background=c["destaque"], troughcolor=c["borda"],
                    bordercolor=c["borda"], thickness=10)
        e.configure("Vertical.TScrollbar", background=c["painel"], troughcolor=c["fundo"], arrowcolor=c["suave"])

        # Widgets tk "clássicos" (Listbox/Text) não seguem o ttk.Style: cores aplicadas direto.
        for lista in self._listas:
            lista.listbox.configure(bg=c["campo"], fg=c["texto"], selectbackground=c["selecao"],
                                    selectforeground=c["texto"], highlightbackground=c["borda"],
                                    highlightcolor=c["destaque"])
        for texto in self._textos:
            texto.configure(bg=c["campo"], fg=c["texto"], insertbackground=c["texto"],
                            highlightbackground=c["borda"], highlightcolor=c["destaque"],
                            selectbackground=c["selecao"], selectforeground=c["texto"])

        for widget in getattr(self, "_com_tema_proprio", []):  # widgets com desenho próprio (Canvas)
            widget.aplicar_tema(c)
        self.botao_tema.configure(text="Modo escuro" if self._tema == "claro" else "Modo claro")

    # ---------------------------------------------------- comunicação threads

    def _na_ui(self, funcao, *args):
        """Agenda ``funcao(*args)`` para rodar na thread principal (seguro a partir de qualquer thread)."""
        self._fila_ui.put((funcao, args))

    def _processar_fila_ui(self):
        # O reagendamento fica no fim (e no finally): assim nunca há timer pendente enquanto um
        # messagebox aberto aqui dentro roda seu laço de eventos, evitando execução reentrante.
        try:
            while True:
                try:
                    funcao, args = self._fila_ui.get_nowait()
                except queue.Empty:
                    break
                try:
                    funcao(*args)
                except Exception:  # noqa: BLE001 - um erro não pode parar a fila (botões ficariam travados)
                    traceback.print_exc()
        finally:
            self.root.after(INTERVALO_FILA_MS, self._processar_fila_ui)

    def _mostrar_progresso(self, percentual, texto):
        self.progresso["value"] = percentual
        self.label_status.configure(text=f"{texto}{percentual:.0f}%")

    def _iniciar_tarefa(self, tarefa, alvo):
        """Trava os botões, mostra o Cancelar e roda ``alvo`` numa thread de fundo."""
        if self._tarefa_atual is not None:
            messagebox.showwarning("Aguarde", "Já existe uma operação em andamento.")
            return
        self._tarefa_atual = tarefa
        for botao in self._botoes_acao + [b for lista in self._listas for b in lista.botoes]:
            botao.state(["disabled"])
        for lista in self._listas:
            lista.bloqueada = True  # também vale para Enter no campo e Delete na lista
        self.botao_cancelar.grid(row=1, column=1, sticky="e", padx=8, pady=(6, 0))
        self._thread_atual = threading.Thread(target=alvo, daemon=True)
        self._thread_atual.start()

    def _finalizar_tarefa(self):
        self._tarefa_atual = None
        for botao in self._botoes_acao + [b for lista in self._listas for b in lista.botoes]:
            botao.state(["!disabled"])
        for lista in self._listas:
            lista.bloqueada = False
        self.botao_cancelar.grid_remove()
        self.progresso["value"] = 0
        self.label_status.configure(text="Pronto.")

    def _cancelar(self):
        if self._tarefa_atual is not None:
            self._tarefa_atual.cancelar()
            self.label_status.configure(text="Cancelando...")

    # ------------------------------------------------------------- atualização

    def _preparar_atualizacao(self, texto_status):
        self._atualizacao_em_andamento = True
        self.botao_atualizar.state(["disabled"])
        for botao in self._botoes_acao + [b for lista in self._listas for b in lista.botoes]:
            botao.state(["disabled"])
        for lista in self._listas:
            lista.bloqueada = True
        self.label_status.configure(text=texto_status)

    def _finalizar_processo_atualizacao(self):
        self._atualizacao_em_andamento = False
        self._commit_atualizacao = None
        self.botao_atualizar.state(["!disabled"])
        for botao in self._botoes_acao + [b for lista in self._listas for b in lista.botoes]:
            botao.state(["!disabled"])
        for lista in self._listas:
            lista.bloqueada = False
        self.label_status.configure(text="Pronto.")

    def _verificar_atualizacao(self):
        if self._atualizacao_em_andamento or self._aguardando_reinicio:
            return
        if self._tarefa_atual is not None:
            messagebox.showwarning("Aguarde", "Já existe uma operação em andamento.")
            return
        self._preparar_atualizacao("Verificando atualizações...")
        threading.Thread(target=self._trabalho_verificar_atualizacao, daemon=True).start()

    def _trabalho_verificar_atualizacao(self):
        try:
            resultado = atualizador.verificar_atualizacao()
        except Exception as erro:  # noqa: BLE001 - erro de rede/API vira mensagem ao usuário
            resultado = {"status": atualizador.ERRO, "mensagem": mensagem_de_erro_amigavel(erro)}
        self._na_ui(self._concluir_verificacao_atualizacao, resultado)

    def _concluir_verificacao_atualizacao(self, resultado):
        if resultado.get("status") == atualizador.DESATUALIZADO:
            self._commit_atualizacao = resultado.get("remoto")
            if messagebox.askyesno(
                    "Atualização disponível",
                    "Há uma versão mais recente no GitHub. Deseja atualizar o programa agora?"):
                self.label_status.configure(text="Atualizando o programa...")
                threading.Thread(target=self._trabalho_atualizar, daemon=True).start()
                return
        self._finalizar_processo_atualizacao()
        status = resultado.get("status")
        if status == atualizador.ATUALIZADO:
            messagebox.showinfo("Atualizações", "O programa já está na última versão do GitHub.")
        elif status != atualizador.DESATUALIZADO:
            messagebox.showerror("Não foi possível verificar",
                                 resultado.get("mensagem", "Tente novamente mais tarde."))

    def _trabalho_atualizar(self):
        try:
            resultado = atualizador.atualizar(commit=self._commit_atualizacao)
        except Exception as erro:  # noqa: BLE001 - falha de download/pip vira mensagem ao usuário
            resultado = {"status": atualizador.ERRO, "mensagem": mensagem_de_erro_amigavel(erro)}
        self._na_ui(self._concluir_atualizacao, resultado)

    def _concluir_atualizacao(self, resultado):
        status = resultado.get("status")
        if status == atualizador.ATUALIZADO:
            self._oferecer_reinicio()
            return
        self._finalizar_processo_atualizacao()
        if status in (atualizador.CODIGO_FONTE, atualizador.PORTATIL):
            messagebox.showinfo("Atualização", resultado.get("mensagem", "Atualização indisponível."))
        else:
            messagebox.showerror("Não foi possível atualizar",
                                 resultado.get("mensagem", "Tente novamente mais tarde."))

    def _oferecer_reinicio(self):
        """Depois de atualizar, reabre o programa ou mantém tudo travado até ele ser reaberto.

        Este processo ainda tem o código antigo na memória, e o pip já trocou as bibliotecas: usar o
        programa assim misturaria as duas versões (ex.: o downloader antigo com o pytubefix novo).
        """
        self._atualizacao_em_andamento = False
        self._aguardando_reinicio = True
        self.label_status.configure(text="Programa atualizado. Reabra para usar a nova versão.")
        if not messagebox.askyesno(
                "Atualização concluída",
                "O programa foi atualizado. Deseja reiniciar agora para usar a nova versão?\n\n"
                "Até reiniciar, os botões ficam desativados."):
            return
        try:
            atualizador.reiniciar()
        except Exception as erro:  # noqa: BLE001 - falha ao reabrir vira orientação ao usuário
            messagebox.showerror("Não foi possível reiniciar", mensagem_de_erro_amigavel(erro))
            return
        self.root.destroy()

    def _ao_fechar(self):
        if hasattr(self, "previa_corte"):
            self.previa_corte.parar()  # não deixa o player do "Assistir trecho" aberto sozinho
        if self._aguardando_reinicio:
            self.root.destroy()
            return
        if self._atualizacao_em_andamento:
            if not messagebox.askokcancel(
                    "Sair", "Há uma atualização em andamento. Fechar agora pode interrompê-la. Deseja sair?"):
                return
            self.root.destroy()
            return
        # Guarda referências antes do diálogo: a tarefa pode terminar enquanto ele está aberto.
        tarefa, thread = self._tarefa_atual, self._thread_atual
        if tarefa is not None:
            if not messagebox.askokcancel("Sair", "Há uma operação em andamento. Deseja cancelar e sair?"):
                return
            tarefa.cancelar()
            if thread is not None:
                # Dá tempo para o download cancelado apagar o arquivo incompleto.
                thread.join(timeout=3)
        self.root.destroy()

    def _progresso_em_lote(self, prefixo_etapa=""):
        """Cria callbacks (ao_iniciar_item, ao_status, ao_progredir) que mostram o progresso geral do lote."""
        estado = {"indice": 1, "total": 1, "etapa": prefixo_etapa}

        def ao_iniciar_item(indice, total, _item):
            estado["indice"], estado["total"] = indice, total

        def ao_status(texto):
            estado["etapa"] = texto

        def ao_progredir(percentual_item):
            geral = ((estado["indice"] - 1) + percentual_item / 100) / estado["total"] * 100
            texto = f"Item {estado['indice']} de {estado['total']}  ·  {estado['etapa']}"
            self._na_ui(self._mostrar_progresso, geral, texto)

        return ao_iniciar_item, ao_status, ao_progredir

    # ------------------------------------------------------- adicionar itens

    def _colar_e_adicionar(self, entry, ao_adicionar):
        try:
            conteudo = self.root.clipboard_get()
        except tk.TclError:
            messagebox.showinfo("Nada para colar", "A área de transferência está vazia.")
            return
        entry.delete(0, tk.END)
        entry.insert(0, conteudo)
        ao_adicionar()

    def _ler_links(self, entry):
        """Lê o campo, separa os links e devolve só os válidos (avisando sobre os inválidos)."""
        urls = extrair_urls(entry.get())
        if not urls:
            messagebox.showwarning("Nenhum link", "Cole pelo menos um link do YouTube no campo.")
            return []
        invalidas = [u for u in urls if not e_url_youtube_valida(u)]
        if invalidas:
            messagebox.showwarning("Links ignorados",
                                   "Estes textos não são links de vídeo do YouTube e foram ignorados:\n\n"
                                   + "\n".join(invalidas[:10]))
        entry.delete(0, tk.END)
        return [u for u in urls if e_url_youtube_valida(u)]

    def _adicionar_links_baixar(self):
        if self._tarefa_atual is not None:
            return
        for url in self._ler_links(self.entry_baixar):
            self.lista_baixar.adicionar(url, url)

    def _adicionar_links_transcrever(self):
        if self._tarefa_atual is not None:
            return
        for url in self._ler_links(self.entry_transcrever):
            item = ItemTranscricao(TIPO_LINK, url)
            self.lista_transcrever.adicionar(item, item.rotulo)

    def _escolher_arquivos(self):
        arquivos = filedialog.askopenfilenames(
            title="Escolha um ou mais arquivos de áudio",
            filetypes=[("Arquivos de áudio", " ".join(config.EXTENSOES_AUDIO)), ("Todos os arquivos", "*.*")],
        )
        for caminho in arquivos:
            item = ItemTranscricao(TIPO_ARQUIVO, caminho)
            self.lista_transcrever.adicionar(item, item.rotulo)

    # --------------------------------------------------------------- download

    def _baixar(self):
        urls = self.lista_baixar.valores
        if not urls:
            messagebox.showwarning("Lista vazia", "Adicione pelo menos um link à lista antes de baixar.")
            return

        tipo = self.formato.get()  # lido aqui: variáveis Tk só na thread principal
        pasta = config.PASTA_VIDEOS if tipo == TIPO_VIDEO else config.PASTA_AUDIOS
        downloader = Downloader()
        ao_iniciar_item, _, ao_progredir = self._progresso_em_lote("Baixando: ")

        def trabalho():
            try:
                baixados, falhas = downloader.baixar_varios(urls, tipo, pasta, ao_progredir, ao_iniciar_item)
                self._na_ui(self._concluir_download, baixados, falhas, pasta)
            except DownloadCancelado as cancelamento:
                # O que já tinha sido salvo antes do cancelamento sai da lista.
                self._na_ui(self.lista_baixar.remover_valores, [url for url, _ in cancelamento.baixados])
                salvos = len(cancelamento.baixados)
                extra = f"\n\n{salvos} arquivo(s) já tinham sido salvos em:\n{pasta}" if salvos else ""
                self._na_ui(messagebox.showinfo, "Cancelado", f"O download foi cancelado.{extra}")
            finally:
                self._na_ui(self._finalizar_tarefa)

        self._iniciar_tarefa(downloader, trabalho)

    def _concluir_download(self, baixados, falhas, pasta):
        # Tira da lista o que deu certo; o que falhou fica para tentar de novo.
        self.lista_baixar.remover_valores([url for url, _ in baixados])

        linhas = []
        if baixados:
            linhas.append(f"{len(baixados)} arquivo(s) salvo(s) em:\n{pasta}\n")
            linhas += [f"  • {os.path.basename(arquivo)}" for _, arquivo in baixados[:15]]
            if len(baixados) > 15:
                linhas.append(f"  ... e mais {len(baixados) - 15}")
        if falhas:
            linhas.append(f"\n{len(falhas)} falha(s) (continuam na lista para tentar de novo):")
            linhas += [f"  • {url}: {msg}" for url, msg in falhas[:10]]

        if falhas and not baixados:
            messagebox.showerror("Não foi possível baixar", "\n".join(linhas))
            return
        (messagebox.showwarning if falhas else messagebox.showinfo)("Download concluído", "\n".join(linhas))
        abrir_pasta(pasta)

    # ------------------------------------------------------------- transcrição

    def _transcrever(self):
        itens = self.lista_transcrever.valores
        if not itens:
            messagebox.showwarning("Lista vazia",
                                   "Adicione pelo menos um link ou arquivo de áudio à lista antes de transcrever.")
            return

        usar_legendas = self.usar_legendas.get()  # lido aqui: variáveis Tk só na thread principal
        motor = self._motor_escolhido()
        if motor != MOTOR_GOOGLE and not whisper_instalado():
            messagebox.showwarning(
                "Whisper não instalado",
                "A transcrição offline precisa do pacote faster-whisper, que é opcional.\n\n"
                "Instale com:\n    pip install faster-whisper\n\n"
                "(ou: pip install -r requirements-opcional.txt). Na primeira transcrição o modelo "
                "é baixado da internet; depois funciona offline.")
            return
        lote = TranscritorEmLote(config.PASTA_TRANSCRICOES, motor=motor)
        ao_iniciar_item, ao_status, ao_progredir = self._progresso_em_lote()

        def trabalho():
            try:
                sucessos, falhas = lote.transcrever(itens, usar_legendas, ao_progredir, ao_status, ao_iniciar_item)
                self._na_ui(self._concluir_transcricao, sucessos, falhas)
            except TranscricaoCancelada:
                self._na_ui(messagebox.showinfo, "Cancelado", "A transcrição foi cancelada.")
            finally:
                self._na_ui(self._finalizar_tarefa)

        self.text_resultado.delete("1.0", tk.END)
        self._iniciar_tarefa(lote, trabalho)

    def _motor_escolhido(self):
        """Chave do motor de transcrição a partir do texto mostrado no Combobox."""
        rotulo = self.motor_transcricao.get()
        return next((chave for chave, texto in MOTORES_TRANSCRICAO.items() if texto == rotulo), MOTOR_GOOGLE)

    # ------------------------------------------------------------------ resumo

    def _pedir_resumo(self):
        """Abre a janelinha de escolha do modo de resumo (local ou Claude)."""
        texto = self.text_resultado.get("1.0", tk.END).strip()
        if not texto:
            messagebox.showwarning("Nada para resumir", "Transcreva algo (ou cole um texto no Resultado) antes de resumir.")
            return
        if self._tarefa_atual is not None:
            messagebox.showwarning("Aguarde", "Já existe uma operação em andamento.")
            return
        c = PALETAS[self._tema]
        janela = tk.Toplevel(self.root)
        janela.title("Resumir texto")
        janela.configure(bg=c["painel"])
        janela.transient(self.root)
        janela.resizable(False, False)
        corpo = ttk.Frame(janela, style="Painel.TFrame", padding=18)
        corpo.pack(fill=tk.BOTH, expand=True)
        ttk.Label(corpo, text="Como resumir?", style="Secao.TLabel").pack(anchor="w")
        modo = tk.StringVar(value=MODO_CLAUDE if chave_do_ambiente() else MODO_LOCAL)
        for chave, rotulo in MODOS_RESUMO.items():
            ttk.Radiobutton(corpo, text=rotulo, value=chave, variable=modo,
                            style="Painel.TRadiobutton").pack(anchor="w", pady=(6, 0))
        ttk.Label(corpo, text="Chave de API da Anthropic (só no modo Claude; não é salva):",
                  style="Dica.TLabel").pack(anchor="w", pady=(12, 2))
        entry_chave = ttk.Entry(corpo, width=48, show="•")
        entry_chave.insert(0, chave_do_ambiente())
        entry_chave.pack(anchor="w")
        entry_chave.bind("<Key>", lambda _e: modo.set(MODO_CLAUDE))

        def confirmar():
            escolhido, chave = modo.get(), entry_chave.get().strip()
            if escolhido == MODO_CLAUDE and not chave:
                messagebox.showwarning("Chave de API", "Informe a sua chave de API da Anthropic.", parent=janela)
                return
            janela.destroy()
            self._resumir(texto, escolhido, chave)

        botoes = ttk.Frame(corpo, style="Painel.TFrame")
        botoes.pack(fill=tk.X, pady=(16, 0))
        ttk.Button(botoes, text="Resumir", style="Destaque.TButton", command=confirmar).pack(side=tk.RIGHT)
        ttk.Button(botoes, text="Cancelar", command=janela.destroy).pack(side=tk.RIGHT, padx=(0, 8))
        try:
            janela.grab_set()  # modal: impede clicar na janela principal enquanto escolhe
        except tk.TclError:
            pass  # alguns gerenciadores de janela recusam o grab antes de a janela aparecer

    def _resumir(self, texto, modo, chave):
        resumidor = Resumidor(modo, chave)
        self.label_status.configure(text="Resumindo o texto...")
        self.progresso.configure(mode="indeterminate")
        self.progresso.start(12)

        def trabalho():
            try:
                resumo = resumidor.resumir(texto)
                self._na_ui(self._concluir_resumo, resumo)
            except ResumoCancelado:
                self._na_ui(messagebox.showinfo, "Cancelado", "O resumo foi cancelado.")
            except ErroResumo as erro:
                self._na_ui(messagebox.showerror, "Não foi possível resumir", str(erro))
            except Exception as erro:  # noqa: BLE001 - nunca terminar em silêncio para o usuário
                traceback.print_exc()
                self._na_ui(messagebox.showerror, "Erro inesperado", mensagem_de_erro_amigavel(erro))
            finally:
                self._na_ui(self._parar_progresso_indeterminado)
                self._na_ui(self._finalizar_tarefa)

        self._iniciar_tarefa(resumidor, trabalho)

    def _parar_progresso_indeterminado(self):
        self.progresso.stop()
        self.progresso.configure(mode="determinate")

    def _concluir_resumo(self, resumo):
        self.text_resultado.insert(tk.END, f"===== Resumo =====\n{resumo}\n\n")
        self.text_resultado.see(tk.END)
        pasta = garantir_pasta(config.PASTA_TRANSCRICOES)
        destino = caminho_sem_conflito(pasta, f"Resumo_{datetime.now():%Y-%m-%d_%H-%M-%S}.txt")
        try:
            with open(destino, "w", encoding="utf-8") as arquivo:
                arquivo.write(resumo)
        except OSError as erro:
            messagebox.showwarning("Resumo pronto", "O resumo foi adicionado ao Resultado, mas não deu para "
                                   f"salvar o arquivo:\n\n{mensagem_de_erro_amigavel(erro)}")
            return
        messagebox.showinfo("Resumo pronto", f"O resumo foi adicionado ao Resultado e salvo em:\n{destino}")

    def _concluir_transcricao(self, sucessos, falhas):
        self.lista_transcrever.remover_valores([sucesso.item for sucesso in sucessos])

        for sucesso in sucessos:
            r = sucesso.resultado
            self.text_resultado.insert(tk.END, f"===== {r.titulo} =====\n{r.texto}\n\n")

        linhas = []
        if sucessos:
            linhas.append(f"{len(sucessos)} transcrição(ões) salva(s) em:\n{config.PASTA_TRANSCRICOES}\n")
            for sucesso in sucessos[:15]:
                r = sucesso.resultado
                extra = f"; {r.nao_entendidos} trecho(s) não entendido(s)" if r.nao_entendidos else ""
                linhas.append(f"  • {os.path.basename(sucesso.arquivo_txt)}  ({r.detalhe or r.origem}{extra})")
            if any(s.resultado.origem == ORIGEM_LEGENDA and "autom" in s.resultado.detalhe.lower()
                   for s in sucessos):
                linhas.append("\nLegendas automáticas do YouTube costumam vir sem pontuação.")
        if falhas:
            linhas.append(f"\n{len(falhas)} falha(s) (continuam na lista para tentar de novo):")
            linhas += [f"  • {item.rotulo}: {msg}" for item, msg in falhas[:10]]

        if falhas and not sucessos:
            messagebox.showerror("Não foi possível transcrever", "\n".join(linhas))
            return
        (messagebox.showwarning if falhas else messagebox.showinfo)("Transcrição concluída", "\n".join(linhas))
        abrir_pasta(config.PASTA_TRANSCRICOES)

    # --------------------------------------------------------------- conversão

    def _ao_trocar_ferramenta(self):
        nova, anterior = self.ferramenta.get(), self._ferramenta_anterior
        if nova == anterior:
            return
        if self._tarefa_atual is not None:  # a ferramenta em uso já foi lida; não muda no meio
            self.ferramenta.set(anterior)
            return
        incompativeis = [c for c in self.lista_converter.valores if not arquivo_compativel(nova, c)]
        if incompativeis:
            if not messagebox.askokcancel("Trocar de ferramenta", "Trocar de ferramenta vai limpar a lista. Continuar?"):
                self.ferramenta.set(anterior)
                return
            self.lista_converter.limpar()
        self._ferramenta_anterior = nova
        for frame in set(self._frames_pdf.values()):
            frame.grid_remove()
        if nova in self._frames_pdf:
            self._frames_pdf[nova].grid()
        self.label_senha_pdf.configure(text="Senha atual do PDF:" if nova == REMOVER_SENHA else "Nova senha:")

    def _escolher_arquivos_converter(self):
        ferramenta = self.ferramenta.get()
        tipo = "Imagens" if ferramenta == IMAGENS_PDF else "Arquivos PDF"
        arquivos = filedialog.askopenfilenames(
            title="Escolha um ou mais arquivos",
            filetypes=[(tipo, " ".join(extensoes_da_ferramenta(ferramenta))), ("Todos os arquivos", "*.*")],
        )
        ignorados = []
        for caminho in arquivos:
            if arquivo_compativel(ferramenta, caminho):
                self.lista_converter.adicionar(caminho, os.path.basename(caminho))
            else:
                ignorados.append(os.path.basename(caminho))
        if ignorados:
            messagebox.showwarning("Arquivos ignorados",
                                   "Estes arquivos não servem para esta ferramenta e foram ignorados:\n\n"
                                   + "\n".join(ignorados[:10]))

    def _converter(self):
        # Tudo que vem de variáveis Tk é lido aqui, na thread principal.
        ferramenta = self.ferramenta.get()
        arquivos = self.lista_converter.valores
        if not arquivos:
            messagebox.showwarning("Lista vazia", "Adicione pelo menos um arquivo à lista.")
            return
        if ferramenta == JUNTAR and len(arquivos) < 2:
            messagebox.showwarning("Poucos arquivos", "Escolha pelo menos 2 PDFs para juntar.")
            return
        intervalo = ""
        if ferramenta == DIVIDIR and self.modo_dividir.get() == "paginas":
            intervalo = self.entry_paginas.get()
        elif ferramenta == ROTACIONAR:
            intervalo = self.entry_paginas_girar.get()
        if intervalo.strip() or (ferramenta == DIVIDIR and self.modo_dividir.get() == "paginas"):
            try:
                interpretar_intervalo(intervalo)
            except IntervaloInvalido:
                messagebox.showwarning("Páginas inválidas", "Digite as páginas assim: 1-3, 5")
                return
        senha, angulo, texto_marca = self.entry_senha_pdf.get(), self.angulo_rotacao.get(), self.entry_marca.get()
        if ferramenta in (PROTEGER, REMOVER_SENHA) and not senha.strip():
            messagebox.showwarning("Senha", "Digite a senha.")
            return
        if ferramenta == MARCA_DAGUA and not texto_marca.strip():
            messagebox.showwarning("Marca d'água", "Digite o texto da marca d'água.")
            return

        conversor = ConversorEmLote(config.PASTA_CONVERTIDOS)
        ao_iniciar_item, _, ao_progredir = self._progresso_em_lote("Convertendo: ")

        def trabalho():
            try:
                sucessos, falhas = conversor.converter(ferramenta, arquivos, intervalo, ao_progredir, ao_iniciar_item,
                                                       senha=senha, angulo=angulo, texto_marca=texto_marca)
                self._na_ui(self._concluir_conversao, sucessos, falhas)
            except ConversaoCancelada as cancelamento:
                # O que já tinha sido salvo antes do cancelamento sai da lista (como na aba Baixar).
                origens = [origem for s in cancelamento.concluidos for origem in s.origens]
                self._na_ui(self.lista_converter.remover_valores, origens)
                salvos = len(cancelamento.concluidos)
                extra = f"\n\n{salvos} arquivo(s) já tinham sido convertidos e salvos em:\n{config.PASTA_CONVERTIDOS}" if salvos else ""
                self._na_ui(messagebox.showinfo, "Cancelado", f"A conversão foi cancelada.{extra}")
            except Exception as erro:  # noqa: BLE001 - nunca terminar em silêncio para o usuário
                traceback.print_exc()
                self._na_ui(messagebox.showerror, "Erro inesperado",
                            f"A conversão parou por um erro inesperado:\n\n{mensagem_de_erro_amigavel(erro)}")
            finally:
                self._na_ui(self._finalizar_tarefa)

        self._iniciar_tarefa(conversor, trabalho)

    def _concluir_conversao(self, sucessos, falhas):
        # Tira da lista o que deu certo; o que falhou fica para tentar de novo.
        self.lista_converter.remover_valores([origem for s in sucessos for origem in s.origens])

        linhas = []
        if sucessos:
            linhas.append(f"{len(sucessos)} conversão(ões) concluída(s). Arquivos em:\n{config.PASTA_CONVERTIDOS}\n")
            for sucesso in sucessos[:15]:
                nomes = [os.path.basename(s) for s in sucesso.saidas] or [os.path.basename(sucesso.origens[0])]
                nome = nomes[0] if len(nomes) == 1 else f"{nomes[0]} ... ({len(nomes)} arquivos)"
                extra = sucesso.detalhe or sucesso.aviso
                linhas.append(f"  • {nome}" + (f"  ({extra})" if extra else ""))
            if len(sucessos) > 15:
                linhas.append(f"  ... e mais {len(sucessos) - 15}")
        if falhas:
            linhas.append(f"\n{len(falhas)} falha(s) (continuam na lista para tentar de novo):")
            linhas += [f"  • {os.path.basename(arquivo) if arquivo else 'Operação'}: {msg}" for arquivo, msg in falhas[:10]]

        if falhas and not sucessos:
            messagebox.showerror("Não foi possível converter", "\n".join(linhas))
            return
        tem_aviso = falhas or any(s.aviso for s in sucessos)
        (messagebox.showwarning if tem_aviso else messagebox.showinfo)("Conversão concluída", "\n".join(linhas))
        if any(s.saidas for s in sucessos):
            abrir_pasta(config.PASTA_CONVERTIDOS)

    def _copiar_resultado(self):
        texto = self.text_resultado.get("1.0", tk.END).strip()
        if not texto:
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(texto)
        self.label_status.configure(text="Texto copiado para a área de transferência.")

    def _abrir_pasta_base(self):
        abrir_pasta(garantir_pasta(config.PASTA_BASE))


def main():
    """Ponto de entrada da aplicação gráfica."""
    config.migrar_pasta_antiga()
    config.configurar_ffmpeg_local()
    config.ocultar_janelas_de_console()
    config.definir_id_do_app_windows()
    limpar_sobras_temporarias()
    root = tk.Tk()
    Aplicacao(root)
    root.mainloop()
