"""Telas do grupo "Vídeo e áudio": baixar do YouTube, extrair áudio, comprimir vídeo e cortar trecho."""

import os
import tkinter as tk
from tkinter import messagebox, ttk

from . import config
from .downloader import TIPO_AUDIO, TIPO_AUDIO_MP3, TIPO_VIDEO, DownloadCancelado, Downloader
from .ferramentas_midia import (
    EXTENSOES_AUDIO_LOCAL,
    EXTENSOES_VIDEO,
    PERFIS_COMPRESSAO,
    ErroMidia,
    ProcessadorMidiaEmLote,
    validar_intervalo_de_tempo,
)
from .gui_previa import PreviaCorte
from .utils import abrir_pasta

_NIVEIS_VIDEO = (
    ("leve", "Leve", "quase igual ao original"),
    ("medio", "Médio", "bom equilíbrio entre tamanho e imagem"),
    ("alta", "Forte", "menor arquivo, imagem mais simples"),
)


class PaginasMidiaMixin:
    """Monta e controla as telas de vídeo e áudio."""

    def _paginas_video_audio(self):
        return [
            ("youtube", "Baixar do YouTube", self._montar_youtube),
            ("extrair", "Extrair áudio", self._montar_extrair),
            ("comprimir_video", "Comprimir vídeo", self._montar_comprimir_video),
            ("cortar", "Cortar trecho", self._montar_cortar),
        ]

    def _botao_escolher(self, pai, comando, texto="Escolher arquivos..."):
        botao = self._botao(pai, texto, comando)
        botao.grid(row=0, column=0, sticky="w")
        return botao

    def _radios(self, pai, variavel, opcoes, ao_mudar=None):
        """Linha de opções (Radiobutton). ``opcoes`` = [(valor, texto)]."""
        frame = ttk.Frame(pai, style="Painel.TFrame")
        for valor, texto in opcoes:
            ttk.Radiobutton(frame, text=texto, value=valor, variable=variavel, style="Painel.TRadiobutton",
                            command=ao_mudar).pack(side=tk.LEFT, padx=(0, 22))
        return frame

    # ---------------------------------------------------------------- YouTube

    def _montar_youtube(self):
        self.formato = tk.StringVar(value=TIPO_VIDEO)
        pg = self._nova_pagina(
            "youtube", "Baixar do YouTube", "Baixe vídeos ou só o áudio a partir de links do YouTube.",
            "Cole um ou vários links de uma vez (um por linha, ou separados por espaço ou vírgula). "
            "O botão Colar já cola e adiciona.\n\nVídeo: MP4 em até 1080p (H.264), abre em qualquer player.\n"
            "Áudio M4A: qualidade original do YouTube.\nÁudio MP3: funciona em qualquer aparelho.",
            pasta=lambda: config.PASTA_VIDEOS if self.formato.get() == TIPO_VIDEO else config.PASTA_AUDIOS)
        c = pg.corpo
        c.rowconfigure(1, weight=1)
        linha = ttk.Frame(c, style="Painel.TFrame")
        linha.grid(row=0, column=0, sticky="ew")
        linha.columnconfigure(0, weight=1)
        self.entry_baixar = ttk.Entry(linha)
        self.entry_baixar.grid(row=0, column=0, sticky="ew")
        self.entry_baixar.bind("<Return>", lambda _e: self._adicionar_links_baixar())
        self._botao(linha, "Colar", lambda: self._colar_e_adicionar(self.entry_baixar, self._adicionar_links_baixar)) \
            .grid(row=0, column=1, padx=(8, 0))
        self._botao(linha, "Adicionar", self._adicionar_links_baixar).grid(row=0, column=2, padx=(8, 0))

        self.lista_baixar = self._nova_lista(c, "link", 7, vazio="Cole links do YouTube no campo acima.")
        self.lista_baixar.grid(row=1, column=0, sticky="nsew", pady=(12, 0))
        self._permitir_soltar(
            [self.lista_baixar.listbox, self.lista_baixar.label_vazio, self.entry_baixar],
            lambda itens: self._soltar_links(self.entry_baixar, itens, self._adicionar_links_baixar),
            destaque=self.lista_baixar.listbox, textos=True)
        self._avisar_que_pode_arrastar(self.lista_baixar, "links do navegador")

        self._rotulo(c, "Formato").grid(row=2, column=0, sticky="w", pady=(18, 6))
        self._radios(c, self.formato, ((TIPO_VIDEO, "Vídeo (MP4)"), (TIPO_AUDIO, "Áudio (M4A)"),
                                       (TIPO_AUDIO_MP3, "Áudio (MP3)")),
                     ao_mudar=lambda: self._atualizar_pasta(pg)).grid(row=3, column=0, sticky="w")
        self._acao(pg, "Baixar", self._baixar)

    def _adicionar_links_baixar(self):
        if self.lista_baixar.bloqueada:
            return
        for url in self._ler_links(self.entry_baixar):
            self.lista_baixar.adicionar(url, url)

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
                self._na_ui(self.lista_baixar.remover_valores, [url for url, _ in cancelamento.baixados])
                salvos = len(cancelamento.baixados)
                extra = f"\n\n{salvos} arquivo(s) já tinham sido salvos em:\n{pasta}" if salvos else ""
                self._na_ui(messagebox.showinfo, "Cancelado", f"O download foi cancelado.{extra}")

        self._iniciar_tarefa(downloader, trabalho)

    def _concluir_download(self, baixados, falhas, pasta):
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

    # ------------------------------------------------------- arquivos locais

    def _tela_arquivos_midia(self, chave, titulo, resumo, ajuda, extensoes, vazio, altura=7, ao_mudar=None):
        """Molde das telas que trabalham com arquivos do computador. Retorna (pagina, lista)."""
        pg = self._nova_pagina(chave, titulo, resumo, ajuda, pasta=config.PASTA_MIDIA)
        c = pg.corpo
        c.rowconfigure(1, weight=1)
        botoes = ttk.Frame(c, style="Painel.TFrame")
        botoes.grid(row=0, column=0, sticky="w")
        lista = self._nova_lista(c, "arquivo", altura, ao_mudar=ao_mudar, vazio=vazio)
        lista.grid(row=1, column=0, sticky="nsew", pady=(12, 0))
        self._soltar_na_lista(lista, extensoes)
        self._botao_escolher(botoes, lambda: self._escolher_para_lista(
            lista, "Escolha um ou mais arquivos", "Vídeos e áudios", extensoes))
        return pg, lista

    def _montar_extrair(self):
        self.formato_extracao = tk.StringVar(value="mp3")
        pg, self.lista_extrair = self._tela_arquivos_midia(
            "extrair", "Extrair áudio", "Tire só o áudio de vídeos que já estão no computador.",
            "Aceita MP4, MKV, AVI e MOV. O vídeo original não é alterado; o áudio sai num arquivo novo "
            "com o mesmo nome.", EXTENSOES_VIDEO, "Clique em Escolher arquivos para adicionar vídeos.")
        self._rotulo(pg.corpo, "Formato do áudio",
                     "MP3: toca em qualquer aparelho (celular, carro, TV).\n"
                     "M4A (AAC): um pouco melhor no mesmo tamanho; ideal para iPhone e computadores.") \
            .grid(row=2, column=0, sticky="w", pady=(18, 6))
        self._radios(pg.corpo, self.formato_extracao, (("mp3", "MP3"), ("m4a", "M4A"))) \
            .grid(row=3, column=0, sticky="w")
        self._acao(pg, "Extrair áudio", lambda: self._processar_midia(
            self.lista_extrair, "extrair_audios", self.formato_extracao.get()))

    def _montar_comprimir_video(self):
        self.perfil_video = tk.StringVar(value="medio")
        pg, self.lista_comprimir_video = self._tela_arquivos_midia(
            "comprimir_video", "Comprimir vídeo", "Deixe vídeos menores para mandar por mensagem ou e-mail.",
            "O vídeo é recodificado em MP4 (H.264 + AAC), que abre em qualquer aparelho. Se a cópia não ficar "
            "menor que o original, ela é descartada e o programa avisa.", EXTENSOES_VIDEO,
            "Clique em Escolher arquivos para adicionar vídeos.")
        crfs = ", ".join(f"{rotulo}: CRF {PERFIS_COMPRESSAO[chave][1]}" for chave, rotulo, _ in _NIVEIS_VIDEO)
        self._rotulo(pg.corpo, "Nível de compressão",
                     "Quanto mais forte, menor o arquivo e mais simples a imagem.\n\n"
                     f"Detalhe técnico: fator de qualidade do H.264 ({crfs}). Quanto maior o CRF, menor o arquivo.") \
            .grid(row=2, column=0, sticky="w", pady=(18, 6))
        niveis = ttk.Frame(pg.corpo, style="Painel.TFrame")
        niveis.grid(row=3, column=0, sticky="w")
        for chave, rotulo, explicacao in _NIVEIS_VIDEO:
            ttk.Radiobutton(niveis, text=f"{rotulo}  ·  {explicacao}", value=chave, variable=self.perfil_video,
                            style="Painel.TRadiobutton").pack(anchor="w", pady=1)
        self._acao(pg, "Comprimir", lambda: self._processar_midia(
            self.lista_comprimir_video, "comprimir_videos", self.perfil_video.get()))

    def _montar_cortar(self):
        pg, self.lista_cortar = self._tela_arquivos_midia(
            "cortar", "Cortar trecho", "Guarde só um pedaço de um vídeo ou áudio.",
            "Escolha o início e o fim arrastando as bolinhas ou digitando os tempos (HH:MM:SS; também aceita MM:SS). "
            "As imagens mostram onde o corte começa e termina, e Assistir trecho toca exatamente a parte "
            "escolhida.\n\nO corte é exato (o trecho é recodificado). Com vários arquivos na lista, o mesmo "
            "trecho é cortado de todos.", EXTENSOES_VIDEO + EXTENSOES_AUDIO_LOCAL,
            "Clique em Escolher arquivos para adicionar um vídeo ou áudio.", altura=3,
            ao_mudar=lambda: self._atualizar_previa_corte())
        self.previa_corte = PreviaCorte(pg.corpo, self._na_ui)
        self.previa_corte.grid(row=2, column=0, sticky="ew", pady=(16, 0))
        self._com_tema_proprio.append(self.previa_corte)
        self._acao(pg, "Cortar", self._cortar)

    def _atualizar_previa_corte(self):
        """Mostra na prévia o arquivo selecionado (ou o primeiro da lista)."""
        if hasattr(self, "previa_corte"):  # a lista avisa mudanças antes de a prévia ser criada
            self.previa_corte.definir_arquivo(self.lista_cortar.selecionado())

    def _cortar(self):
        inicio, fim = self.previa_corte.inicio, self.previa_corte.fim
        try:
            validar_intervalo_de_tempo(inicio, fim)
        except ErroMidia as erro:
            messagebox.showwarning("Tempo inválido", str(erro))
            return
        self._processar_midia(self.lista_cortar, "cortar_trechos", inicio, fim)

    def _processar_midia(self, lista, metodo, *opcoes):
        """Roda um método do ``ProcessadorMidiaEmLote`` sobre a lista.

        Args:
            lista (ListaDeItens): arquivos de entrada.
            metodo (str): ex.: "extrair_audios".
            *opcoes: valores já lidos das variáveis Tk (na thread principal, no clique).
        """
        arquivos = lista.valores
        if not arquivos:
            messagebox.showwarning("Lista vazia", "Adicione pelo menos um arquivo à lista.")
            return
        processador = ProcessadorMidiaEmLote(config.PASTA_MIDIA)
        executar = getattr(processador, metodo)
        self._rodar_lote(processador, lista, config.PASTA_MIDIA,
                         lambda progredir, iniciar: executar(arquivos, *opcoes, progredir, iniciar), "Processando")
