"""Componentes visuais reutilizados pelas telas: paleta de cores, dica flutuante, ícone (i) e lista de itens."""

import tkinter as tk
import weakref
from tkinter import ttk

from .utils import mover_itens

# Restrito de propósito: neutros + uma cor de destaque (ações principais, seleção e foco).
PALETAS = {
    "claro": {
        "fundo": "#FFFFFF", "painel": "#FFFFFF", "lateral": "#F2F4F7", "lateral_hover": "#E6EAF0",
        "lateral_selecao": "#DCE6F9", "texto": "#1B1F24", "suave": "#5B6470", "destaque": "#2563EB",
        "destaque_ativo": "#1D4ED8", "borda": "#D8DDE3", "campo": "#FFFFFF", "selecao": "#DBE7FD",
        "perigo": "#C62828", "perigo_ativo": "#A31F1F",
        # Fundo do botão principal e texto do item ativo do menu: contraste ≥ 4,5:1 com o que está atrás.
        "botao": "#2563EB", "botao_ativo": "#1D4ED8", "menu_ativo": "#1D4ED8",
    },
    "escuro": {
        "fundo": "#16191D", "painel": "#16191D", "lateral": "#1E2227", "lateral_hover": "#262B32",
        "lateral_selecao": "#22324D", "texto": "#E6E9ED", "suave": "#9AA3AD", "destaque": "#4C8DF6",
        "destaque_ativo": "#3B7BE8", "borda": "#2F353C", "campo": "#101316", "selecao": "#22324D",
        "perigo": "#E5484D", "perigo_ativo": "#CC3A3F",
        "botao": "#2F6BD8", "botao_ativo": "#2A5FC4", "menu_ativo": "#8DB6FF",
    },
}

# A dica usa o mesmo fundo escuro nos dois temas: destaca do conteúdo sem depender da paleta.
_DICA_FUNDO, _DICA_TEXTO = "#1B1F24", "#F3F4F6"

_FONTE_INFO = ("Georgia", 9, "bold italic")  # "i" com serifa: reconhecível como ícone de informação

_PLURAIS = {"imagem": "imagens", "item": "itens"}  # os que não terminam só com "s"


class Dica:
    """Balão de explicação preso a um widget: abre ao passar o mouse, ao focar ou ao clicar (fixa)."""

    def __init__(self, widget, texto, largura=340):
        """
        Args:
            widget (tk.Widget): widget que mostra a dica.
            texto (str): explicação.
            largura (int): largura máxima do texto em px (quebra linhas acima disso).
        """
        self.widget, self.texto, self.largura = widget, texto, largura
        self.janela = None
        self.fixa = False
        widget.bind("<Enter>", lambda _e: self.mostrar(), add="+")
        widget.bind("<Leave>", lambda _e: None if self.fixa else self.ocultar(), add="+")
        widget.bind("<Destroy>", lambda _e: self.ocultar(), add="+")

    def mostrar(self):
        """Abre o balão logo abaixo do widget (se ainda não estiver aberto)."""
        if self.janela is not None or not self.widget.winfo_viewable():
            return
        x = self.widget.winfo_rootx()
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 6
        self.janela = tk.Toplevel(self.widget)
        self.janela.wm_overrideredirect(True)
        self.janela.wm_attributes("-topmost", True)
        tk.Label(self.janela, text=self.texto, justify=tk.LEFT, wraplength=self.largura, background=_DICA_FUNDO,
                 foreground=_DICA_TEXTO, padx=10, pady=8, font="TkDefaultFont").pack()
        # Não deixa o balão sair pela direita da tela.
        self.janela.update_idletasks()
        x = min(x, self.widget.winfo_screenwidth() - self.janela.winfo_width() - 8)
        self.janela.geometry(f"+{max(0, x)}+{y}")

    def ocultar(self):
        """Fecha o balão."""
        self.fixa = False
        if self.janela is not None:
            self.janela.destroy()
            self.janela = None

    def alternar(self):
        """Clique/Enter: fixa o balão aberto (para ler com calma) ou fecha."""
        if self.fixa:
            self.ocultar()
        else:
            self.mostrar()
            self.fixa = True


class Info(tk.Canvas):
    """Ícone (i) desenhado (não é um caractere de fonte), que mostra uma explicação.

    Abre ao passar o mouse, ao receber foco pelo Tab, ou ao clicar/apertar Enter (fica aberto até
    clicar de novo, apertar Esc ou sair do campo).
    """

    _instancias = weakref.WeakSet()
    TAMANHO = 17

    def __init__(self, pai, texto, fundo="painel"):
        """
        Args:
            pai (tk.Widget): widget pai.
            texto (str): explicação mostrada no balão.
            fundo (str): chave da paleta usada como fundo (o Canvas não herda a cor do pai).
        """
        super().__init__(pai, width=self.TAMANHO, height=self.TAMANHO, highlightthickness=0, borderwidth=0,
                         cursor="hand2", takefocus=1)
        self._chave_fundo = fundo
        self._cores = ("#8A939E", "#2563EB")
        self._cor_letra = "#FFFFFF"
        self._focado = False
        self.dica = Dica(self, texto)
        self.bind("<Button-1>", lambda _e: self.dica.alternar())
        for tecla in ("<Return>", "<space>"):
            self.bind(tecla, lambda _e: self.dica.alternar())
        self.bind("<Escape>", lambda _e: self.dica.ocultar())
        self.bind("<FocusIn>", lambda _e: self._foco(True))
        self.bind("<FocusOut>", lambda _e: self._foco(False))
        self.bind("<Enter>", lambda _e: self._desenhar(ativo=True), add="+")
        self.bind("<Leave>", lambda _e: self._desenhar(ativo=self._focado), add="+")
        Info._instancias.add(self)
        self._desenhar()

    def _foco(self, focado):
        self._focado = focado
        self._desenhar(ativo=focado)
        if focado:
            self.dica.mostrar()
        else:
            self.dica.ocultar()

    def _desenhar(self, ativo=False):
        self.delete("all")
        cor = self._cores[1] if ativo else self._cores[0]
        t = self.TAMANHO
        # Círculo preenchido + "i" vazado: lê bem em 17 px. A letra vem da fonte (o Tk suaviza texto,
        # mas não suaviza linhas finas do Canvas, que ficariam serrilhadas).
        self.create_oval(0, 0, t - 1, t - 1, fill=cor, outline=cor)
        self.create_text(t / 2, t / 2, text="i", fill=self._cor_letra, font=_FONTE_INFO)

    @classmethod
    def recolorir_todos(cls, paleta):
        """Aplica o tema a todos os ícones (i) existentes.

        Args:
            paleta (dict): cores do tema atual.
        """
        for info in list(cls._instancias):
            try:
                existe = info.winfo_exists()
            except tk.TclError:  # a janela inteira já foi fechada
                existe = False
            if not existe:  # ícone de uma janela destruída (ex.: várias janelas nos testes)
                cls._instancias.discard(info)
                continue
            info.configure(bg=paleta[info._chave_fundo])
            info._cores = (paleta["suave"], paleta["destaque"])
            info._cor_letra = paleta[info._chave_fundo]
            info._desenhar(ativo=info._focado)


class ListaDeItens(ttk.Frame):
    """Lista com barra de rolagem, botões de remover/limpar, contador e mensagem de lista vazia.

    Guarda o valor real de cada linha (link, caminho ou ``ItemTranscricao``) separado do texto
    exibido, e ignora itens repetidos.
    """

    def __init__(self, pai, nome_item="item", altura=8, com_ordenacao=False, ao_mudar=None, vazio=""):
        """
        Args:
            pai (tk.Widget): widget pai.
            nome_item (str): usado no contador (ex.: "link" -> "3 links").
            altura (int): quantidade de linhas visíveis.
            com_ordenacao (bool): mostra os botões Subir/Descer (quando a ordem importa).
            ao_mudar (Callable[[], None] | None): chamado quando itens entram/saem ou a seleção muda.
            vazio (str): frase mostrada dentro da lista quando ela está vazia (ensina o próximo passo).
        """
        super().__init__(pai, style="Painel.TFrame")
        self._valores = []
        self._nome_item = nome_item
        self._ao_mudar = ao_mudar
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
        self.label_vazio = ttk.Label(self, text=vazio, style="Vazio.TLabel", justify=tk.CENTER)

        barra = ttk.Frame(self, style="Painel.TFrame")
        barra.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(8, 0))
        self._botoes_ordenacao = []
        if com_ordenacao:
            for texto, delta in (("Subir", -1), ("Descer", 1)):
                botao = ttk.Button(barra, text=texto, style="Pequeno.TButton", command=lambda d=delta: self.mover(d))
                botao.pack(side=tk.LEFT, padx=(0, 6))
                self._botoes_ordenacao.append(botao)
        self.botao_remover = ttk.Button(barra, text="Remover selecionados", style="Pequeno.TButton",
                                        command=self.remover_selecionados)
        self.botao_remover.pack(side=tk.LEFT)
        self.botao_limpar = ttk.Button(barra, text="Limpar", style="Pequeno.TButton", command=self.limpar)
        self.botao_limpar.pack(side=tk.LEFT, padx=6)
        self.contador = ttk.Label(barra, style="Suave.TLabel")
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
            bool: True se foi adicionado (False se já existia ou a lista está bloqueada).
        """
        if self.bloqueada or valor in self._valores:
            return False
        self._valores.append(valor)
        self.listbox.insert(tk.END, f"  {rotulo}")  # Listbox não tem padding interno
        self.listbox.see(tk.END)
        self._atualizar_contador()
        return True

    def inserir(self, indice, valor, rotulo):
        """Insere um item numa posição (ex.: a cópia de uma página logo abaixo da original).

        Args:
            indice (int): posição (0 = primeira).
            valor (object): valor real do item (não pode repetir um que já está na lista).
            rotulo (str): texto exibido.

        Returns:
            bool: True se foi inserido.
        """
        if self.bloqueada or valor in self._valores:
            return False
        self._valores.insert(indice, valor)
        self.listbox.insert(indice, f"  {rotulo}")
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
        total = len(self._valores)
        plural = self._nome_item if total == 1 else _PLURAIS.get(self._nome_item, f"{self._nome_item}s")
        self.contador.configure(text=f"{total} {plural}" if total else "")
        if total:
            self.label_vazio.place_forget()
        else:
            self.label_vazio.place(in_=self.listbox, relx=0.5, rely=0.5, anchor="center")
        if self._ao_mudar:
            self._ao_mudar()
