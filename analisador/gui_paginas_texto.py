"""Telas "Transcrever" (com resumo) e do grupo "Utilitários": QR Code, texto e gerador de senha."""

import os
import tkinter as tk
import traceback
from datetime import datetime
from tkinter import filedialog, messagebox, ttk

from . import arrastar, config
from .gui_componentes import Info
from .lote_transcricao import TIPO_ARQUIVO, TIPO_LINK, ItemTranscricao, TranscritorEmLote
from .resumo import MODO_CLAUDE, MODO_LOCAL, ErroResumo, Resumidor, ResumoCancelado, chave_do_ambiente
from .transcricao_youtube import ORIGEM_LEGENDA
from .transcriber import (
    MOTOR_GOOGLE,
    MOTORES_TRANSCRICAO,
    TAMANHO_APROXIMADO_WHISPER,
    InstaladorWhisper,
    TranscricaoCancelada,
    WhisperIndisponivel,
    whisper_instalado,
)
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

_LADO_PREVIA_QR = 200  # px: a prévia do QR Code na tela (o PNG salvo tem o tamanho real)


class PaginasTextoMixin:
    """Monta e controla a transcrição e os utilitários."""

    def _paginas_transcricao(self):
        return [("transcrever", "Transcrever", self._montar_transcrever)]

    def _paginas_utilitarios(self):
        return [
            ("qrcode", "QR Code", self._montar_qrcode),
            ("texto", "Contar e limpar texto", self._montar_texto),
            ("senha", "Gerador de senha", self._montar_senha),
        ]

    # ------------------------------------------------------------ transcrever

    def _montar_transcrever(self):
        pg = self._nova_pagina(
            "transcrever", "Transcrever para texto", "Transforme a fala de vídeos do YouTube ou de áudios em texto.",
            "Adicione links do YouTube e/ou arquivos de áudio do computador (MP3, MP4, M4A, WAV, OGG, WEBM), "
            "misturados se quiser. Cada transcrição vira um arquivo .txt e aparece em Resultado.",
            pasta=config.PASTA_TRANSCRICOES)
        c = pg.corpo
        c.rowconfigure(1, weight=1)
        c.rowconfigure(5, weight=2)

        linha = ttk.Frame(c, style="Painel.TFrame")
        linha.grid(row=0, column=0, sticky="ew")
        linha.columnconfigure(0, weight=1)
        self.entry_transcrever = ttk.Entry(linha)
        self.entry_transcrever.grid(row=0, column=0, sticky="ew")
        self.entry_transcrever.bind("<Return>", lambda _e: self._adicionar_links_transcrever())
        self._botao(linha, "Colar", lambda: self._colar_e_adicionar(
            self.entry_transcrever, self._adicionar_links_transcrever)).grid(row=0, column=1, padx=(8, 0))
        self._botao(linha, "Adicionar link", self._adicionar_links_transcrever).grid(row=0, column=2, padx=(8, 0))
        self._botao(linha, "Escolher áudios...", self._escolher_audios).grid(row=0, column=3, padx=(8, 0))

        self.lista_transcrever = self._nova_lista(
            c, "item", 4, vazio="Cole um link do YouTube acima ou clique em Escolher áudios.")
        self.lista_transcrever.grid(row=1, column=0, sticky="nsew", pady=(12, 0))
        self._permitir_soltar([self.lista_transcrever.listbox, self.lista_transcrever.label_vazio,
                               self.entry_transcrever], self._soltar_transcrever,
                              destaque=self.lista_transcrever.listbox, textos=True)
        self._avisar_que_pode_arrastar(self.lista_transcrever, "áudios ou links")

        opcoes = ttk.Frame(c, style="Painel.TFrame")
        opcoes.grid(row=2, column=0, sticky="w", pady=(16, 0))
        self.usar_legendas = tk.BooleanVar(value=True)
        legenda = ttk.Frame(opcoes, style="Painel.TFrame")
        legenda.grid(row=0, column=0, columnspan=2, sticky="w")
        ttk.Checkbutton(legenda, text="Usar a legenda do YouTube quando houver", variable=self.usar_legendas,
                        style="Painel.TCheckbutton").pack(side=tk.LEFT)
        Info(legenda, "Muito mais rápido: o texto vem pronto do YouTube, sem ouvir o áudio. Legendas "
                      "automáticas costumam vir sem pontuação. Desmarque para sempre transcrever pelo áudio.") \
            .pack(side=tk.LEFT, padx=(6, 0))
        self._rotulo(opcoes, "Reconhecimento de voz",
                     "Usado em arquivos de áudio e em vídeos sem legenda.\n\n"
                     "Google: precisa de internet; trechos com muito ruído podem se perder.\n"
                     "Whisper: roda no próprio computador, sem internet, e já pontua o texto. "
                     "Tiny é mais rápido; Base é mais preciso. Na primeira vez que for escolhido, o programa "
                     "oferece baixar o complemento (faster-whisper); na primeira transcrição baixa "
                     "também o modelo (75 a 145 MB).", estilo="TLabel") \
            .grid(row=1, column=0, sticky="w", pady=(10, 0))
        self.motor_transcricao = tk.StringVar(value=MOTORES_TRANSCRICAO[MOTOR_GOOGLE])
        combo_motor = ttk.Combobox(opcoes, textvariable=self.motor_transcricao,
                                   values=list(MOTORES_TRANSCRICAO.values()), state="readonly", width=38)
        combo_motor.grid(row=1, column=1, sticky="w", padx=(10, 0), pady=(10, 0))
        combo_motor.bind("<<ComboboxSelected>>", lambda _e: self._oferecer_whisper())

        cabecalho = ttk.Frame(c, style="Painel.TFrame")
        cabecalho.grid(row=3, column=0, sticky="ew", pady=(20, 6))
        self._rotulo(cabecalho, "Resultado").pack(side=tk.LEFT)
        ttk.Button(cabecalho, text="Copiar", style="Pequeno.TButton",
                   command=lambda: self._copiar(self.text_resultado.get("1.0", "end-1c").strip(),
                                                "Texto copiado.")).pack(side=tk.RIGHT)
        self._botao(cabecalho, "Resumir...", self._abrir_resumo).pack(side=tk.RIGHT, padx=(0, 6))
        self.botao_resumir_cab = self._botoes_acao[-1]
        self.botao_resumir_cab.configure(style="Pequeno.TButton")

        self.painel_resumo = self._montar_painel_resumo(c)
        self.painel_resumo.grid(row=4, column=0, sticky="ew", pady=(0, 8))
        self.painel_resumo.grid_remove()

        frame_texto, self.text_resultado = self._caixa_de_texto(c, altura=6)
        frame_texto.grid(row=5, column=0, sticky="nsew")
        self._acao(pg, "Transcrever", self._transcrever)

    def _montar_painel_resumo(self, pai):
        """Opções do resumo, abertas na própria tela (sem janela extra)."""
        painel = ttk.Frame(pai, style="Painel.TFrame")
        self.modo_resumo = tk.StringVar(value=MODO_CLAUDE if chave_do_ambiente() else MODO_LOCAL)
        linha = ttk.Frame(painel, style="Painel.TFrame")
        linha.grid(row=0, column=0, sticky="w")
        ttk.Radiobutton(linha, text="No computador", value=MODO_LOCAL, variable=self.modo_resumo,
                        style="Painel.TRadiobutton").pack(side=tk.LEFT)
        Info(linha, "Sem internet e sem custo: escolhe as frases mais importantes do próprio texto "
                    "(não reescreve nada).").pack(side=tk.LEFT, padx=(4, 22))
        ttk.Radiobutton(linha, text="Com IA (Claude)", value=MODO_CLAUDE, variable=self.modo_resumo,
                        style="Painel.TRadiobutton").pack(side=tk.LEFT)
        Info(linha, "Resumo escrito pelo Claude, da Anthropic: parágrafo com a ideia geral e tópicos com os "
                    "pontos principais. Usa a SUA chave de API (o uso é cobrado na sua conta Anthropic) e "
                    "precisa de internet e do pacote opcional anthropic.\n\nA chave não é salva; se existir a "
                    "variável de ambiente ANTHROPIC_API_KEY, o campo já vem preenchido.").pack(side=tk.LEFT, padx=(4, 0))
        chave = ttk.Frame(painel, style="Painel.TFrame")
        chave.grid(row=1, column=0, sticky="w", pady=(8, 0))
        ttk.Label(chave, text="Chave de API:", style="Suave.TLabel").pack(side=tk.LEFT)
        self.entry_chave = ttk.Entry(chave, width=40, show="•")
        self.entry_chave.insert(0, chave_do_ambiente())
        self.entry_chave.pack(side=tk.LEFT, padx=(8, 0))
        self.entry_chave.bind("<Key>", lambda _e: self.modo_resumo.set(MODO_CLAUDE))
        self._botao(chave, "Resumir agora", self._pedir_resumo).pack(side=tk.LEFT, padx=(10, 0))
        ttk.Button(chave, text="Fechar", style="Pequeno.TButton",
                   command=lambda: self.painel_resumo.grid_remove()).pack(side=tk.LEFT, padx=(6, 0))
        return painel

    def _abrir_resumo(self):
        if self.painel_resumo.winfo_ismapped():
            self.painel_resumo.grid_remove()
        else:
            self.painel_resumo.grid()

    def _adicionar_links_transcrever(self):
        if self.lista_transcrever.bloqueada:
            return
        for url in self._ler_links(self.entry_transcrever):
            item = ItemTranscricao(TIPO_LINK, url)
            self.lista_transcrever.adicionar(item, item.rotulo)

    def _escolher_audios(self):
        arquivos = filedialog.askopenfilenames(
            title="Escolha um ou mais arquivos de áudio",
            filetypes=[("Arquivos de áudio", " ".join(config.EXTENSOES_AUDIO)), ("Todos os arquivos", "*.*")])
        self._adicionar_audios(arquivos)

    def _adicionar_audios(self, caminhos):
        def item(caminho):
            valor = ItemTranscricao(TIPO_ARQUIVO, caminho)
            return valor, valor.rotulo
        self._adicionar_arquivos(self.lista_transcrever, caminhos, config.EXTENSOES_AUDIO, item)

    def _soltar_transcrever(self, itens):
        """Arrastar para a transcrição: links vão como link, arquivos como áudio."""
        links, caminhos = arrastar.separar_links(itens)
        if links:
            self._soltar_links(self.entry_transcrever, links, self._adicionar_links_transcrever)
        if caminhos:
            self._adicionar_audios(caminhos)

    def _motor_escolhido(self):
        """Chave do motor de transcrição a partir do texto mostrado no Combobox."""
        rotulo = self.motor_transcricao.get()
        return next((chave for chave, texto in MOTORES_TRANSCRICAO.items() if texto == rotulo), MOTOR_GOOGLE)

    def _oferecer_whisper(self):
        """Se o Whisper foi escolhido e falta o complemento, pergunta se pode instalar e instala.

        Quem não quiser instalar volta para o Google, para a tela não ficar numa opção que não funciona.
        """
        if self._motor_escolhido() == MOTOR_GOOGLE or whisper_instalado() or "transcrever" in self._tarefas:
            return
        quer = messagebox.askyesno(
            "Baixar o Whisper?",
            "Para transcrever sem internet, o programa precisa baixar o complemento Whisper "
            f"({TAMANHO_APROXIMADO_WHISPER}). Isso é feito uma vez só.\n\n"
            "Deseja instalar agora?")
        if not quer:
            self.motor_transcricao.set(MOTORES_TRANSCRICAO[MOTOR_GOOGLE])
            return
        instalador = InstaladorWhisper()

        def trabalho():
            try:
                instalador.instalar()
            except TranscricaoCancelada:
                self._na_ui(self.motor_transcricao.set, MOTORES_TRANSCRICAO[MOTOR_GOOGLE])
                self._na_ui(messagebox.showinfo, "Cancelado", "A instalação do Whisper foi cancelada.")
                return
            except WhisperIndisponivel as erro:
                self._na_ui(self.motor_transcricao.set, MOTORES_TRANSCRICAO[MOTOR_GOOGLE])
                self._na_ui(messagebox.showerror, "Não foi possível instalar", str(erro))
                return
            self._na_ui(messagebox.showinfo, "Whisper instalado",
                        "Pronto! O Whisper foi instalado. Agora é só clicar em Transcrever.\n\n"
                        "Na primeira transcrição o modelo de voz ainda é baixado da internet; "
                        "depois funciona sem internet.")

        self._iniciar_tarefa(instalador, trabalho, chave="transcrever", indeterminado=True)
        if "transcrever" in self._tarefas:
            self._paginas["transcrever"].status.configure(text="Instalando o Whisper...")

    def _transcrever(self):
        itens = self.lista_transcrever.valores
        if not itens:
            messagebox.showwarning("Lista vazia",
                                   "Adicione pelo menos um link ou arquivo de áudio à lista antes de transcrever.")
            return
        usar_legendas = self.usar_legendas.get()  # lido aqui: variáveis Tk só na thread principal
        motor = self._motor_escolhido()
        if motor != MOTOR_GOOGLE and not whisper_instalado():
            self._oferecer_whisper()
            return
        lote = TranscritorEmLote(config.PASTA_TRANSCRICOES, motor=motor)
        ao_iniciar_item, ao_status, ao_progredir = self._progresso_em_lote()

        def trabalho():
            try:
                sucessos, falhas = lote.transcrever(itens, usar_legendas, ao_progredir, ao_status, ao_iniciar_item)
                self._na_ui(self._concluir_transcricao, sucessos, falhas)
            except TranscricaoCancelada:
                self._na_ui(messagebox.showinfo, "Cancelado", "A transcrição foi cancelada.")

        self.text_resultado.delete("1.0", tk.END)
        self._iniciar_tarefa(lote, trabalho)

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

    # ------------------------------------------------------------------ resumo

    def _pedir_resumo(self):
        texto = self.text_resultado.get("1.0", tk.END).strip()
        if not texto:
            messagebox.showwarning("Nada para resumir", "Transcreva algo (ou cole um texto em Resultado) antes de resumir.")
            return
        modo, chave = self.modo_resumo.get(), self.entry_chave.get().strip()
        if modo == MODO_CLAUDE and not chave:
            messagebox.showwarning("Chave de API", "Informe a sua chave de API da Anthropic, ou escolha "
                                                   "resumir no computador.")
            return
        resumidor = Resumidor(modo, chave)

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

        # Resumo e transcrição são da mesma tela: um de cada vez nela (as outras ferramentas seguem livres).
        self._iniciar_tarefa(resumidor, trabalho, chave="transcrever", indeterminado=True)
        if "transcrever" in self._tarefas:
            self._paginas["transcrever"].status.configure(text="Resumindo o texto...")

    def _concluir_resumo(self, resumo):
        self.painel_resumo.grid_remove()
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

    # ----------------------------------------------------------------- QR Code

    def _montar_qrcode(self):
        pg = self._nova_pagina("qrcode", "QR Code", "Crie um QR Code para um link ou texto.",
                               "Gera uma imagem PNG que qualquer câmera de celular lê. Serve para links, "
                               "senhas de Wi-Fi, contatos ou qualquer texto curto (até cerca de 2000 letras).",
                               pasta=config.PASTA_QRCODES)
        c = pg.corpo
        self._rotulo(c, "Link ou texto").grid(row=0, column=0, sticky="w", pady=(0, 6))
        self.entry_qr = ttk.Entry(c, width=60)
        self.entry_qr.grid(row=1, column=0, sticky="w")
        self.entry_qr.bind("<Return>", lambda _e: self._gerar_qrcode())
        self._permitir_soltar([self.entry_qr], lambda _itens, original: (
            self.entry_qr.delete(0, tk.END), self.entry_qr.insert(0, original.strip())),
            textos=True, com_original=True)
        self.label_previa_qr = ttk.Label(c, style="Suave.TLabel",
                                         text="A prévia do QR Code aparece aqui depois de gerar.")
        self.label_previa_qr.grid(row=2, column=0, sticky="w", pady=(20, 0))
        self._acao(pg, "Gerar QR Code", self._gerar_qrcode)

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
            imagem = tk.PhotoImage(master=self.root, file=destino)
        except tk.TclError:  # PNG salvo, só a prévia falhou: avisa e segue
            self.label_status.configure(text=f"QR Code salvo: {os.path.basename(destino)} (sem prévia)")
            return
        fator = max(1, -(-imagem.width() // _LADO_PREVIA_QR))  # divisão arredondando para cima
        self._previa_qr = imagem.subsample(fator)  # a referência precisa ficar viva, senão a imagem some
        self.label_previa_qr.configure(image=self._previa_qr, text="")
        self.label_status.configure(text=f"QR Code salvo: {os.path.basename(destino)}")

    # ------------------------------------------------------------------- texto

    def _montar_texto(self):
        pg = self._nova_pagina("texto", "Contar e limpar texto",
                               "Conte palavras e caracteres, ou junte linhas quebradas.",
                               "Cole qualquer texto ou arraste um arquivo de texto (.txt) para a caixa. "
                               "A contagem atualiza enquanto você digita.\n\n"
                               "Remover quebras de linha: junta linhas cortadas (comum em texto copiado de PDF) "
                               "e palavras hifenizadas no fim da linha.")
        c = pg.corpo
        c.rowconfigure(0, weight=1)
        frame, self.text_utilitario = self._caixa_de_texto(c, altura=12, undo=True)
        frame.grid(row=0, column=0, sticky="nsew")
        self.text_utilitario.bind("<<Modified>>", self._ao_modificar_texto_utilitario)
        self._permitir_soltar([self.text_utilitario], self._soltar_no_texto, destaque=self.text_utilitario,
                              textos=True, com_original=True)
        self.label_contagem = ttk.Label(c, style="Suave.TLabel")
        self.label_contagem.grid(row=1, column=0, sticky="w", pady=(8, 0))
        opcoes = ttk.Frame(c, style="Painel.TFrame")
        opcoes.grid(row=2, column=0, sticky="w", pady=(14, 0))
        self.manter_paragrafos = tk.BooleanVar(value=True)
        ttk.Checkbutton(opcoes, text="Manter a separação entre parágrafos", variable=self.manter_paragrafos,
                        style="Painel.TCheckbutton").pack(side=tk.LEFT)
        Info(opcoes, "Marcado: linhas em branco continuam separando os parágrafos.\n"
                     "Desmarcado: o texto inteiro vira um parágrafo só.").pack(side=tk.LEFT, padx=(6, 0))
        self._atualizar_contagem()
        ttk.Button(pg.barra, text="Limpar", command=lambda: self.text_utilitario.delete("1.0", tk.END)) \
            .pack(side=tk.LEFT)
        ttk.Button(pg.barra, text="Copiar", command=lambda: self._copiar(
            self._texto_utilitario(), "Texto copiado.")).pack(side=tk.LEFT, padx=(8, 0))
        self._acao(pg, "Remover quebras de linha", self._remover_quebras)

    def _soltar_no_texto(self, itens, original):
        """Arquivo .txt/.md/.csv solto: carrega o conteúdo; texto solto: insere onde está o cursor."""
        arquivos = [i for i in itens if os.path.isfile(i)]
        if not arquivos or len(arquivos) != len(itens):
            self.text_utilitario.insert(tk.INSERT, original)
            return
        textos, ignorados = arrastar.filtrar_por_extensao(arquivos, ("*.txt", "*.md", "*.csv", "*.srt", "*.log"))
        if ignorados:
            messagebox.showwarning("Arquivo ignorado", "Aqui só dá para abrir arquivos de texto "
                                   "(.txt, .md, .csv, .srt, .log).")
        partes = []
        for caminho in textos:
            try:
                with open(caminho, encoding="utf-8", errors="replace") as arquivo:
                    partes.append(arquivo.read())
            except OSError as erro:
                messagebox.showerror("Arquivo", mensagem_de_erro_amigavel(erro))
        if partes:
            self.text_utilitario.delete("1.0", tk.END)
            self.text_utilitario.insert("1.0", "\n\n".join(partes))

    def _texto_utilitario(self):
        return self.text_utilitario.get("1.0", "end-1c")  # "end-1c": sem a quebra que o Text sempre acrescenta

    def _ao_modificar_texto_utilitario(self, _evento=None):
        self.text_utilitario.edit_modified(False)  # rearma o evento <<Modified>>
        self._atualizar_contagem()

    def _atualizar_contagem(self):
        e = contar_texto(self._texto_utilitario())
        self.label_contagem.configure(
            text=f"{e.palavras} palavras  ·  {e.caracteres} caracteres ({e.caracteres_sem_espacos} sem espaços)  ·  "
                 f"{e.linhas} linhas  ·  {e.paragrafos} parágrafos")

    def _remover_quebras(self):
        novo = remover_quebras_de_linha(self._texto_utilitario(), self.manter_paragrafos.get())
        self.text_utilitario.delete("1.0", tk.END)
        self.text_utilitario.insert("1.0", novo)

    def _copiar(self, texto, aviso):
        if not texto:
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(texto)
        self.label_status.configure(text=aviso)

    # ------------------------------------------------------------------- senha

    def _montar_senha(self):
        pg = self._nova_pagina("senha", "Gerador de senha", "Crie senhas fortes e aleatórias.",
                               "Usa o gerador criptográfico do sistema (o mesmo tipo usado por gerenciadores "
                               "de senha). Sempre inclui pelo menos um caractere de cada tipo marcado. "
                               "Nada é salvo nem enviado.")
        c = pg.corpo
        self._rotulo(c, "Tamanho", "De 4 a 128 caracteres. 16 ou mais é o recomendado hoje.") \
            .grid(row=0, column=0, sticky="w", pady=(0, 6))
        self.tamanho_senha = tk.StringVar(value="16")
        ttk.Spinbox(c, from_=TAMANHO_MINIMO_SENHA, to=TAMANHO_MAXIMO_SENHA, textvariable=self.tamanho_senha,
                    width=6).grid(row=1, column=0, sticky="w")
        self._rotulo(c, "Usar").grid(row=2, column=0, sticky="w", pady=(16, 6))
        grupos = ttk.Frame(c, style="Painel.TFrame")
        grupos.grid(row=3, column=0, sticky="w")
        self.grupos_senha = {}
        for chave, rotulo in (("minusculas", "Letras minúsculas"), ("maiusculas", "Letras maiúsculas"),
                              ("numeros", "Números"), ("simbolos", "Símbolos (!@#...)")):
            variavel = tk.BooleanVar(value=True)
            self.grupos_senha[chave] = variavel
            ttk.Checkbutton(grupos, text=rotulo, variable=variavel, style="Painel.TCheckbutton") \
                .pack(side=tk.LEFT, padx=(0, 18))
        self._rotulo(c, "Senha gerada").grid(row=4, column=0, sticky="w", pady=(20, 6))
        linha = ttk.Frame(c, style="Painel.TFrame")
        linha.grid(row=5, column=0, sticky="w")
        self.senha_gerada = tk.StringVar()
        ttk.Entry(linha, textvariable=self.senha_gerada, state="readonly", font="TkFixedFont", width=44) \
            .pack(side=tk.LEFT)
        ttk.Button(linha, text="Copiar", command=lambda: self._copiar(
            self.senha_gerada.get(), "Senha copiada.")).pack(side=tk.LEFT, padx=(8, 0))
        self._acao(pg, "Gerar senha", self._gerar_senha)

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
