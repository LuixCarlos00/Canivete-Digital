"""Prévia do "Cortar trecho": linha do tempo com início/fim arrastáveis, quadros do vídeo e botão de assistir.

Tudo que chama o ffmpeg (duração, quadros) roda numa thread; o resultado volta para a tela pela
função ``na_ui`` da janela principal (só a thread principal mexe em widgets). Pedidos antigos são
descartados por um contador de geração: se o usuário arrastou de novo, a imagem velha não aparece.
"""

import base64
import os
import threading
import tkinter as tk
from tkinter import messagebox, ttk

from .ferramentas_midia import (
    ErroMidia,
    duracao_da_midia,
    e_video,
    extrair_quadro,
    ffplay_disponivel,
    formatar_tempo,
    interpretar_tempo,
    tocar_trecho,
)
from .utils import mensagem_de_erro_amigavel

LARGURA_QUADRO = 160  # px de cada miniatura (início e fim)
ALTURA_LINHA = 44
MARGEM_LINHA = 12  # espaço nas pontas da linha do tempo para a alça não sair do desenho
ESPERA_QUADRO_MS = 250  # espera o usuário parar de digitar/arrastar antes de buscar o quadro
_RAIO_ALCA = 7


def segundo_para_x(segundo, duracao, largura, margem=MARGEM_LINHA):
    """Posição horizontal (px) de um instante na linha do tempo.

    Args:
        segundo (float): instante.
        duracao (float): duração total (> 0).
        largura (int): largura do desenho em px.
        margem (int): espaço em cada ponta.

    Returns:
        float: coordenada x, limitada às pontas da linha.
    """
    util = max(1, largura - 2 * margem)
    return margem + max(0.0, min(1.0, segundo / duracao if duracao else 0.0)) * util


def x_para_segundo(x, duracao, largura, margem=MARGEM_LINHA):
    """Instante correspondente a uma posição horizontal (inverso de ``segundo_para_x``).

    Args:
        x (float): coordenada x do clique/arraste.
        duracao (float): duração total.
        largura (int): largura do desenho em px.
        margem (int): espaço em cada ponta.

    Returns:
        float: instante em segundos, entre 0 e ``duracao``.
    """
    util = max(1, largura - 2 * margem)
    return max(0.0, min(1.0, (x - margem) / util)) * duracao


class PreviaCorte(ttk.Frame):
    """Campos de início/fim + linha do tempo + miniaturas + botão "Assistir trecho"."""

    def __init__(self, pai, na_ui):
        """
        Args:
            pai (tk.Widget): widget pai.
            na_ui (Callable): agenda uma função na thread principal (``Aplicacao._na_ui``).
        """
        super().__init__(pai, style="Painel.TFrame")
        self._na_ui = na_ui
        self._arquivo = None
        self._duracao = None
        self._geracao = 0  # muda a cada arquivo novo: respostas de arquivos anteriores são ignoradas
        self._pedidos_quadro = {"inicio": 0, "fim": 0}
        self._agendado = {}
        self._imagens = {}  # referências vivas das PhotoImage (senão o Tk apaga a imagem)
        self._arrastando = None
        self._player = None
        self._cores = {"trilho": "#334155", "selecao": "#3B82F6", "alca": "#F1F5F9", "fundo": "#1E293B"}
        self._montar()

    # ------------------------------------------------------------------ layout

    def _montar(self):
        # Miniatura do início | campos + linha do tempo | miniatura do fim: cabe numa faixa baixa.
        self.columnconfigure(1, weight=1)
        self._rotulos, self._quadros = {}, {}
        for coluna, chave in ((0, "inicio"), (2, "fim")):
            caixa = ttk.Frame(self, style="Painel.TFrame", width=LARGURA_QUADRO)
            caixa.grid(row=0, column=coluna, sticky="n", padx=(0, 14) if coluna == 0 else (14, 0))
            self._rotulos[chave] = ttk.Label(caixa, style="Dica.TLabel")
            self._rotulos[chave].pack(anchor="w")
            self._quadros[chave] = ttk.Label(caixa, style="Dica.TLabel", wraplength=LARGURA_QUADRO)
            self._quadros[chave].pack(anchor="w", pady=(2, 0))

        centro = ttk.Frame(self, style="Painel.TFrame")
        centro.grid(row=0, column=1, sticky="nsew")
        centro.columnconfigure(0, weight=1)
        campos = ttk.Frame(centro, style="Painel.TFrame")
        campos.grid(row=0, column=0, sticky="ew")
        ttk.Label(campos, text="Início:", style="Dica.TLabel").pack(side=tk.LEFT)
        self.entry_inicio = ttk.Entry(campos, width=10)
        self.entry_inicio.insert(0, "00:00:00")
        self.entry_inicio.pack(side=tk.LEFT, padx=(8, 16))
        ttk.Label(campos, text="Fim:", style="Dica.TLabel").pack(side=tk.LEFT)
        self.entry_fim = ttk.Entry(campos, width=10)
        self.entry_fim.insert(0, "00:01:00")
        self.entry_fim.pack(side=tk.LEFT, padx=(8, 0))
        for entry in (self.entry_inicio, self.entry_fim):
            entry.bind("<KeyRelease>", lambda _e: self._ao_digitar())
        self.botao_assistir = ttk.Button(campos, text="▶ Assistir trecho", command=self._assistir)
        self.botao_assistir.pack(side=tk.RIGHT)

        self.canvas = tk.Canvas(centro, height=ALTURA_LINHA, highlightthickness=0, borderwidth=0)
        self.canvas.grid(row=1, column=0, sticky="ew", pady=(8, 2))
        self.canvas.bind("<Configure>", lambda _e: self._desenhar())
        self.canvas.bind("<ButtonPress-1>", self._ao_clicar)
        self.canvas.bind("<B1-Motion>", self._ao_arrastar)
        self.canvas.bind("<ButtonRelease-1>", self._ao_soltar)
        self.label_info = ttk.Label(centro, style="Dica.TLabel")
        self.label_info.grid(row=2, column=0, sticky="w")
        ttk.Label(centro, text="Arraste as bolinhas ou digite os tempos (HH:MM:SS). O mesmo trecho é cortado de "
                               "todos os arquivos da lista.", style="Dica.TLabel", wraplength=480) \
            .grid(row=3, column=0, sticky="w", pady=(2, 0))
        self._mostrar_sem_arquivo()

    def aplicar_tema(self, paleta):
        """Recolore a linha do tempo (o Canvas não segue o ttk.Style).

        Args:
            paleta (dict): cores do tema atual (``PALETAS`` da janela principal).
        """
        self._cores = {"trilho": paleta["borda"], "selecao": paleta["destaque"], "alca": paleta["texto"],
                       "fundo": paleta["painel"]}
        self.canvas.configure(bg=paleta["painel"])
        self._desenhar()

    # ---------------------------------------------------------------- leitura

    @property
    def inicio(self):
        """str: texto do campo Início."""
        return self.entry_inicio.get()

    @property
    def fim(self):
        """str: texto do campo Fim."""
        return self.entry_fim.get()

    def _tempos(self):
        """(início, fim) em segundos, ou None se algum campo estiver inválido."""
        try:
            return interpretar_tempo(self.inicio), interpretar_tempo(self.fim)
        except ErroMidia:
            return None

    # -------------------------------------------------------------- arquivo

    def definir_arquivo(self, caminho):
        """Mostra a prévia de outro arquivo (ou limpa, com None). Não faz nada se for o mesmo.

        Args:
            caminho (str | None): vídeo/áudio a pré-visualizar.
        """
        if caminho == self._arquivo:
            return
        self._arquivo, self._duracao = caminho, None
        self._geracao += 1
        if caminho is None:
            self._mostrar_sem_arquivo()
            return
        self.label_info.configure(text=f"Lendo {os.path.basename(caminho)}...")
        geracao = self._geracao
        threading.Thread(target=self._ler_duracao, args=(caminho, geracao), daemon=True).start()

    def _mostrar_sem_arquivo(self):
        self.label_info.configure(text="Adicione um arquivo para ver a prévia.")
        for chave in ("inicio", "fim"):
            self._rotulos[chave].configure(text="")
            self._quadros[chave].configure(image="", text="")
        self._desenhar()

    def _ler_duracao(self, caminho, geracao):
        try:
            duracao = duracao_da_midia(caminho)
        except Exception:  # noqa: BLE001 - sem duração a prévia só fica indisponível
            duracao = None
        self._na_ui(self._duracao_lida, caminho, geracao, duracao)

    def _duracao_lida(self, caminho, geracao, duracao):
        if geracao != self._geracao:
            return
        self._duracao = duracao
        nome = os.path.basename(caminho)
        if not duracao:
            self.label_info.configure(text=f"{nome}: não deu para ler a duração.")
            self._desenhar()
            return
        self.label_info.configure(text=f"{nome}  ·  duração {formatar_tempo(duracao)}")
        tempos = self._tempos()
        if tempos is None or tempos[1] > duracao or tempos[0] >= duracao:
            # Valores fora do arquivo: começa com o arquivo inteiro selecionado.
            self._escrever(self.entry_inicio, 0 if tempos is None or tempos[0] >= duracao else tempos[0])
            self._escrever(self.entry_fim, duracao)
        self._desenhar()
        self._pedir_quadros(imediato=True)

    @staticmethod
    def _escrever(entry, segundos):
        entry.delete(0, tk.END)
        entry.insert(0, formatar_tempo(segundos))

    # ------------------------------------------------------- linha do tempo

    def _desenhar(self):
        c = self.canvas
        c.delete("all")
        largura = max(c.winfo_width(), 50)
        meio = ALTURA_LINHA // 2
        c.create_line(MARGEM_LINHA, meio, largura - MARGEM_LINHA, meio, fill=self._cores["trilho"], width=6,
                      capstyle=tk.ROUND)
        if not self._duracao:
            return
        tempos = self._tempos()
        if tempos is None:
            return
        x1 = segundo_para_x(tempos[0], self._duracao, largura)
        x2 = segundo_para_x(tempos[1], self._duracao, largura)
        c.create_line(x1, meio, x2, meio, fill=self._cores["selecao"], width=6)
        for x in (x1, x2):
            c.create_oval(x - _RAIO_ALCA, meio - _RAIO_ALCA, x + _RAIO_ALCA, meio + _RAIO_ALCA,
                          fill=self._cores["alca"], outline=self._cores["selecao"], width=2)
        c.create_text(MARGEM_LINHA, ALTURA_LINHA - 2, text="00:00:00", anchor="sw", fill=self._cores["trilho"],
                      font="TkSmallCaptionFont")
        c.create_text(largura - MARGEM_LINHA, ALTURA_LINHA - 2, text=formatar_tempo(self._duracao), anchor="se",
                      fill=self._cores["trilho"], font="TkSmallCaptionFont")

    def _ao_clicar(self, evento):
        tempos = self._tempos()
        if not self._duracao or tempos is None:
            return
        largura = self.canvas.winfo_width()
        x1 = segundo_para_x(tempos[0], self._duracao, largura)
        x2 = segundo_para_x(tempos[1], self._duracao, largura)
        # Pega a alça mais próxima do clique (clicar no trilho também move a alça mais perto).
        self._arrastando = "inicio" if abs(evento.x - x1) <= abs(evento.x - x2) else "fim"
        self._ao_arrastar(evento)

    def _ao_arrastar(self, evento):
        if not self._arrastando or not self._duracao:
            return
        tempos = self._tempos()
        if tempos is None:
            return
        segundo = x_para_segundo(evento.x, self._duracao, self.canvas.winfo_width())
        if self._arrastando == "inicio":
            self._escrever(self.entry_inicio, min(segundo, tempos[1] - 1))
        else:
            self._escrever(self.entry_fim, max(segundo, tempos[0] + 1))
        self._desenhar()
        self._agendar_quadro(self._arrastando)

    def _ao_soltar(self, _evento):
        self._arrastando = None

    def _ao_digitar(self):
        self._desenhar()
        if self._tempos() is not None:
            self._pedir_quadros()

    # -------------------------------------------------------------- quadros

    def _pedir_quadros(self, imediato=False):
        for chave in ("inicio", "fim"):
            self._agendar_quadro(chave, 1 if imediato else ESPERA_QUADRO_MS)

    def _agendar_quadro(self, chave, espera=ESPERA_QUADRO_MS):
        """Busca o quadro só quando o usuário para de mexer (evita dezenas de ffmpeg por segundo)."""
        if self._agendado.get(chave):
            self.after_cancel(self._agendado[chave])
        self._agendado[chave] = self.after(espera, lambda: self._buscar_quadro(chave))

    def _buscar_quadro(self, chave):
        self._agendado[chave] = None
        tempos = self._tempos()
        if not self._arquivo or not self._duracao or tempos is None:
            return
        segundo = tempos[0] if chave == "inicio" else tempos[1]
        texto = f"{'Início' if chave == 'inicio' else 'Fim'}: {formatar_tempo(segundo)}"
        self._rotulos[chave].configure(text=texto)
        if not e_video(self._arquivo):
            self._quadros[chave].configure(image="", text="(arquivo de áudio: use ▶ Assistir trecho)")
            return
        self._pedidos_quadro[chave] += 1
        pedido = (self._geracao, self._pedidos_quadro[chave])
        # O último quadro exato fica depois do fim do vídeo: recua um pouco para sempre ter imagem.
        instante = min(segundo, self._duracao - 0.1)
        threading.Thread(target=self._ler_quadro, args=(self._arquivo, instante, chave, pedido), daemon=True).start()

    def _ler_quadro(self, caminho, segundo, chave, pedido):
        try:
            png = extrair_quadro(caminho, segundo, LARGURA_QUADRO)
        except Exception:  # noqa: BLE001 - quadro é só prévia: falhou, mostra texto
            png = None
        self._na_ui(self._quadro_lido, chave, pedido, png)

    def _quadro_lido(self, chave, pedido, png):
        if pedido != (self._geracao, self._pedidos_quadro[chave]):
            return  # resposta de um pedido antigo: já existe outro mais novo a caminho
        if png is None:
            self._quadros[chave].configure(image="", text="(sem imagem neste ponto)")
            return
        try:
            imagem = tk.PhotoImage(data=base64.b64encode(png).decode("ascii"))
        except tk.TclError:
            self._quadros[chave].configure(image="", text="(sem imagem neste ponto)")
            return
        self._imagens[chave] = imagem
        self._quadros[chave].configure(image=imagem, text="")

    # ---------------------------------------------------------------- player

    def _assistir(self):
        if not self._arquivo:
            messagebox.showinfo("Assistir trecho", "Adicione um arquivo à lista primeiro.")
            return
        if not ffplay_disponivel():
            messagebox.showwarning("Assistir trecho", "O player (ffplay) não foi encontrado. "
                                   "Rode o instalador de novo para instalá-lo junto com o ffmpeg.")
            return
        self.parar()
        try:
            self._player = tocar_trecho(self._arquivo, self.inicio, self.fim)
        except ErroMidia as erro:
            messagebox.showwarning("Tempo inválido", str(erro))
        except OSError as erro:
            messagebox.showerror("Assistir trecho", mensagem_de_erro_amigavel(erro))

    def parar(self):
        """Fecha o player aberto por "Assistir trecho", se ainda estiver aberto."""
        if self._player is not None and self._player.poll() is None:
            self._player.kill()
        self._player = None
