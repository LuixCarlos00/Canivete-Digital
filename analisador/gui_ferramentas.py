"""Painel "Editar arquivo do computador" (aba Vídeo e áudio) e abas "Imagens" e "Utilitários" (mixin da ``Aplicacao``).

Ficam fora do ``gui.py`` só para o arquivo não crescer demais; dependem dos mesmos recursos da
``Aplicacao`` (``_secao``, ``_botao``, ``_nova_lista``, ``_iniciar_tarefa``, ``_na_ui``...).
Mesma regra de ouro: o trabalho pesado roda numa thread e só a thread principal mexe na tela.
"""

import os
import tkinter as tk
import traceback
from datetime import datetime
from tkinter import filedialog, messagebox, ttk

from . import config
from .ferramentas_imagem import (
    COMPRIMIR,
    CONVERTER,
    EXTENSOES_IMAGEM,
    FORMATOS_SAIDA,
    ErroImagem,
    ProcessadorImagensEmLote,
    arquivo_e_imagem,
    interpretar_largura_maxima,
    validar_qualidade,
)
from .ferramentas_midia import (
    COMPRIMIR_VIDEO,
    CORTAR,
    EXTRAIR_AUDIO,
    FERRAMENTAS_MIDIA,
    PERFIS_COMPRESSAO,
    ErroMidia,
    ProcessadorMidiaEmLote,
    arquivo_compativel_midia,
    extensoes_da_ferramenta_midia,
    validar_intervalo_de_tempo,
)
from .ferramentas_pdf import ConversaoCancelada
from .gui_previa import PreviaCorte
from .utilitarios import (
    TAMANHO_MAXIMO_SENHA,
    TAMANHO_MINIMO_SENHA,
    ErroUtilitario,
    contar_texto,
    gerar_qrcode,
    gerar_senha,
    nome_arquivo_qrcode,
    remover_quebras_de_linha,
)
from .utils import abrir_pasta, caminho_sem_conflito, garantir_pasta, mensagem_de_erro_amigavel

_LADO_PREVIA_QR = 180  # px: a prévia do QR Code na tela (o PNG salvo tem o tamanho real)


class AbasFerramentasMixin:
    """Monta e controla as abas de imagem, mídia e utilitários."""

    # ------------------------------------------------------------------ comum

    def _escolher_para_lista(self, lista, titulo, tipo, extensoes, compativel):
        """Abre o diálogo de arquivos e adiciona à lista só os compatíveis (avisando os ignorados)."""
        arquivos = filedialog.askopenfilenames(
            title=titulo, filetypes=[(tipo, " ".join(extensoes)), ("Todos os arquivos", "*.*")])
        ignorados = []
        for caminho in arquivos:
            if compativel(caminho):
                lista.adicionar(caminho, os.path.basename(caminho))
            else:
                ignorados.append(os.path.basename(caminho))
        if ignorados:
            messagebox.showwarning("Arquivos ignorados",
                                   "Estes arquivos não servem para esta ferramenta e foram ignorados:\n\n"
                                   + "\n".join(ignorados[:10]))

    def _rodar_lote(self, processador, lista, pasta, operacao, verbo):
        """Roda ``operacao(ao_progredir, ao_iniciar_item)`` numa thread e mostra o resultado no fim.

        Args:
            processador (ProcessadorEmLote): tarefa cancelável.
            lista (ListaDeItens): lista de origem (os itens concluídos saem dela).
            pasta (str): pasta de saída (aberta no fim).
            operacao (Callable): chama o método do processador com os callbacks.
            verbo (str): usado no progresso e nas mensagens (ex.: "Convertendo").
        """
        ao_iniciar_item, _, ao_progredir = self._progresso_em_lote(f"{verbo}: ")

        def trabalho():
            try:
                sucessos, falhas = operacao(ao_progredir, ao_iniciar_item)
                self._na_ui(self._concluir_lote, lista, pasta, sucessos, falhas)
            except ConversaoCancelada as cancelamento:
                self._na_ui(lista.remover_valores, [s.origem for s in cancelamento.concluidos])
                salvos = len(cancelamento.concluidos)
                extra = f"\n\n{salvos} arquivo(s) já tinham sido salvos em:\n{pasta}" if salvos else ""
                self._na_ui(messagebox.showinfo, "Cancelado", f"A operação foi cancelada.{extra}")
            except Exception as erro:  # noqa: BLE001 - nunca terminar em silêncio para o usuário
                traceback.print_exc()
                self._na_ui(messagebox.showerror, "Erro inesperado",
                            f"A operação parou por um erro inesperado:\n\n{mensagem_de_erro_amigavel(erro)}")
            finally:
                self._na_ui(self._finalizar_tarefa)

        self._iniciar_tarefa(processador, trabalho)

    def _concluir_lote(self, lista, pasta, sucessos, falhas):
        """Tira da lista o que deu certo e mostra o resumo (o que falhou fica para tentar de novo)."""
        lista.remover_valores([s.origem for s in sucessos])
        linhas = []
        if sucessos:
            linhas.append(f"{len(sucessos)} arquivo(s) processado(s). Resultados em:\n{pasta}\n")
            for sucesso in sucessos[:15]:
                nome = os.path.basename(sucesso.saida or sucesso.origem)
                extra = sucesso.detalhe or sucesso.aviso
                linhas.append(f"  • {nome}" + (f"  ({extra})" if extra else ""))
            if len(sucessos) > 15:
                linhas.append(f"  ... e mais {len(sucessos) - 15}")
        if falhas:
            linhas.append(f"\n{len(falhas)} falha(s) (continuam na lista para tentar de novo):")
            linhas += [f"  • {os.path.basename(arquivo)}: {msg}" for arquivo, msg in falhas[:10]]
        if falhas and not sucessos:
            messagebox.showerror("Não foi possível processar", "\n".join(linhas))
            return
        tem_aviso = falhas or any(s.aviso for s in sucessos)
        (messagebox.showwarning if tem_aviso else messagebox.showinfo)("Concluído", "\n".join(linhas))
        if any(s.saida for s in sucessos):
            abrir_pasta(pasta)

    def _alternar_frames(self, frames, chave):
        """Mostra só o frame de opções da ferramenta escolhida."""
        for nome, frame in frames.items():
            if nome == chave:
                frame.grid()
            else:
                frame.grid_remove()

    # ---------------------------------------------------------------- imagens

    def _montar_aba_imagens(self, abas):
        aba = ttk.Frame(abas, style="Painel.TFrame", padding=18)
        aba.columnconfigure(0, weight=1)
        aba.rowconfigure(5, weight=1)

        self._secao(aba, 0, "1. Escolha o que fazer")
        modos = ttk.Frame(aba, style="Painel.TFrame")
        modos.grid(row=1, column=0, sticky="w", pady=(4, 0))
        self.modo_imagem = tk.StringVar(value=CONVERTER)
        for posicao, (chave, rotulo) in enumerate(((CONVERTER, "Converter formato"),
                                                   (COMPRIMIR, "Comprimir e redimensionar"))):
            ttk.Radiobutton(modos, text=rotulo, value=chave, variable=self.modo_imagem,
                            command=self._ao_trocar_modo_imagem, style="Painel.TRadiobutton") \
                .grid(row=0, column=posicao, sticky="w", padx=(0, 28))

        self._secao(aba, 2, "2. Adicione as imagens", "Aceita JPG, PNG, WEBP, BMP e ICO. Os originais nunca são alterados.")
        self._botao(aba, "Escolher imagens...", self._escolher_imagens).grid(row=4, column=0, sticky="w")
        self.lista_imagens = self._nova_lista(aba, "imagem", 6)
        self.lista_imagens.grid(row=5, column=0, sticky="nsew", pady=(10, 0))

        frame_converter = ttk.Frame(aba, style="Painel.TFrame")
        ttk.Label(frame_converter, text="Converter para:", style="Dica.TLabel").pack(side=tk.LEFT)
        self.formato_imagem = tk.StringVar(value="png")
        ttk.Combobox(frame_converter, textvariable=self.formato_imagem, values=list(FORMATOS_SAIDA),
                     state="readonly", width=8).pack(side=tk.LEFT, padx=(8, 0))

        frame_comprimir = ttk.Frame(aba, style="Painel.TFrame")
        ttk.Label(frame_comprimir, text="Qualidade (1 a 100):", style="Dica.TLabel").pack(side=tk.LEFT)
        self.qualidade_imagem = tk.StringVar(value="80")
        ttk.Spinbox(frame_comprimir, from_=1, to=100, textvariable=self.qualidade_imagem, width=5) \
            .pack(side=tk.LEFT, padx=(8, 24))
        ttk.Label(frame_comprimir, text="Largura máxima (px, vazio = manter):", style="Dica.TLabel").pack(side=tk.LEFT)
        self.entry_largura = ttk.Entry(frame_comprimir, width=8)
        self.entry_largura.pack(side=tk.LEFT, padx=(8, 0))

        self._frames_imagem = {CONVERTER: frame_converter, COMPRIMIR: frame_comprimir}
        for frame in self._frames_imagem.values():
            frame.grid(row=6, column=0, sticky="w", pady=(10, 0))
        self._alternar_frames(self._frames_imagem, CONVERTER)

        self._botao(aba, "Processar imagens", self._processar_imagens, destaque=True) \
            .grid(row=7, column=0, sticky="e", pady=(14, 0))
        return aba

    def _ao_trocar_modo_imagem(self):
        self._alternar_frames(self._frames_imagem, self.modo_imagem.get())

    def _escolher_imagens(self):
        self._escolher_para_lista(self.lista_imagens, "Escolha uma ou mais imagens", "Imagens",
                                  EXTENSOES_IMAGEM, arquivo_e_imagem)

    def _processar_imagens(self):
        arquivos = self.lista_imagens.valores
        if not arquivos:
            messagebox.showwarning("Lista vazia", "Adicione pelo menos uma imagem à lista.")
            return
        modo, formato = self.modo_imagem.get(), self.formato_imagem.get()  # variáveis Tk: só aqui
        try:
            qualidade = validar_qualidade(self.qualidade_imagem.get())
            largura = interpretar_largura_maxima(self.entry_largura.get())
        except ErroImagem as erro:
            messagebox.showwarning("Opções inválidas", str(erro))
            return

        processador = ProcessadorImagensEmLote(config.PASTA_IMAGENS)
        if modo == CONVERTER:
            def operacao(progredir, iniciar):
                return processador.converter(arquivos, formato, progredir, iniciar)
        else:
            def operacao(progredir, iniciar):
                return processador.comprimir(arquivos, qualidade, largura, progredir, iniciar)
        self._rodar_lote(processador, self.lista_imagens, config.PASTA_IMAGENS, operacao, "Processando")

    # ------------------------------------------------------------------ mídia

    def _montar_aba_midia(self, abas):
        aba = ttk.Frame(abas, style="Painel.TFrame", padding=18)
        aba.columnconfigure(0, weight=1)
        aba.rowconfigure(5, weight=1)

        self._secao(aba, 0, "1. Escolha o que fazer")
        modos = ttk.Frame(aba, style="Painel.TFrame")
        modos.grid(row=1, column=0, sticky="w", pady=(4, 0))
        self.ferramenta_midia = tk.StringVar(value=EXTRAIR_AUDIO)
        self._ferramenta_midia_anterior = EXTRAIR_AUDIO
        for posicao, (chave, rotulo) in enumerate(FERRAMENTAS_MIDIA.items()):
            ttk.Radiobutton(modos, text=rotulo, value=chave, variable=self.ferramenta_midia,
                            command=self._ao_trocar_ferramenta_midia, style="Painel.TRadiobutton") \
                .grid(row=0, column=posicao, sticky="w", padx=(0, 28))

        self._secao(aba, 2, "2. Adicione os arquivos",
                    "Arquivos que já estão no computador: vídeos MP4, MKV, AVI ou MOV (em Cortar trecho, também "
                    "áudios). Os originais nunca são alterados.")
        self._botao(aba, "Escolher arquivos...", self._escolher_midias).grid(row=4, column=0, sticky="w")
        self.lista_midia = self._nova_lista(aba, "arquivo", 4, ao_mudar=lambda: self._atualizar_previa_corte())
        self.lista_midia.grid(row=5, column=0, sticky="nsew", pady=(10, 0))

        frame_extrair = ttk.Frame(aba, style="Painel.TFrame")
        self.formato_extracao = tk.StringVar(value="mp3")
        for texto, valor in (("MP3 (abre em tudo)", "mp3"), ("M4A (melhor qualidade)", "m4a")):
            ttk.Radiobutton(frame_extrair, text=texto, value=valor, variable=self.formato_extracao,
                            style="Painel.TRadiobutton").pack(side=tk.LEFT, padx=(0, 24))

        frame_comprimir = ttk.Frame(aba, style="Painel.TFrame")
        ttk.Label(frame_comprimir, text="Nível de compressão:", style="Dica.TLabel").pack(side=tk.LEFT)
        self.perfil_video = tk.StringVar(value="medio")
        for chave, (rotulo, _crf) in PERFIS_COMPRESSAO.items():
            ttk.Radiobutton(frame_comprimir, text=rotulo, value=chave, variable=self.perfil_video,
                            style="Painel.TRadiobutton").pack(side=tk.LEFT, padx=(12, 0))

        # Prévia: mostra o arquivo selecionado na lista (ou o primeiro); o mesmo trecho vale para todos.
        frame_cortar = self.previa_corte = PreviaCorte(aba, self._na_ui)
        self._com_tema_proprio = getattr(self, "_com_tema_proprio", []) + [frame_cortar]

        self._frames_midia = {EXTRAIR_AUDIO: frame_extrair, COMPRIMIR_VIDEO: frame_comprimir, CORTAR: frame_cortar}
        for frame in self._frames_midia.values():
            frame.grid(row=6, column=0, sticky="ew", pady=(10, 0))
        self._alternar_frames(self._frames_midia, EXTRAIR_AUDIO)

        self._botao(aba, "Processar", self._processar_midia, destaque=True).grid(row=7, column=0, sticky="e", pady=(14, 0))
        return aba

    def _ao_trocar_ferramenta_midia(self):
        nova, anterior = self.ferramenta_midia.get(), self._ferramenta_midia_anterior
        if nova == anterior:
            return
        if self._tarefa_atual is not None:  # a ferramenta em uso já foi lida; não muda no meio
            self.ferramenta_midia.set(anterior)
            return
        if any(not arquivo_compativel_midia(nova, c) for c in self.lista_midia.valores):
            if not messagebox.askokcancel("Trocar de ferramenta", "Trocar de ferramenta vai limpar a lista. Continuar?"):
                self.ferramenta_midia.set(anterior)
                return
            self.lista_midia.limpar()
        self._ferramenta_midia_anterior = nova
        self._alternar_frames(self._frames_midia, nova)
        self._atualizar_previa_corte()

    def _atualizar_previa_corte(self):
        """Mostra na prévia o arquivo selecionado (só vale para Cortar trecho)."""
        if not hasattr(self, "previa_corte"):
            return  # a lista avisa mudanças antes de a prévia ser criada
        ativo = self.ferramenta_midia.get() == CORTAR
        self.previa_corte.definir_arquivo(self.lista_midia.selecionado() if ativo else None)

    def _escolher_midias(self):
        ferramenta = self.ferramenta_midia.get()
        self._escolher_para_lista(self.lista_midia, "Escolha um ou mais arquivos", "Arquivos de mídia",
                                  extensoes_da_ferramenta_midia(ferramenta),
                                  lambda c: arquivo_compativel_midia(ferramenta, c))

    def _processar_midia(self):
        arquivos = self.lista_midia.valores
        if not arquivos:
            messagebox.showwarning("Lista vazia", "Adicione pelo menos um arquivo à lista.")
            return
        ferramenta = self.ferramenta_midia.get()
        formato, perfil = self.formato_extracao.get(), self.perfil_video.get()
        inicio, fim = self.previa_corte.inicio, self.previa_corte.fim
        if ferramenta == CORTAR:
            try:
                validar_intervalo_de_tempo(inicio, fim)
            except ErroMidia as erro:
                messagebox.showwarning("Tempo inválido", str(erro))
                return

        processador = ProcessadorMidiaEmLote(config.PASTA_MIDIA)
        operacoes = {
            EXTRAIR_AUDIO: lambda p, i: processador.extrair_audios(arquivos, formato, p, i),
            COMPRIMIR_VIDEO: lambda p, i: processador.comprimir_videos(arquivos, perfil, p, i),
            CORTAR: lambda p, i: processador.cortar_trechos(arquivos, inicio, fim, p, i),
        }
        self._rodar_lote(processador, self.lista_midia, config.PASTA_MIDIA, operacoes[ferramenta], "Processando")

    # ------------------------------------------------------------- utilitários

    def _montar_aba_utilitarios(self, abas):
        aba = ttk.Frame(abas, style="Painel.TFrame", padding=18)
        # "uniform" fixa a proporção 3:2; sem ele o Text (que pede 80 colunas) espreme a coluna da direita.
        aba.columnconfigure(0, weight=3, uniform="colunas")
        aba.columnconfigure(1, weight=2, uniform="colunas")
        aba.rowconfigure(1, weight=1)

        # --- texto (coluna da esquerda)
        ttk.Label(aba, text="Texto", style="Secao.TLabel").grid(row=0, column=0, sticky="w")
        frame_texto = ttk.Frame(aba, style="Painel.TFrame")
        frame_texto.grid(row=1, column=0, sticky="nsew", pady=(6, 0), padx=(0, 18))
        frame_texto.columnconfigure(0, weight=1)
        frame_texto.rowconfigure(0, weight=1)
        self.text_utilitario = tk.Text(frame_texto, height=10, wrap=tk.WORD, relief=tk.FLAT, font="TkTextFont",
                                       borderwidth=0, highlightthickness=1, padx=8, pady=6, undo=True)
        rolagem = ttk.Scrollbar(frame_texto, orient=tk.VERTICAL, command=self.text_utilitario.yview)
        self.text_utilitario.configure(yscrollcommand=rolagem.set)
        self.text_utilitario.grid(row=0, column=0, sticky="nsew")
        rolagem.grid(row=0, column=1, sticky="ns")
        self._textos.append(self.text_utilitario)
        self.text_utilitario.bind("<<Modified>>", self._ao_modificar_texto_utilitario)

        botoes_texto = ttk.Frame(aba, style="Painel.TFrame")
        botoes_texto.grid(row=2, column=0, sticky="ew", pady=(8, 0), padx=(0, 18))
        ttk.Button(botoes_texto, text="Remover quebras de linha", command=self._remover_quebras).pack(side=tk.LEFT)
        ttk.Button(botoes_texto, text="Copiar", command=self._copiar_texto_utilitario).pack(side=tk.LEFT, padx=6)
        ttk.Button(botoes_texto, text="Limpar",
                   command=lambda: self.text_utilitario.delete("1.0", tk.END)).pack(side=tk.LEFT)
        self.manter_paragrafos = tk.BooleanVar(value=True)
        ttk.Checkbutton(aba, text="Manter a separação entre parágrafos", variable=self.manter_paragrafos,
                        style="Painel.TCheckbutton").grid(row=3, column=0, sticky="w", pady=(6, 0))
        self.label_contagem = ttk.Label(aba, style="Dica.TLabel")
        self.label_contagem.grid(row=4, column=0, sticky="w", pady=(6, 0))
        self._atualizar_contagem()

        # --- QR Code e senha (coluna da direita)
        lateral = ttk.Frame(aba, style="Painel.TFrame")
        lateral.grid(row=0, column=1, rowspan=5, sticky="nsew")
        lateral.columnconfigure(0, weight=1)

        ttk.Label(lateral, text="QR Code", style="Secao.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(lateral, text="Cole um link ou texto:", style="Dica.TLabel").grid(row=1, column=0, sticky="w", pady=(4, 2))
        self.entry_qr = ttk.Entry(lateral)
        self.entry_qr.grid(row=2, column=0, sticky="ew")
        self.entry_qr.bind("<Return>", lambda _e: self._gerar_qrcode())
        ttk.Button(lateral, text="Gerar QR Code", command=self._gerar_qrcode).grid(row=3, column=0, sticky="w", pady=(6, 0))
        self.label_previa_qr = ttk.Label(lateral, style="Dica.TLabel")
        self.label_previa_qr.grid(row=4, column=0, sticky="w", pady=(8, 0))

        ttk.Label(lateral, text="Gerador de senha", style="Secao.TLabel").grid(row=5, column=0, sticky="w", pady=(16, 0))
        opcoes = ttk.Frame(lateral, style="Painel.TFrame")
        opcoes.grid(row=6, column=0, sticky="w", pady=(4, 0))
        ttk.Label(opcoes, text="Tamanho:", style="Dica.TLabel").grid(row=0, column=0, sticky="w")
        self.tamanho_senha = tk.StringVar(value="16")
        ttk.Spinbox(opcoes, from_=TAMANHO_MINIMO_SENHA, to=TAMANHO_MAXIMO_SENHA, textvariable=self.tamanho_senha,
                    width=5).grid(row=0, column=1, sticky="w", padx=(6, 0))
        self.grupos_senha = {}
        for posicao, (chave, rotulo) in enumerate((("minusculas", "a-z"), ("maiusculas", "A-Z"),
                                                   ("numeros", "0-9"), ("simbolos", "!@#"))):
            variavel = tk.BooleanVar(value=True)
            self.grupos_senha[chave] = variavel
            ttk.Checkbutton(opcoes, text=rotulo, variable=variavel, style="Painel.TCheckbutton") \
                .grid(row=1, column=posicao, sticky="w", padx=(0, 8), pady=(4, 0))
        linha_senha = ttk.Frame(lateral, style="Painel.TFrame")
        linha_senha.grid(row=7, column=0, sticky="ew", pady=(6, 0))
        linha_senha.columnconfigure(0, weight=1)
        self.senha_gerada = tk.StringVar()
        # Campo numa linha só para ele: a senha de 16+ caracteres precisa aparecer inteira.
        ttk.Entry(linha_senha, textvariable=self.senha_gerada, state="readonly", font="TkFixedFont") \
            .grid(row=0, column=0, columnspan=2, sticky="ew")
        ttk.Button(linha_senha, text="Gerar", command=self._gerar_senha).grid(row=1, column=0, sticky="w", pady=(6, 0))
        ttk.Button(linha_senha, text="Copiar", command=self._copiar_senha).grid(row=1, column=1, sticky="e", pady=(6, 0))
        return aba

    def _texto_utilitario(self):
        return self.text_utilitario.get("1.0", "end-1c")  # "end-1c": sem a quebra que o Text sempre acrescenta

    def _ao_modificar_texto_utilitario(self, _evento=None):
        self.text_utilitario.edit_modified(False)  # rearma o evento <<Modified>>
        self._atualizar_contagem()

    def _atualizar_contagem(self):
        e = contar_texto(self._texto_utilitario())
        self.label_contagem.configure(
            text=f"{e.caracteres} caracteres  ·  {e.caracteres_sem_espacos} sem espaços  ·  "
                 f"{e.palavras} palavras  ·  {e.linhas} linhas  ·  {e.paragrafos} parágrafos")

    def _remover_quebras(self):
        novo = remover_quebras_de_linha(self._texto_utilitario(), self.manter_paragrafos.get())
        self.text_utilitario.delete("1.0", tk.END)
        self.text_utilitario.insert("1.0", novo)

    def _copiar_para_area_de_transferencia(self, texto, aviso):
        if not texto:
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(texto)
        self.label_status.configure(text=aviso)

    def _copiar_texto_utilitario(self):
        self._copiar_para_area_de_transferencia(self._texto_utilitario(), "Texto copiado para a área de transferência.")

    def _gerar_qrcode(self):
        texto = self.entry_qr.get()
        pasta = garantir_pasta(config.PASTA_QRCODES)
        destino = caminho_sem_conflito(pasta, nome_arquivo_qrcode(texto, datetime.now()))
        try:
            gerar_qrcode(texto, destino)  # leva milissegundos: não precisa de thread
        except ErroUtilitario as erro:
            messagebox.showwarning("QR Code", str(erro))
            return
        except OSError as erro:
            messagebox.showerror("QR Code", mensagem_de_erro_amigavel(erro))
            return
        try:
            imagem = tk.PhotoImage(file=destino)
        except tk.TclError:  # PNG salvo, só a prévia falhou: avisa e segue
            self.label_status.configure(text=f"QR Code salvo: {os.path.basename(destino)} (sem prévia)")
            return
        fator = max(1, -(-imagem.width() // _LADO_PREVIA_QR))  # divisão arredondando para cima
        self._previa_qr = imagem.subsample(fator)  # a referência precisa ficar viva, senão a imagem some
        self.label_previa_qr.configure(image=self._previa_qr, text="")
        self.label_status.configure(text=f"QR Code salvo: {os.path.basename(destino)} (pasta QR Codes)")

    def _gerar_senha(self):
        try:
            tamanho = int(self.tamanho_senha.get())
            senha = gerar_senha(tamanho, **{k: v.get() for k, v in self.grupos_senha.items()})
        except ValueError:
            messagebox.showwarning("Senha", f"O tamanho deve ser um número de {TAMANHO_MINIMO_SENHA} "
                                            f"a {TAMANHO_MAXIMO_SENHA}.")
            return
        except ErroUtilitario as erro:
            messagebox.showwarning("Senha", str(erro))
            return
        self.senha_gerada.set(senha)

    def _copiar_senha(self):
        self._copiar_para_area_de_transferencia(self.senha_gerada.get(), "Senha copiada para a área de transferência.")
