"""Interface gráfica (Tkinter + ttk): menu lateral com uma tela por ferramenta.

Regra de ouro do Tkinter: widgets só podem ser alterados pela thread principal.
Por isso as threads de trabalho nunca tocam na interface: elas colocam funções
numa fila (``_fila_ui``) que a thread principal esvazia a cada 100 ms.

As telas ficam em ``gui_paginas_*.py`` (mixins); aqui ficam a janela, o menu, o molde comum
de cada tela (título, resumo, (i), "Salvo em" e botão principal), o rodapé e o tema.
"""

import os
import queue
import sys
import threading
import tkinter as tk
import traceback
from dataclasses import dataclass, field
from tkinter import filedialog, font as tkfont, messagebox, ttk

from . import arrastar, atualizador, avaliacao, config
from .downloader import limpar_sobras_temporarias
from .ferramentas_pdf import ConversaoCancelada
from .gui_componentes import PALETAS, Info, ListaDeItens
from .gui_paginas_documentos import PaginasDocumentosMixin
from .gui_paginas_midia import PaginasMidiaMixin
from .gui_paginas_texto import PaginasTextoMixin
from .utils import abrir_pasta, e_url_youtube_valida, extrair_urls, garantir_pasta, mensagem_de_erro_amigavel

INTERVALO_FILA_MS = 100
LARGURA_MENU = 250
_MARGEM = 28  # respiro lateral do conteúdo


@dataclass
class Pagina:
    """Uma tela do app (uma ferramenta).

    Attributes:
        chave (str): identificador (usado no menu).
        quadro (ttk.Frame): a tela inteira.
        corpo (ttk.Frame): área livre para os controles da ferramenta.
        barra (ttk.Frame): rodapé da tela, onde fica o botão principal (à direita).
        pasta (Callable[[], str] | None): pasta onde os resultados são salvos.
        label_pasta (ttk.Label | None): o "Salvo em: ..." clicável.
    """

    chave: str
    quadro: ttk.Frame
    corpo: ttk.Frame
    barra: ttk.Frame
    pasta: object = None
    label_pasta: object = field(default=None, repr=False)
    botoes: list = field(default_factory=list, repr=False)  # travados só enquanto ESTA tela trabalha
    listas: list = field(default_factory=list, repr=False)
    area_pasta: object = field(default=None, repr=False)
    area_trabalho: object = field(default=None, repr=False)
    progresso: object = field(default=None, repr=False)
    status: object = field(default=None, repr=False)
    titulo: str = ""
    resumo: str = ""
    ajuda: str = ""
    botao_principal: object = field(default=None, repr=False)


def caminho_amigavel(pasta):
    """Mostra a pasta a partir de Downloads, que é como o usuário a encontra (ex.: "Downloads › Canivete Digital › Videos").

    Args:
        pasta (str): caminho completo.

    Returns:
        str: caminho curto com "›" entre as pastas.
    """
    base = os.path.dirname(config.PASTA_BASE)
    if os.path.commonpath([os.path.abspath(pasta), os.path.abspath(base)]) == os.path.abspath(base):
        partes = [os.path.basename(base)] + os.path.relpath(pasta, base).split(os.sep)
        return " › ".join(p for p in partes if p and p != ".")
    return pasta


def encurtar(texto, maximo=60):
    """Corta o meio de textos longos ("início…fim"), para caber sem empurrar os botões.

    Args:
        texto (str): texto original.
        maximo (int): tamanho máximo.

    Returns:
        str: o texto, ou a versão encurtada com "…".
    """
    if len(texto) <= maximo:
        return texto
    metade = (maximo - 1) // 2
    return f"{texto[:metade]}…{texto[-(maximo - 1 - metade):]}"


@dataclass
class _GrupoMenu:
    """Um grupo recolhível do menu lateral (ex.: "PDF")."""

    texto: str
    aberto: bool = False
    chaves: list = field(default_factory=list)
    bloco: object = None
    cabecalho: object = None
    seta: object = None
    rotulo: object = None
    contador: object = None
    itens: object = None


class Aplicacao(PaginasMidiaMixin, PaginasTextoMixin, PaginasDocumentosMixin):
    """Janela principal: menu lateral à esquerda, a ferramenta escolhida à direita."""

    def __init__(self, root, avaliacao_atual=None):
        """
        Args:
            root (tk.Tk): janela raiz do Tkinter.
            avaliacao_atual (EstadoAvaliacao | None): versão de avaliação (None = versão completa).
        """
        self.root = root
        self.avaliacao = avaliacao_atual
        self._reiniciou = False  # fechou para reabrir atualizado (não é o fim do uso)
        self._fila_ui = queue.Queue()
        # Uma tarefa por tela (chave da tela -> (tarefa, thread)): as ferramentas trabalham ao mesmo
        # tempo, independentes; só a tela ocupada fica travada.
        self._tarefas = {}
        self._pagina_em_construcao = None
        self._tema = "escuro"
        self._atualizacao_em_andamento = False
        self._aguardando_reinicio = False  # atualizado, mas ainda rodando o código antigo
        self._commit_atualizacao = None
        self._botoes_acao = []
        self._listas = []
        self._textos = []
        self._com_tema_proprio = []
        self._paginas = {}
        self._itens_menu = {}
        self._pagina_atual = None

        root.title(config.NOME_APP)
        self._definir_icone(root)
        root.geometry("1080x760")
        root.minsize(920, 640)
        root.protocol("WM_DELETE_WINDOW", self._ao_fechar)

        self._configurar_fontes()
        self._arrastar = arrastar.ativar(root)  # False: segue sem arrastar-e-soltar (só os botões)
        self.estilo = ttk.Style(root)
        self.estilo.theme_use("clam")  # o tema "clam" aceita cores personalizadas em todos os sistemas

        self._montar_layout()
        self._aplicar_tema()
        self._mostrar_pagina("inicio")  # grupos começam fechados: abre na tela de boas-vindas
        if self.avaliacao is not None and self.avaliacao.ultimo_uso:
            self.root.after(600, self._avisar_ultimo_uso)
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
                self._icone_img = tk.PhotoImage(master=root, file=png)
                root.iconphoto(True, self._icone_img)
        except tk.TclError:
            pass

    # ------------------------------------------------------------------ layout


    # ------------------------------------------------------------------ layout

    def _configurar_fontes(self):
        familia = "Segoe UI" if sys.platform == "win32" else tkfont.nametofont("TkDefaultFont").actual("family")
        for nome in ("TkDefaultFont", "TkTextFont", "TkMenuFont"):
            tkfont.nametofont(nome).configure(family=familia, size=10)
        self.fonte_marca = tkfont.Font(family=familia, size=12, weight="bold")
        self.fonte_titulo = tkfont.Font(family=familia, size=16, weight="bold")
        self.fonte_secao = tkfont.Font(family=familia, size=10, weight="bold")
        self.fonte_grupo = tkfont.Font(family=familia, size=8, weight="bold")
        self.fonte_menu = tkfont.Font(family=familia, size=10)
        self.fonte_menu_ativo = tkfont.Font(family=familia, size=10, weight="bold")
        self.fonte_botao_destaque = tkfont.Font(family=familia, size=10, weight="bold")
        self.fonte_link = tkfont.Font(family=familia, size=9, underline=True)
        self.fonte_pequena = tkfont.Font(family=familia, size=9)

    def _montar_layout(self):
        self.root.columnconfigure(2, weight=1)
        self.root.rowconfigure(0, weight=1)
        self._montar_menu()
        self.divisoria = tk.Frame(self.root, width=1)
        self.divisoria.grid(row=0, column=1, sticky="ns")

        conteudo = ttk.Frame(self.root, style="Painel.TFrame")
        conteudo.grid(row=0, column=2, sticky="nsew")
        conteudo.columnconfigure(0, weight=1)
        conteudo.rowconfigure(0, weight=1)
        self.area = ttk.Frame(conteudo, style="Painel.TFrame")
        self.area.grid(row=0, column=0, sticky="nsew")
        self.area.columnconfigure(0, weight=1)
        self.area.rowconfigure(0, weight=1)
        self._montar_rodape(conteudo)

        self._rotulos_menu = {}
        self._grupos = []
        self._grupo_da_pagina = {}
        for grupo, paginas in self._grupos_do_menu():
            self._grupo_menu(grupo)
            for chave, rotulo, montar in paginas:
                montar()
                self._pagina_em_construcao = None
                self._rotulos_menu[chave] = rotulo
                self._item_menu(chave, rotulo)
        self._montar_inicio()

    def _grupos_do_menu(self):
        """Ordem do menu: (grupo, [(chave, rótulo, função que monta a tela)])."""
        return [
            ("Vídeo e áudio", self._paginas_video_audio()),
            ("Transcrição", self._paginas_transcricao()),
            ("PDF", self._paginas_pdf()),
            ("Imagens", self._paginas_imagens()),
            ("Utilitários", self._paginas_utilitarios()),
        ]

    # ------------------------------------------------------------------- menu

    def _montar_menu(self):
        self.menu = tk.Frame(self.root, width=LARGURA_MENU)
        self.menu.grid(row=0, column=0, sticky="ns")
        self.menu.grid_propagate(False)
        self.menu.columnconfigure(0, weight=1)
        self.menu.rowconfigure(1, weight=1)

        self.marca = tk.Frame(self.menu)
        self.marca.grid(row=0, column=0, sticky="ew", padx=18, pady=(18, 8))
        if getattr(self, "_icone_img", None) is not None:
            self._icone_marca = self._icone_img.subsample(max(1, self._icone_img.width() // 28))
            self.label_icone_marca = tk.Label(self.marca, image=self._icone_marca)
            self.label_icone_marca.pack(side=tk.LEFT, padx=(0, 10))
        self.label_marca = tk.Label(self.marca, text=config.NOME_APP, font=self.fonte_marca)
        self.label_marca.pack(side=tk.LEFT)

        # Menu com rolagem: em telas baixas as 19 ferramentas não cabem de uma vez.
        # width=1: o Canvas ocupa o que sobrar ao lado da barra de rolagem (o menu tem largura fixa).
        self.menu_canvas = tk.Canvas(self.menu, highlightthickness=0, borderwidth=0, width=1)
        self.menu_canvas.grid(row=1, column=0, sticky="nsew")
        # Barra de rolagem que só aparece quando os grupos abertos não cabem na altura da janela.
        self.menu_rolagem = ttk.Scrollbar(self.menu, orient=tk.VERTICAL, command=self.menu_canvas.yview,
                                          style="Menu.Vertical.TScrollbar")
        self.menu_canvas.configure(yscrollcommand=self._ao_rolar_menu)
        self.menu_itens = tk.Frame(self.menu_canvas, pady=8)  # respiro para o último item não colar na borda
        janela = self.menu_canvas.create_window(0, 0, window=self.menu_itens, anchor="nw")
        self.menu_itens.bind("<Configure>", lambda _e: self._ajustar_rolagem_menu())
        self.menu_canvas.bind("<Configure>", lambda e: (self.menu_canvas.itemconfigure(janela, width=e.width),
                                                         self._ajustar_rolagem_menu()))
        for evento in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            self.menu_canvas.bind_all(evento, self._rolar_menu, add="+")

        self._widgets_menu = [self.menu, self.marca, self.label_marca, self.menu_itens]
        if hasattr(self, "label_icone_marca"):
            self._widgets_menu.append(self.label_icone_marca)

    def _ajustar_rolagem_menu(self):
        """Recalcula a área rolável (abrir/fechar grupos muda a altura do menu)."""
        caixa = self.menu_canvas.bbox("all")
        self.menu_canvas.configure(scrollregion=caixa)
        if caixa and caixa[3] <= self.menu_canvas.winfo_height():
            self.menu_canvas.yview_moveto(0)  # voltou a caber: nada pode ficar rolado para fora

    def _ao_rolar_menu(self, primeiro, ultimo):
        """Atualiza a barra e só a mostra quando há conteúdo escondido."""
        self.menu_rolagem.set(primeiro, ultimo)
        if float(primeiro) <= 0.0 and float(ultimo) >= 1.0:
            self.menu_rolagem.grid_remove()
        else:
            self.menu_rolagem.grid(row=1, column=1, sticky="ns", padx=(0, 2))

    def _rolar_menu(self, evento):
        # Só rola o menu quando o mouse está sobre ele (bind_all pega a roda em qualquer lugar).
        x, y = self.root.winfo_pointerxy()
        alvo = self.root.winfo_containing(x, y)
        if alvo is None or not str(alvo).startswith(str(self.menu)):
            return
        if self.menu_canvas.bbox("all") and self.menu_canvas.bbox("all")[3] <= self.menu_canvas.winfo_height():
            return  # tudo cabe: nada para rolar
        passo = -1 if getattr(evento, "num", 0) == 4 or getattr(evento, "delta", 0) > 0 else 1
        self.menu_canvas.yview_scroll(passo, "units")

    def _grupo_menu(self, texto):
        """Cabeçalho de grupo recolhível (clique abre/fecha). Os grupos começam fechados."""
        grupo = _GrupoMenu(texto)
        grupo.bloco = tk.Frame(self.menu_itens)
        grupo.bloco.pack(fill=tk.X, pady=(2, 0))
        grupo.cabecalho = tk.Frame(grupo.bloco, cursor="hand2", takefocus=1, highlightthickness=1)
        grupo.cabecalho.pack(fill=tk.X, padx=8)
        grupo.seta = tk.Canvas(grupo.cabecalho, width=10, height=10, highlightthickness=0, borderwidth=0)
        grupo.seta.pack(side=tk.LEFT, padx=(10, 8))
        grupo.rotulo = tk.Label(grupo.cabecalho, text=texto.upper(), font=self.fonte_grupo, anchor="w")
        grupo.rotulo.pack(side=tk.LEFT, pady=7)
        grupo.contador = tk.Label(grupo.cabecalho, font=self.fonte_grupo)
        grupo.contador.pack(side=tk.RIGHT, padx=(0, 10))
        grupo.itens = tk.Frame(grupo.bloco)  # só é exibido quando o grupo está aberto
        for widget in (grupo.cabecalho, grupo.seta, grupo.rotulo, grupo.contador):
            widget.bind("<Button-1>", lambda _e, g=grupo: self._alternar_grupo(g))
            widget.bind("<Enter>", lambda _e, g=grupo: self._pintar_grupo(g, hover=True))
            widget.bind("<Leave>", lambda _e, g=grupo: self._pintar_grupo(g))
        for tecla in ("<Return>", "<space>"):
            grupo.cabecalho.bind(tecla, lambda _e, g=grupo: self._alternar_grupo(g))
        self._grupos.append(grupo)

    def _alternar_grupo(self, grupo, aberto=None):
        """Abre/fecha o grupo (``aberto`` força um estado)."""
        grupo.aberto = (not grupo.aberto) if aberto is None else aberto
        if grupo.aberto:
            grupo.itens.pack(fill=tk.X, pady=(0, 6))
        else:
            grupo.itens.pack_forget()
        self._pintar_grupo(grupo)
        self._atualizar_contadores_grupos()

    def _pintar_grupo(self, grupo, hover=False):
        c = PALETAS[self._tema]
        fundo = c["lateral_hover"] if hover else c["lateral"]
        # O grupo da ferramenta aberta fica com o nome mais forte: dá para se achar com tudo fechado.
        tem_ativa = self._grupo_da_pagina.get(self._pagina_atual) is grupo
        for widget in (grupo.cabecalho, grupo.seta, grupo.rotulo, grupo.contador):
            widget.configure(bg=fundo)
        grupo.cabecalho.configure(highlightbackground=fundo, highlightcolor=c["destaque"])
        grupo.rotulo.configure(fg=c["texto"] if tem_ativa else c["suave"])
        grupo.contador.configure(fg=c["menu_ativo"])
        for widget in (grupo.bloco, grupo.itens):
            widget.configure(bg=c["lateral"])
        cor = c["texto"] if tem_ativa else c["suave"]
        grupo.seta.delete("all")
        pontos = (1, 2, 9, 2, 5, 8) if grupo.aberto else (2, 1, 8, 5, 2, 9)  # ▼ aberto, ▶ fechado (desenhados)
        grupo.seta.create_polygon(*pontos, fill=cor, outline=cor)

    def _atualizar_contadores_grupos(self):
        """Com o grupo fechado, o cabeçalho avisa quantas ferramentas dele estão trabalhando."""
        for grupo in self._grupos:
            rodando = sum(1 for chave in self._tarefas if chave in grupo.chaves)
            texto = f"{rodando} ativa" if rodando == 1 else f"{rodando} ativas"
            grupo.contador.configure(text=texto if rodando and not grupo.aberto else "")

    def _montar_inicio(self):
        """Tela de boas-vindas: explica onde está cada ferramenta (o menu começa todo fechado)."""
        quadro = ttk.Frame(self.area, style="Painel.TFrame", padding=(_MARGEM, 24, _MARGEM, 18))
        quadro.grid(row=0, column=0, sticky="nsew")
        quadro.columnconfigure(0, weight=1)
        ttk.Label(quadro, text="Boas-vindas", style="Titulo.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(quadro, text="Clique no nome de um grupo, no menu ao lado, para ver as ferramentas dele.",
                  style="Suave.TLabel").grid(row=1, column=0, sticky="w", pady=(2, 22))
        for linha, grupo in enumerate(self._grupos, start=2):
            bloco = ttk.Frame(quadro, style="Painel.TFrame")
            bloco.grid(row=linha, column=0, sticky="w", pady=(0, 14))
            titulo = ttk.Label(bloco, text=grupo.texto, style="Link.TLabel", cursor="hand2")
            titulo.configure(font=self.fonte_secao)
            titulo.pack(anchor="w")
            titulo.bind("<Button-1>", lambda _e, g=grupo: self._abrir_grupo_e_primeira(g))
            descricao = ttk.Label(bloco, text=", ".join(self._rotulos_menu[c] for c in grupo.chaves) + ".",
                                  style="Suave.TLabel", wraplength=700, justify=tk.LEFT)
            descricao.pack(anchor="w", pady=(2, 0))
        quadro.grid_remove()
        self._paginas["inicio"] = Pagina("inicio", quadro, quadro, quadro)

    def _abrir_grupo_e_primeira(self, grupo):
        self._alternar_grupo(grupo, aberto=True)
        self._mostrar_pagina(grupo.chaves[0])

    def _item_menu(self, chave, rotulo):
        grupo = self._grupos[-1]
        grupo.chaves.append(chave)
        self._grupo_da_pagina[chave] = grupo
        item = tk.Label(grupo.itens, text=rotulo, anchor="w", padx=18, pady=3, cursor="hand2",
                        font=self.fonte_menu, takefocus=1, highlightthickness=1)
        item.pack(fill=tk.X, padx=(16, 8))
        item.bind("<Button-1>", lambda _e: self._mostrar_pagina(chave))
        item.bind("<Return>", lambda _e: self._mostrar_pagina(chave))
        item.bind("<space>", lambda _e: self._mostrar_pagina(chave))
        item.bind("<Up>", lambda _e: self._mover_foco_menu(chave, -1))
        item.bind("<Down>", lambda _e: self._mover_foco_menu(chave, 1))
        item.bind("<Enter>", lambda _e: self._pintar_item(chave, hover=True))
        item.bind("<Leave>", lambda _e: self._pintar_item(chave))
        self._itens_menu[chave] = item

    def _mover_foco_menu(self, chave, delta):
        chaves = [c for c, item in self._itens_menu.items() if item.winfo_ismapped()]  # só de grupos abertos
        destino = chaves[(chaves.index(chave) + delta) % len(chaves)]
        self._itens_menu[destino].focus_set()
        self._mostrar_pagina(destino)

    def _pintar_item(self, chave, hover=False):
        c = PALETAS[self._tema]
        item = self._itens_menu[chave]
        ativo = chave == self._pagina_atual
        fundo = c["lateral_selecao"] if ativo else (c["lateral_hover"] if hover else c["lateral"])
        item.configure(bg=fundo, fg=c["menu_ativo"] if ativo else c["texto"],
                       font=self.fonte_menu_ativo if ativo else self.fonte_menu,
                       highlightbackground=fundo, highlightcolor=c["destaque"])

    def _mostrar_pagina(self, chave):
        """Troca a ferramenta visível (as listas e campos de cada tela são preservados)."""
        for nome, pagina in self._paginas.items():
            if nome == chave:
                pagina.quadro.grid()
            else:
                pagina.quadro.grid_remove()
        self._pagina_atual = chave
        for nome in self._itens_menu:
            self._pintar_item(nome)
        for grupo in self._grupos:
            self._pintar_grupo(grupo)
        pagina = self._paginas[chave]
        if pagina.label_pasta is not None:
            self._atualizar_pasta(pagina)

    # ------------------------------------------------------- molde das telas

    def _nova_pagina(self, chave, titulo, resumo, ajuda, pasta=None):
        """Cria a tela de uma ferramenta já com o molde comum.

        Args:
            chave (str): identificador da tela.
            titulo (str): nome da ferramenta.
            resumo (str): uma frase dizendo o que ela faz (linguagem do dia a dia).
            ajuda (str): explicação completa/técnica, mostrada no (i) ao lado do título.
            pasta (str | Callable[[], str] | None): onde os resultados são salvos.

        Returns:
            Pagina: a tela (use ``corpo`` para os controles e ``_acao`` para o botão principal).
        """
        quadro = ttk.Frame(self.area, style="Painel.TFrame", padding=(_MARGEM, 24, _MARGEM, 18))
        quadro.grid(row=0, column=0, sticky="nsew")
        quadro.columnconfigure(0, weight=1)
        quadro.rowconfigure(2, weight=1)

        cabecalho = ttk.Frame(quadro, style="Painel.TFrame")
        cabecalho.grid(row=0, column=0, sticky="w")
        ttk.Label(cabecalho, text=titulo, style="Titulo.TLabel").pack(side=tk.LEFT)
        Info(cabecalho, ajuda).pack(side=tk.LEFT, padx=(10, 0), pady=(4, 0))
        ttk.Label(quadro, text=resumo, style="Suave.TLabel").grid(row=1, column=0, sticky="w", pady=(2, 18))

        corpo = ttk.Frame(quadro, style="Painel.TFrame")
        corpo.grid(row=2, column=0, sticky="nsew")
        corpo.columnconfigure(0, weight=1)

        barra = ttk.Frame(quadro, style="Painel.TFrame")
        barra.grid(row=3, column=0, sticky="ew", pady=(16, 0))
        pagina = Pagina(chave, quadro, corpo, barra, pasta=pasta if callable(pasta) or pasta is None else (lambda: pasta))
        pagina.titulo, pagina.resumo, pagina.ajuda = titulo, resumo, ajuda
        self._pagina_em_construcao = pagina
        pagina.area_pasta = ttk.Frame(barra, style="Painel.TFrame")
        pagina.area_pasta.pack(side=tk.LEFT, fill=tk.X, expand=True)
        if pasta is not None:
            ttk.Label(pagina.area_pasta, text="Salvo em:", style="Suave.TLabel").pack(side=tk.LEFT)
            pagina.label_pasta = ttk.Label(pagina.area_pasta, style="Link.TLabel", cursor="hand2")
            pagina.label_pasta.pack(side=tk.LEFT, padx=(4, 0))
            pagina.label_pasta.bind("<Button-1>", lambda _e: abrir_pasta(garantir_pasta(pagina.pasta())))
            self._atualizar_pasta(pagina)
        # Aparece no lugar do "Salvo em" enquanto esta ferramenta trabalha.
        pagina.area_trabalho = ttk.Frame(barra, style="Painel.TFrame")
        pagina.progresso = ttk.Progressbar(pagina.area_trabalho, orient=tk.HORIZONTAL, mode="determinate",
                                           maximum=100, length=200)
        pagina.progresso.pack(side=tk.LEFT)
        ttk.Button(pagina.area_trabalho, text="Cancelar", style="Perigo.TButton",
                   command=lambda: self._cancelar(chave)).pack(side=tk.RIGHT, padx=(12, 12))
        pagina.status = ttk.Label(pagina.area_trabalho, style="Suave.TLabel")
        pagina.status.pack(side=tk.LEFT, padx=(12, 0), fill=tk.X, expand=True)
        quadro.grid_remove()
        self._paginas[chave] = pagina
        return pagina

    def _atualizar_pasta(self, pagina):
        if pagina.label_pasta is not None:
            pagina.label_pasta.configure(text=encurtar(caminho_amigavel(pagina.pasta())))

    def _acao(self, pagina, texto, comando):
        """Botão principal da tela (canto inferior direito, travado durante operações)."""
        botao = self._botao(pagina.barra, texto, comando, destaque=True)
        # Empacotado antes dos outros: se faltar espaço, quem encolhe é o texto, nunca o botão.
        antes = pagina.barra.pack_slaves()
        botao.pack(side=tk.RIGHT, **({"before": antes[0]} if antes else {}))
        pagina.botao_principal = botao
        return botao

    def _rotulo(self, pai, texto, ajuda=None, estilo="Secao.TLabel"):
        """Rótulo de campo/seção com (i) opcional ao lado. Retorna o frame (posicione com grid/pack)."""
        frame = ttk.Frame(pai, style="Painel.TFrame")
        ttk.Label(frame, text=texto, style=estilo).pack(side=tk.LEFT)
        if ajuda:
            Info(frame, ajuda).pack(side=tk.LEFT, padx=(6, 0))
        return frame

    def _botao(self, pai, texto, comando, destaque=False):
        botao = ttk.Button(pai, text=texto, command=comando, style="Destaque.TButton" if destaque else "TButton")
        self._botoes_acao.append(botao)
        if self._pagina_em_construcao is not None:
            self._pagina_em_construcao.botoes.append(botao)
        return botao

    def _nova_lista(self, pai, nome_item, altura, com_ordenacao=False, ao_mudar=None, vazio=""):
        """Cria uma ``ListaDeItens`` já registrada para tema e travamento durante operações."""
        lista = ListaDeItens(pai, nome_item=nome_item, altura=altura, com_ordenacao=com_ordenacao,
                             ao_mudar=ao_mudar, vazio=vazio)
        self._listas.append(lista)
        if self._pagina_em_construcao is not None:
            self._pagina_em_construcao.listas.append(lista)
        return lista

    def _caixa_de_texto(self, pai, altura=8, **opcoes):
        """Área de texto com rolagem, registrada no tema. Retorna (frame, text)."""
        frame = ttk.Frame(pai, style="Painel.TFrame")
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(0, weight=1)
        texto = tk.Text(frame, height=altura, wrap=tk.WORD, relief=tk.FLAT, font="TkTextFont", borderwidth=0,
                        highlightthickness=1, padx=10, pady=8, **opcoes)
        rolagem = ttk.Scrollbar(frame, orient=tk.VERTICAL, command=texto.yview)
        texto.configure(yscrollcommand=rolagem.set)
        texto.grid(row=0, column=0, sticky="nsew")
        rolagem.grid(row=0, column=1, sticky="ns")
        self._textos.append(texto)
        return frame, texto

    # ----------------------------------------------------------------- rodapé

    def _montar_rodape(self, pai):
        self.linha_rodape = tk.Frame(pai, height=1)
        self.linha_rodape.grid(row=1, column=0, sticky="ew")
        rodape = ttk.Frame(pai, style="Painel.TFrame", padding=(_MARGEM, 10, _MARGEM, 12))
        rodape.grid(row=2, column=0, sticky="ew")
        rodape.columnconfigure(0, weight=1)
        self.label_status = ttk.Label(rodape, text="Pronto.", style="Suave.TLabel")
        self.label_status.grid(row=0, column=0, sticky="w")
        if self.avaliacao is not None:
            # Sempre à vista: quem recebeu a versão de avaliação sabe quantos usos tem.
            texto = self.avaliacao.texto + ("  ·  último uso" if self.avaliacao.ultimo_uso else "")
            self.label_avaliacao = ttk.Label(rodape, text=texto, style="Avaliacao.TLabel")
            self.label_avaliacao.grid(row=0, column=1, sticky="e", padx=(12, 0))
        geral = ttk.Frame(rodape, style="Painel.TFrame")
        geral.grid(row=0, column=3, sticky="e", padx=(20, 0))
        self.botao_tema = ttk.Button(geral, text="Modo escuro", style="Pequeno.TButton", command=self._alternar_tema)
        self.botao_tema.pack(side=tk.LEFT)
        self.botao_atualizar = ttk.Button(geral, text="Atualizar", style="Pequeno.TButton",
                                          command=self._verificar_atualizacao)
        self.botao_atualizar.pack(side=tk.LEFT, padx=(6, 0))
        Info(geral, "Atualizar: confere se existe uma versão mais nova do programa no GitHub e, "
                    "se houver, atualiza.").pack(side=tk.LEFT, padx=(6, 0))

    def _resumir_andamento(self):
        """Rodapé geral: diz quais ferramentas estão trabalhando (cada uma mostra o detalhe na sua tela)."""
        if not self._tarefas:
            self._atualizar_contadores_grupos()
            self.label_status.configure(text="Pronto.")
            return
        self._atualizar_contadores_grupos()
        nomes = ", ".join(self._rotulos_menu.get(chave, chave) for chave in self._tarefas)
        self.label_status.configure(text=f"Em andamento: {nomes}")

    def _marcar_menu(self, chave, sufixo=""):
        """Mostra o andamento ao lado do nome no menu (ex.: "Baixar do YouTube · 45%")."""
        item = self._itens_menu.get(chave)
        if item is not None:
            rotulo = self._rotulos_menu.get(chave, "")
            item.configure(text=f"{rotulo} · {sufixo}" if sufixo else rotulo)

    # -------------------------------------------------------------------- tema

    def _alternar_tema(self):
        self._tema = "escuro" if self._tema == "claro" else "claro"
        self._aplicar_tema()

    def _aplicar_tema(self):
        c = PALETAS[self._tema]
        e = self.estilo
        self.root.configure(bg=c["painel"])

        e.configure(".", background=c["painel"], foreground=c["texto"], bordercolor=c["borda"],
                    lightcolor=c["borda"], darkcolor=c["borda"], troughcolor=c["lateral"],
                    fieldbackground=c["campo"], selectbackground=c["selecao"], selectforeground=c["texto"],
                    focuscolor=c["destaque"])
        for estilo in ("TFrame", "Painel.TFrame"):
            e.configure(estilo, background=c["painel"])
        e.configure("TLabel", background=c["painel"], foreground=c["texto"])
        e.configure("Titulo.TLabel", font=self.fonte_titulo)
        e.configure("Secao.TLabel", font=self.fonte_secao)
        e.configure("Suave.TLabel", foreground=c["suave"])
        e.configure("Dica.TLabel", foreground=c["suave"])  # usado pela prévia do corte
        e.configure("Pequeno.TLabel", foreground=c["suave"], font=self.fonte_pequena)
        e.configure("Link.TLabel", foreground=c["destaque"], font=self.fonte_link)
        e.configure("Vazio.TLabel", background=c["campo"], foreground=c["suave"])
        e.configure("Avaliacao.TLabel", foreground=c["menu_ativo"], font=self.fonte_grupo)

        e.configure("TButton", padding=(14, 6), background=c["painel"], foreground=c["texto"], relief="solid")
        e.map("TButton", background=[("disabled", c["painel"]), ("pressed", c["lateral_selecao"]),
                                     ("active", c["lateral_hover"])],
              foreground=[("disabled", c["suave"])], bordercolor=[("focus", c["destaque"])])
        e.configure("Pequeno.TButton", padding=(10, 3), font=self.fonte_pequena)
        e.configure("Menu.TButton", padding=(10, 4), background=c["lateral"], font=self.fonte_pequena)
        e.map("Menu.TButton", background=[("disabled", c["lateral"]), ("active", c["lateral_hover"])])
        e.configure("Destaque.TButton", padding=(24, 8), background=c["botao"], foreground="white",
                    bordercolor=c["botao"], font=self.fonte_botao_destaque)
        e.map("Destaque.TButton", background=[("disabled", c["borda"]), ("pressed", c["botao_ativo"]),
                                              ("active", c["botao_ativo"])],
              foreground=[("disabled", c["suave"])], bordercolor=[("disabled", c["borda"])])
        e.configure("Perigo.TButton", background=c["perigo"], foreground="white", bordercolor=c["perigo"])
        e.map("Perigo.TButton", background=[("active", c["perigo_ativo"])])

        e.configure("TEntry", fieldbackground=c["campo"], foreground=c["texto"], insertcolor=c["texto"], padding=6)
        e.map("TEntry", bordercolor=[("focus", c["destaque"])],
              fieldbackground=[("readonly", c["lateral"])], foreground=[("readonly", c["texto"])])
        for estilo in ("TCombobox", "TSpinbox"):
            e.configure(estilo, fieldbackground=c["campo"], foreground=c["texto"], background=c["painel"],
                        arrowcolor=c["texto"], insertcolor=c["texto"], padding=5)
            e.map(estilo, fieldbackground=[("readonly", c["campo"])], foreground=[("readonly", c["texto"])],
                  selectbackground=[("readonly", c["campo"])], selectforeground=[("readonly", c["texto"])],
                  bordercolor=[("focus", c["destaque"])])
        # A lista que abre no Combobox é um Listbox "clássico": só aceita cor via option database.
        for opcao, cor in (("background", c["campo"]), ("foreground", c["texto"]),
                           ("selectBackground", c["selecao"]), ("selectForeground", c["texto"])):
            self.root.option_add(f"*TCombobox*Listbox.{opcao}", cor)
        for estilo in ("Painel.TRadiobutton", "Painel.TCheckbutton"):
            e.configure(estilo, background=c["painel"], foreground=c["texto"], indicatorbackground=c["campo"],
                        indicatorforeground=c["destaque"], focuscolor=c["painel"])
            e.map(estilo, background=[("active", c["painel"])], indicatorbackground=[("selected", c["campo"])],
                  foreground=[("focus", c["destaque"])])
        e.configure("Horizontal.TProgressbar", background=c["destaque"], troughcolor=c["lateral"],
                    bordercolor=c["lateral"], lightcolor=c["destaque"], darkcolor=c["destaque"], thickness=6)
        e.configure("Vertical.TScrollbar", background=c["lateral"], troughcolor=c["painel"], arrowcolor=c["suave"],
                    bordercolor=c["painel"])
        e.configure("Menu.Vertical.TScrollbar", background=c["lateral_hover"], troughcolor=c["lateral"],
                    arrowcolor=c["suave"], bordercolor=c["lateral"], lightcolor=c["lateral_hover"],
                    darkcolor=c["lateral_hover"])
        e.map("Menu.Vertical.TScrollbar", background=[("active", c["borda"])])

        # Widgets tk "clássicos" não seguem o ttk.Style: cores aplicadas direto.
        for widget in self._widgets_menu + [self.menu_canvas]:
            widget.configure(bg=c["lateral"])
        self.label_marca.configure(fg=c["texto"])
        for grupo in self._grupos:
            self._pintar_grupo(grupo)
        for chave in self._itens_menu:
            self._pintar_item(chave)
        self.divisoria.configure(bg=c["borda"])
        self.linha_rodape.configure(bg=c["borda"])
        for lista in self._listas:
            lista.listbox.configure(bg=c["campo"], fg=c["texto"], selectbackground=c["selecao"],
                                    selectforeground=c["texto"], highlightbackground=c["borda"],
                                    highlightcolor=c["destaque"])
        for texto in self._textos:
            texto.configure(bg=c["campo"], fg=c["texto"], insertbackground=c["texto"],
                            highlightbackground=c["borda"], highlightcolor=c["destaque"],
                            selectbackground=c["selecao"], selectforeground=c["texto"])
        for widget in self._com_tema_proprio:  # widgets com desenho próprio (Canvas)
            widget.aplicar_tema(c)
        Info.recolorir_todos(c)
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

    def _mostrar_progresso(self, percentual, texto, chave):
        """Atualiza a barra e o texto de andamento da tela ``chave`` (e o percentual no menu)."""
        if chave not in self._tarefas:
            return  # chegou depois de a tarefa terminar
        pagina = self._paginas[chave]
        pagina.progresso["value"] = percentual
        pagina.status.configure(text=f"{texto}{percentual:.0f}%")
        self._marcar_menu(chave, f"{percentual:.0f}%")

    @staticmethod
    def _travar(pagina, travar):
        for botao in pagina.botoes + [b for lista in pagina.listas for b in lista.botoes]:
            botao.state(["disabled" if travar else "!disabled"])
        for lista in pagina.listas:
            lista.bloqueada = travar  # também vale para Enter no campo, Delete e arrastar

    def _iniciar_tarefa(self, tarefa, alvo, chave=None, indeterminado=False):
        """Roda ``alvo`` numa thread, travando só a tela da ferramenta (as outras seguem livres).

        Args:
            tarefa: objeto com ``cancelar()``.
            alvo (Callable[[], None]): o trabalho (roda fora da thread principal).
            chave (str | None): tela dona da tarefa; padrão = a tela visível (de onde veio o clique).
            indeterminado (bool): barra "vai e vem" (quando não há como medir o progresso).
        """
        chave = chave or self._pagina_atual
        if chave in self._tarefas:
            messagebox.showwarning("Aguarde", "Esta ferramenta ainda está trabalhando. "
                                              "Espere terminar ou clique em Cancelar.")
            return
        pagina = self._paginas[chave]
        self._travar(pagina, True)
        pagina.area_pasta.pack_forget()
        pagina.area_trabalho.pack(side=tk.LEFT, fill=tk.X, expand=True, before=pagina.barra.pack_slaves()[0])
        pagina.progresso.configure(mode="indeterminate" if indeterminado else "determinate", value=0)
        pagina.status.configure(text="Começando...")
        if indeterminado:
            pagina.progresso.start(12)
        self._marcar_menu(chave, "…")

        def rodar():
            try:
                alvo()
            except Exception as erro:  # noqa: BLE001 - erro que a ferramenta não tratou: avisa, não some
                traceback.print_exc()
                self._na_ui(messagebox.showerror, "Erro inesperado",
                            f"A operação parou por um erro inesperado:\n\n{mensagem_de_erro_amigavel(erro)}")
            finally:  # aconteça o que acontecer, a tela é destravada
                self._na_ui(self._finalizar_tarefa, chave)

        thread = threading.Thread(target=rodar, daemon=True)
        self._tarefas[chave] = (tarefa, thread)
        self._resumir_andamento()
        thread.start()

    def _finalizar_tarefa(self, chave=None):
        """Destrava a tela ``chave`` (ou todas, com None) e volta o rodapé dela ao normal."""
        for nome in ([chave] if chave else list(self._tarefas)):
            self._tarefas.pop(nome, None)
            pagina = self._paginas[nome]
            pagina.progresso.stop()
            pagina.area_trabalho.pack_forget()
            pagina.area_pasta.pack(side=tk.LEFT, fill=tk.X, expand=True, before=pagina.barra.pack_slaves()[0])
            self._travar(pagina, False)
            self._marcar_menu(nome)
        self._resumir_andamento()

    def _cancelar(self, chave):
        if chave in self._tarefas:
            self._tarefas[chave][0].cancelar()
            self._paginas[chave].status.configure(text="Cancelando...")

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
        if self._tarefas:
            messagebox.showwarning("Aguarde", "Espere as operações em andamento terminarem para atualizar.")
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
        self._reiniciou = True
        self.root.destroy()

    def _avisar_ultimo_uso(self):
        messagebox.showinfo(
            "Último uso da versão de avaliação",
            f"Este é o último dos {self.avaliacao.total} usos desta versão de avaliação.\n\n"
            "Quando você fechar o programa, ele será removido deste computador.\n"
            "Os arquivos que você gerou (pasta Downloads/Canivete Digital) continuam com você.")

    def _ao_fechar(self):
        if hasattr(self, "previa_corte"):
            self.previa_corte.parar()  # não deixa o player do "Assistir trecho" aberto sozinho
        estado = getattr(self, "avaliacao", None)
        if (estado is not None and estado.ultimo_uso and not self._aguardando_reinicio
                and not messagebox.askokcancel(
                    "Fechar e remover o programa",
                    "Este era o último uso da versão de avaliação. Ao fechar, o programa será removido "
                    "deste computador (seus arquivos em Downloads/Canivete Digital ficam).\n\nFechar agora?")):
            return
        if self._aguardando_reinicio:
            self.root.destroy()
            return
        if self._atualizacao_em_andamento:
            if not messagebox.askokcancel(
                    "Sair", "Há uma atualização em andamento. Fechar agora pode interrompê-la. Deseja sair?"):
                return
            self.root.destroy()
            return
        # Guarda referências antes do diálogo: as tarefas podem terminar enquanto ele está aberto.
        tarefas = list(getattr(self, "_tarefas", {}).values())
        if tarefas:
            if not messagebox.askokcancel("Sair", f"Há {len(tarefas)} operação(ões) em andamento. "
                                                  "Deseja cancelar e sair?"):
                return
            for tarefa, _ in tarefas:
                tarefa.cancelar()
            # Dá tempo (3 s no total) para os downloads cancelados apagarem os arquivos incompletos.
            import time
            limite = time.monotonic() + 3
            for _, thread in tarefas:
                thread.join(timeout=max(0, limite - time.monotonic()))
        self.root.destroy()

    def _progresso_em_lote(self, prefixo_etapa="", chave=None):
        """Cria callbacks (ao_iniciar_item, ao_status, ao_progredir) que mostram o progresso do lote.

        Chamado no clique (thread principal): ``chave`` padrão = a tela visível, dona da tarefa.
        """
        chave = chave or self._pagina_atual
        estado = {"indice": 1, "total": 1, "etapa": prefixo_etapa}

        def ao_iniciar_item(indice, total, _item):
            estado["indice"], estado["total"] = indice, total

        def ao_status(texto):
            estado["etapa"] = texto

        def ao_progredir(percentual_item):
            geral = ((estado["indice"] - 1) + percentual_item / 100) / estado["total"] * 100
            texto = f"Item {estado['indice']} de {estado['total']}  ·  {estado['etapa']}"
            self._na_ui(self._mostrar_progresso, geral, texto, chave)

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


    # ---------------------------------------------- ajudas comuns às telas

    def _escolher_para_lista(self, lista, titulo, tipo, extensoes):
        """Abre o diálogo de arquivos e adiciona à lista só os compatíveis (avisando os ignorados)."""
        arquivos = filedialog.askopenfilenames(
            title=titulo, filetypes=[(tipo, " ".join(extensoes)), ("Todos os arquivos", "*.*")])
        self._adicionar_arquivos(lista, arquivos, extensoes)

    def _adicionar_arquivos(self, lista, caminhos, extensoes, criar_item=None):
        """Põe na lista os arquivos aceitos pela ferramenta (pastas viram os arquivos de dentro).

        Args:
            lista (ListaDeItens): lista de destino.
            caminhos (Iterable[str]): arquivos e/ou pastas (escolhidos ou soltos na tela).
            extensoes (Iterable[str]): extensões aceitas (ex.: "*.pdf").
            criar_item (Callable[[str], tuple[object, str]] | None): transforma o caminho em
                (valor, rótulo) da lista; padrão = (caminho, nome do arquivo).
        """
        if lista.bloqueada:
            return  # a ferramenta desta lista está trabalhando
        criar_item = criar_item or (lambda c: (c, os.path.basename(c)))
        aceitos, ignorados = arrastar.filtrar_por_extensao(arrastar.expandir_pastas(caminhos), extensoes)
        for caminho in aceitos:
            lista.adicionar(*criar_item(caminho))
        if ignorados:
            messagebox.showwarning("Arquivos ignorados",
                                   "Estes arquivos não servem para esta ferramenta e foram ignorados:\n\n"
                                   + "\n".join(os.path.basename(c) for c in ignorados[:10])
                                   + ("\n..." if len(ignorados) > 10 else ""))

    def _permitir_soltar(self, alvos, ao_soltar, destaque=None, textos=False, com_original=False):
        """Deixa arrastar arquivos (e textos/links, se ``textos``) para os widgets ``alvos``.

        Args:
            alvos (Iterable[tk.Widget]): onde se pode soltar.
            ao_soltar (Callable): recebe os itens soltos (veja ``arrastar.aceitar_soltura``).
            destaque (tk.Widget | None): widget com borda que acende enquanto algo é arrastado sobre ele.
            textos (bool): também aceita texto.
            com_original (bool): passa também o conteúdo original solto.
        """
        if not self._arrastar:
            return

        def acender(ligado):
            if destaque is not None:
                c = PALETAS[self._tema]
                destaque.configure(highlightthickness=2 if ligado else 1,
                                   highlightbackground=c["destaque"] if ligado else c["borda"])

        arrastar.aceitar_soltura(alvos, ao_soltar, lambda: acender(True), lambda: acender(False),
                                 textos=textos, com_original=com_original)

    def _soltar_na_lista(self, lista, extensoes, criar_item=None):
        """Lista que aceita arquivos arrastados. ``extensoes`` pode ser função (muda com a ferramenta)."""
        ler = extensoes if callable(extensoes) else (lambda: extensoes)
        self._permitir_soltar(
            [lista.listbox, lista.label_vazio],
            lambda itens: self._adicionar_arquivos(lista, arrastar.separar_links(itens)[1], ler(), criar_item),
            destaque=lista.listbox)
        self._avisar_que_pode_arrastar(lista, "os arquivos")

    def _avisar_que_pode_arrastar(self, lista, o_que):
        if self._arrastar:
            texto = lista.label_vazio.cget("text")
            lista.label_vazio.configure(text=f"{texto}\nVocê também pode arrastar {o_que} para cá.")

    def _soltar_links(self, entry, itens, adicionar):
        """Põe os links soltos no campo e adiciona (a validação é a mesma do botão Adicionar)."""
        entry.delete(0, tk.END)
        entry.insert(0, " ".join(itens))
        adicionar()

    def _rodar_lote(self, processador, lista, pasta, operacao, verbo):
        """Roda ``operacao(ao_progredir, ao_iniciar_item)`` numa thread e mostra o resultado no fim.

        Args:
            processador: tarefa cancelável (``ProcessadorEmLote`` ou ``ConversorEmLote``).
            lista (ListaDeItens): lista de origem (os itens concluídos saem dela).
            pasta (str): pasta de saída (aberta no fim).
            operacao (Callable): chama o método do processador com os callbacks.
            verbo (str): usado no progresso (ex.: "Convertendo").
        """
        ao_iniciar_item, _, ao_progredir = self._progresso_em_lote(f"{verbo}: ")

        def trabalho():
            try:
                sucessos, falhas = operacao(ao_progredir, ao_iniciar_item)
                self._na_ui(self._concluir_lote, lista, pasta, sucessos, falhas)
            except ConversaoCancelada as cancelamento:
                self._na_ui(lista.remover_valores, [o for s in cancelamento.concluidos for o in s.origens])
                salvos = len(cancelamento.concluidos)
                extra = f"\n\n{salvos} arquivo(s) já tinham sido salvos em:\n{pasta}" if salvos else ""
                self._na_ui(messagebox.showinfo, "Cancelado", f"A operação foi cancelada.{extra}")
            except Exception as erro:  # noqa: BLE001 - nunca terminar em silêncio para o usuário
                traceback.print_exc()
                self._na_ui(messagebox.showerror, "Erro inesperado",
                            f"A operação parou por um erro inesperado:\n\n{mensagem_de_erro_amigavel(erro)}")

        self._iniciar_tarefa(processador, trabalho)

    def _concluir_lote(self, lista, pasta, sucessos, falhas):
        """Tira da lista o que deu certo e mostra o resumo (o que falhou fica para tentar de novo)."""
        lista.remover_valores([origem for s in sucessos for origem in s.origens])
        linhas = []
        if sucessos:
            linhas.append(f"{len(sucessos)} concluído(s). Resultados em:\n{pasta}\n")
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
            messagebox.showerror("Não foi possível concluir", "\n".join(linhas))
            return
        tem_aviso = falhas or any(s.aviso for s in sucessos)
        (messagebox.showwarning if tem_aviso else messagebox.showinfo)("Concluído", "\n".join(linhas))
        if any(s.saidas for s in sucessos):
            abrir_pasta(pasta)


def main():
    """Ponto de entrada da aplicação gráfica."""
    config.migrar_pasta_antiga()
    config.configurar_ffmpeg_local()
    config.ocultar_janelas_de_console()
    config.definir_id_do_app_windows()
    limpar_sobras_temporarias()
    pasta_app = config.pasta_da_aplicacao()
    estado = avaliacao.registrar_uso(pasta_app, contar=not avaliacao.foi_reinicio())
    root = tk.Tk()
    if estado is not None and estado.esgotada:
        # O último uso terminou sem conseguir se remover (ex.: o PC desligou): remove agora.
        root.withdraw()
        messagebox.showinfo("Versão de avaliação encerrada",
                            "Os usos desta versão de avaliação acabaram, e o programa será removido agora.\n\n"
                            "Os arquivos que você gerou (pasta Downloads/Canivete Digital) continuam com você.")
        avaliacao.agendar_remocao(pasta_app)
        root.destroy()
        return
    app = Aplicacao(root, avaliacao_atual=estado)
    root.mainloop()
    if estado is not None and estado.ultimo_uso and not app._reiniciou:
        avaliacao.agendar_remocao(pasta_app)
