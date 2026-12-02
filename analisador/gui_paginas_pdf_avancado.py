"""Telas da fase 1 de documentos: OCR, comparar, extrair imagens, PDF para texto, organizar páginas,
propriedades (metadados) e Office para PDF.

A lógica fica em ``ferramentas_pdf_avancadas.py``, ``ocr.py`` e ``office.py``; aqui só a tela.
"""

import base64
import os
import shutil
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from . import arrastar, config
from .downloader import mover_sem_sobrescrever, pasta_temporaria
from .ferramentas_pdf import ConversaoCancelada, ErroDocumento
from .ferramentas_pdf_avancadas import (
    CAMPOS_EDITAVEIS,
    comparar_pdfs,
    extrair_imagens,
    gravar_metadados,
    ler_metadados,
    miniatura_da_pagina,
    organizar_paginas,
    pdf_para_texto,
    relatorio_diferencas,
    resumo_das_paginas,
)
from .gui_componentes import Info
from .lote import ProcessadorEmLote
from .ocr import EXTENSOES_OCR, IDIOMAS, SAIDA_PDF, SAIDA_TEXTO, ocr_arquivo
from .office import EXTENSOES_OFFICE, URL_LIBREOFFICE, converter_para_pdf, encontrar_libreoffice
from .utils import abrir_pasta, formatar_tamanho, mensagem_de_erro_amigavel

_PDF = ("*.pdf",)
_LARGURA_MINIATURA = 140  # cabe ao lado da lista sem cortar os botões dela


class _Cancelavel:
    """Tarefa simples (uma operação só) com o contrato de cancelamento das outras."""

    def __init__(self):
        self._evento = threading.Event()

    def cancelar(self):
        """Pede para parar no próximo ponto de verificação."""
        self._evento.set()

    def verificar(self):
        """Levanta ``ConversaoCancelada`` se pediram para parar."""
        if self._evento.is_set():
            raise ConversaoCancelada()


def _nome(caminho):
    return os.path.splitext(os.path.basename(caminho))[0]


class PaginasPdfAvancadoMixin:
    """Monta e controla as telas novas de PDF e de conversão de documentos."""

    # ------------------------------------------------------------- molde de lote

    def _tela_lote_documentos(self, chave, titulo, resumo, ajuda, extensoes, tipo, vazio, nome_item="arquivo"):
        """Tela padrão de "lista de arquivos + opções + botão". Retorna (pagina, lista, quadro de opções)."""
        pg = self._nova_pagina(chave, titulo, resumo, ajuda, pasta=config.PASTA_CONVERTIDOS)
        c = pg.corpo
        c.rowconfigure(1, weight=1)
        lista = self._nova_lista(c, nome_item, 7, vazio=vazio)
        lista.grid(row=1, column=0, sticky="nsew", pady=(12, 0))
        self._soltar_na_lista(lista, extensoes)
        self._botao(c, "Escolher arquivos...", lambda: self._escolher_para_lista(
            lista, "Escolha um ou mais arquivos", tipo, extensoes)).grid(row=0, column=0, sticky="w")
        opcoes = ttk.Frame(c, style="Painel.TFrame")
        opcoes.grid(row=2, column=0, sticky="ew", pady=(18, 0))
        return pg, lista, opcoes

    def _rodar_lote_documentos(self, lista, funcao, verbo):
        """Roda ``funcao(origem, temp, progredir, verificar) -> (gerado|None, detalhe, aviso)`` na lista."""
        arquivos = lista.valores
        if not arquivos:
            messagebox.showwarning("Lista vazia", "Adicione pelo menos um arquivo à lista.")
            return
        processador = ProcessadorEmLote(config.PASTA_CONVERTIDOS)
        self._rodar_lote(processador, lista, config.PASTA_CONVERTIDOS,
                         lambda progredir, iniciar: processador.processar(arquivos, funcao, progredir, iniciar),
                         verbo)

    def _paginas_converter_documentos(self):
        return [
            ("office_pdf", "Office para PDF", self._montar_office_pdf),
            ("pdf_word", "PDF para Word", self._montar_pdf_word),
            ("pdf_texto", "PDF para texto", self._montar_pdf_texto),
            ("pdf_jpg", "PDF para imagens", self._montar_pdf_jpg),
            ("imagens_pdf", "Imagens para PDF", self._montar_imagens_pdf),
            ("extrair_imagens", "Extrair imagens do PDF", self._montar_extrair_imagens),
            ("ocr", "Ler texto de escaneados", self._montar_ocr),
        ]

    # ------------------------------------------------------------ Office para PDF

    def _montar_office_pdf(self):
        pg, self.lista_office, _ = self._tela_lote_documentos(
            "office_pdf", "Office para PDF", "Transforme documentos do Word, Excel e PowerPoint em PDF.",
            "Aceita DOCX, DOC, ODT, RTF, TXT (texto), XLSX, XLS, ODS, CSV (planilhas), PPTX, PPT e ODP "
            "(apresentações). O PDF sai com o mesmo nome do documento.\n\nUsa o LibreOffice, gratuito, "
            "que precisa estar instalado no computador. Funciona mesmo com o LibreOffice aberto.",
            EXTENSOES_OFFICE, "Documentos do Office", "Clique em Escolher arquivos para adicionar documentos.",
            nome_item="documento")
        self._acao(pg, "Converter para PDF", self._converter_office)

    def _converter_office(self):
        if not encontrar_libreoffice():
            messagebox.showwarning(
                "LibreOffice não encontrado",
                "Para converter documentos do Office é preciso o LibreOffice, que é gratuito.\n\n"
                f"Baixe e instale em:\n{URL_LIBREOFFICE}\n\nDepois é só clicar em Converter para PDF de novo.")
            return

        def funcao(origem, temp, progredir, verificar):
            return converter_para_pdf(origem, temp, progredir, verificar), "", ""

        self._rodar_lote_documentos(self.lista_office, funcao, "Convertendo")

    # ------------------------------------------------------------- PDF para texto

    def _montar_pdf_texto(self):
        pg, self.lista_pdf_texto, opcoes = self._tela_lote_documentos(
            "pdf_texto", "PDF para texto", "Copie todo o texto de um PDF para um arquivo .txt.",
            "O texto sai na ordem de leitura (colunas e blocos na ordem certa), num arquivo .txt com o nome "
            "do PDF.\n\nPDF escaneado (foto de papel) não tem texto: use Ler texto de escaneados.",
            _PDF, "Arquivos PDF", "Clique em Escolher arquivos para adicionar PDFs.")
        self.separar_paginas = tk.BooleanVar(value=True)
        linha = ttk.Frame(opcoes, style="Painel.TFrame")
        linha.grid(row=0, column=0, sticky="w")
        ttk.Checkbutton(linha, text="Marcar onde começa cada página", variable=self.separar_paginas,
                        style="Painel.TCheckbutton").pack(side=tk.LEFT)
        Info(linha, "Escreve \"===== Página 3 =====\" antes do texto de cada página, para achar de onde veio "
                    "cada trecho. Desmarque para um texto corrido.").pack(side=tk.LEFT, padx=(6, 0))
        self._acao(pg, "Extrair texto", self._extrair_texto)

    def _extrair_texto(self):
        separar = self.separar_paginas.get()  # lido aqui: variáveis Tk só na thread principal

        def funcao(origem, temp, progredir, verificar):
            destino = os.path.join(temp, f"{_nome(origem)}.txt")
            sem_texto = pdf_para_texto(origem, destino, separar, progredir, verificar)
            aviso = (f"{sem_texto} página(s) sem texto, parecem escaneadas: use Ler texto de escaneados"
                     if sem_texto else "")
            return destino, "", aviso

        self._rodar_lote_documentos(self.lista_pdf_texto, funcao, "Extraindo")

    # ---------------------------------------------------------- extrair imagens

    def _montar_extrair_imagens(self):
        pg, self.lista_extrair_imagens, opcoes = self._tela_lote_documentos(
            "extrair_imagens", "Extrair imagens do PDF", "Salve as fotos e figuras que estão dentro de um PDF.",
            "As imagens saem no formato original (JPG, PNG...) e na qualidade original, numa pasta com o nome "
            "do PDF. Imagens repetidas (ex.: um logotipo em todas as páginas) são salvas uma vez só.\n\n"
            "Para transformar páginas inteiras em imagem, use PDF para imagens.",
            _PDF, "Arquivos PDF", "Clique em Escolher arquivos para adicionar PDFs.")
        self.ignorar_pequenas = tk.BooleanVar(value=True)
        linha = ttk.Frame(opcoes, style="Painel.TFrame")
        linha.grid(row=0, column=0, sticky="w")
        ttk.Checkbutton(linha, text="Ignorar imagens pequenas", variable=self.ignorar_pequenas,
                        style="Painel.TCheckbutton").pack(side=tk.LEFT)
        Info(linha, "Pula imagens com menos de 64 pixels de lado: costumam ser ícones, marcadores e "
                    "enfeites, não as fotos que interessam.").pack(side=tk.LEFT, padx=(6, 0))
        self._acao(pg, "Extrair imagens", self._extrair_imagens_pdf)

    def _extrair_imagens_pdf(self):
        ignorar = self.ignorar_pequenas.get()

        def funcao(origem, temp, progredir, verificar):
            pasta = os.path.join(temp, f"{_nome(origem)} (imagens)")
            salvas = extrair_imagens(origem, pasta, ignorar, progredir, verificar)
            if not salvas:
                shutil.rmtree(pasta, ignore_errors=True)
                return None, "", "nenhuma imagem encontrada neste PDF"
            return pasta, f"{len(salvas)} imagem(ns)", ""

        self._rodar_lote_documentos(self.lista_extrair_imagens, funcao, "Extraindo")

    # ---------------------------------------------------------------------- OCR

    def _montar_ocr(self):
        pg, self.lista_ocr, opcoes = self._tela_lote_documentos(
            "ocr", "Ler texto de escaneados", "Reconheça o texto de PDFs escaneados e de fotos de documentos.",
            "OCR (reconhecimento de texto): transforma a imagem das letras em texto de verdade, que dá para "
            "buscar, copiar e editar. Aceita PDF e imagens (JPG, PNG, TIFF, BMP, WEBP).\n\nEm PDFs, só as "
            "páginas sem texto passam pelo OCR. Funciona sem internet, exceto na primeira vez de cada idioma, "
            "quando o programa baixa o arquivo do idioma (cerca de 2 MB). Fotos tortas, borradas ou com "
            "pouca luz reconhecem pior.", EXTENSOES_OCR, "PDFs e imagens",
            "Clique em Escolher arquivos para adicionar PDFs escaneados ou fotos de documentos.")
        self.idioma_ocr = tk.StringVar(value=IDIOMAS["por"])
        self.saida_ocr = tk.StringVar(value=SAIDA_PDF)
        self._rotulo(opcoes, "Idioma do texto",
                     "Escolha o idioma em que o documento está escrito: o reconhecimento fica bem melhor. "
                     "Documento com os dois idiomas: Português + Inglês.").grid(row=0, column=0, sticky="w", pady=(0, 6))
        ttk.Combobox(opcoes, textvariable=self.idioma_ocr, values=list(IDIOMAS.values()), state="readonly",
                     width=24).grid(row=1, column=0, sticky="w")
        self._rotulo(opcoes, "Resultado",
                     "PDF pesquisável: o mesmo documento, com o texto reconhecido \"por baixo\" da imagem; dá "
                     "para buscar (Ctrl+F) e copiar.\nTexto: só o texto, num arquivo .txt.") \
            .grid(row=0, column=1, sticky="w", padx=(36, 0), pady=(0, 6))
        linha = ttk.Frame(opcoes, style="Painel.TFrame")
        linha.grid(row=1, column=1, sticky="w", padx=(36, 0))
        for valor, texto in ((SAIDA_PDF, "PDF pesquisável"), (SAIDA_TEXTO, "Texto (.txt)")):
            ttk.Radiobutton(linha, text=texto, value=valor, variable=self.saida_ocr,
                            style="Painel.TRadiobutton").pack(side=tk.LEFT, padx=(0, 18))
        self._acao(pg, "Reconhecer texto", self._reconhecer_texto)

    def _reconhecer_texto(self):
        idioma = next(c for c, nome in IDIOMAS.items() if nome == self.idioma_ocr.get())
        saida = self.saida_ocr.get()

        def funcao(origem, temp, progredir, verificar):
            sufixo = " (pesquisável).pdf" if saida == SAIDA_PDF else ".txt"
            destino = os.path.join(temp, f"{_nome(origem)}{sufixo}")
            paginas = ocr_arquivo(origem, destino, saida, idioma, ao_progredir=progredir,
                                  verificar_cancelamento=verificar)
            if paginas == 0 and origem.lower().endswith(".pdf"):
                return destino, "", "o PDF já tinha texto: nenhuma página precisou de OCR"
            return destino, f"{paginas} página(s) reconhecida(s)", ""

        self._rodar_lote_documentos(self.lista_ocr, funcao, "Reconhecendo")

    # ------------------------------------------------------- escolher um só PDF

    def _campo_de_pdf(self, pai, linha, rotulo, ao_escolher=None):
        """Linha "Rótulo [caminho] [Escolher...]" que também aceita um PDF arrastado. Retorna a StringVar."""
        variavel = tk.StringVar()
        ttk.Label(pai, text=rotulo, style="Secao.TLabel").grid(row=linha, column=0, sticky="w", pady=(0, 6))
        campo = ttk.Frame(pai, style="Painel.TFrame")
        campo.grid(row=linha + 1, column=0, sticky="ew", pady=(0, 14))
        campo.columnconfigure(0, weight=1)
        entrada = ttk.Entry(campo, textvariable=variavel, state="readonly")
        entrada.grid(row=0, column=0, sticky="ew")

        def definir(caminho):
            variavel.set(caminho)
            entrada.xview_moveto(1.0)  # mostra o fim do caminho: o nome do arquivo é o que importa
            if ao_escolher:
                ao_escolher(caminho)

        def escolher():
            caminho = filedialog.askopenfilename(title=rotulo, filetypes=[("Arquivos PDF", "*.pdf")])
            if caminho:
                definir(caminho)

        self._botao(campo, "Escolher...", escolher).grid(row=0, column=1, padx=(8, 0))

        def soltar(itens):
            pdfs, _ = arrastar.filtrar_por_extensao(arrastar.separar_links(itens)[1], _PDF)
            if pdfs:
                definir(pdfs[0])
            elif itens:
                messagebox.showwarning("Arquivo ignorado", "Aqui só dá para usar um arquivo PDF.")
        self._permitir_soltar([entrada], soltar)
        return variavel

    # ---------------------------------------------------------------- comparar

    def _montar_comparar(self):
        pg = self._nova_pagina(
            "comparar", "Comparar PDFs", "Veja o que mudou entre duas versões de um documento.",
            "Compara o TEXTO das duas versões e gera cópias marcadas: no original, o que saiu fica em "
            "vermelho; na versão nova, o que entrou fica em verde. Também gera um relatório (.txt) com cada "
            "trecho alterado e a página.\n\nUm parágrafo que só mudou de página não conta como diferença. "
            "Imagens e formatação (negrito, cores) não são comparadas. PDF escaneado precisa passar antes "
            "por Ler texto de escaneados.", pasta=config.PASTA_CONVERTIDOS)
        c = pg.corpo
        c.rowconfigure(5, weight=1)
        self.pdf_original = self._campo_de_pdf(c, 0, "Versão original (antiga)")
        self.pdf_novo = self._campo_de_pdf(c, 2, "Versão nova")
        ttk.Label(c, text="Diferenças encontradas", style="Secao.TLabel").grid(row=4, column=0, sticky="w",
                                                                              pady=(4, 6))
        frame, self.texto_diferencas = self._caixa_de_texto(c, altura=8)
        frame.grid(row=5, column=0, sticky="nsew")
        self.texto_diferencas.insert("1.0", "Escolha as duas versões e clique em Comparar.")
        self._acao(pg, "Comparar", self._comparar)

    def _comparar(self):
        original, novo = self.pdf_original.get(), self.pdf_novo.get()
        if not original or not novo:
            messagebox.showwarning("Faltam arquivos", "Escolha a versão original e a versão nova.")
            return
        tarefa = _Cancelavel()

        def trabalho():
            try:
                with pasta_temporaria("analisador-comparar-") as temp:
                    marcado_original = os.path.join(temp, f"{_nome(original)} (o que saiu).pdf")
                    marcado_novo = os.path.join(temp, f"{_nome(novo)} (o que entrou).pdf")
                    _, _, progredir = self._progresso_em_lote("Comparando: ", chave="comparar")
                    diferencas = comparar_pdfs(original, novo, marcado_original, marcado_novo, progredir,
                                               tarefa.verificar)
                    relatorio = relatorio_diferencas(diferencas, os.path.basename(original), os.path.basename(novo))
                    caminho_relatorio = os.path.join(temp, f"Comparação {_nome(original)} x {_nome(novo)}.txt")
                    with open(caminho_relatorio, "w", encoding="utf-8") as arquivo:
                        arquivo.write(relatorio)
                    salvos = [] if not diferencas else [
                        mover_sem_sobrescrever(c, config.PASTA_CONVERTIDOS, os.path.basename(c))
                        for c in (marcado_original, marcado_novo, caminho_relatorio)]
                self._na_ui(self._concluir_comparacao, relatorio, len(diferencas), salvos)
            except ErroDocumento as erro:
                self._na_ui(messagebox.showerror, "Não foi possível comparar", str(erro))
            except ConversaoCancelada:
                self._na_ui(messagebox.showinfo, "Cancelado", "A comparação foi cancelada.")

        self._iniciar_tarefa(tarefa, trabalho, chave="comparar")

    def _concluir_comparacao(self, relatorio, quantidade, salvos):
        self.texto_diferencas.delete("1.0", tk.END)
        self.texto_diferencas.insert("1.0", relatorio)
        if not quantidade:
            messagebox.showinfo("Comparação concluída", "Os dois documentos têm o mesmo texto.")
            return
        messagebox.showinfo("Comparação concluída",
                            f"{quantidade} trecho(s) diferente(s). Foram salvos em:\n{config.PASTA_CONVERTIDOS}\n\n"
                            + "\n".join(f"  • {os.path.basename(s)}" for s in salvos))
        abrir_pasta(config.PASTA_CONVERTIDOS)

    # -------------------------------------------------------- organizar páginas

    def _montar_organizar(self):
        pg = self._nova_pagina(
            "organizar", "Organizar páginas", "Mude a ordem, apague ou duplique páginas de um PDF.",
            "Escolha (ou arraste) um PDF: as páginas aparecem na lista, com o começo do texto de cada uma e a "
            "prévia ao lado.\n\nSubir/Descer mudam a ordem; Remover selecionados apaga; Duplicar cria uma "
            "cópia logo abaixo; Desfazer tudo volta à ordem original. O PDF original não é alterado: sai uma "
            "cópia \"(organizado)\".", pasta=config.PASTA_CONVERTIDOS)
        c = pg.corpo
        c.columnconfigure(0, weight=1)
        c.rowconfigure(1, weight=1)
        self._pdf_organizar = None
        self._resumos_organizar = []
        self._contador_copias = 0
        topo = ttk.Frame(c, style="Painel.TFrame")
        topo.grid(row=0, column=0, columnspan=2, sticky="ew")
        self._botao(topo, "Escolher PDF...", self._escolher_pdf_organizar).pack(side=tk.LEFT)
        self.label_pdf_organizar = ttk.Label(topo, style="Suave.TLabel")
        self.label_pdf_organizar.pack(side=tk.LEFT, padx=(12, 0))

        self.lista_paginas = self._nova_lista(c, "página", 8, com_ordenacao=True,
                                              ao_mudar=lambda: self._mostrar_miniatura(),
                                              vazio="Escolha um PDF para ver as páginas dele aqui.")
        self.lista_paginas.grid(row=1, column=0, sticky="nsew", pady=(12, 0))
        extras = ttk.Frame(c, style="Painel.TFrame")
        extras.grid(row=2, column=0, sticky="w", pady=(8, 0))
        for texto, comando in (("Duplicar selecionadas", self._duplicar_paginas),
                               ("Desfazer tudo", self._restaurar_paginas)):
            botao = ttk.Button(extras, text=texto, style="Pequeno.TButton", command=comando)
            botao.pack(side=tk.LEFT, padx=(0, 6))
            pg.botoes.append(botao)  # travados junto com a tela durante o salvamento
            self._botoes_acao.append(botao)

        self.label_miniatura = ttk.Label(c, style="Suave.TLabel", text="Prévia da página selecionada")
        self.label_miniatura.grid(row=1, column=1, sticky="n", padx=(12, 0), pady=(12, 0))
        self._permitir_soltar([self.lista_paginas.listbox, self.lista_paginas.label_vazio],
                              self._soltar_pdf_organizar, destaque=self.lista_paginas.listbox)
        self._avisar_que_pode_arrastar(self.lista_paginas, "um PDF")
        self._acao(pg, "Salvar PDF organizado", self._salvar_organizado)

    def _escolher_pdf_organizar(self):
        caminho = filedialog.askopenfilename(title="Escolha um PDF", filetypes=[("Arquivos PDF", "*.pdf")])
        if caminho:
            self._carregar_pdf_organizar(caminho)

    def _soltar_pdf_organizar(self, itens):
        pdfs, _ = arrastar.filtrar_por_extensao(arrastar.separar_links(itens)[1], _PDF)
        if pdfs:
            self._carregar_pdf_organizar(pdfs[0])
        elif itens:
            messagebox.showwarning("Arquivo ignorado", "Aqui só dá para usar um arquivo PDF.")

    def _carregar_pdf_organizar(self, caminho):
        if self.lista_paginas.bloqueada:
            return
        try:
            resumos = resumo_das_paginas(caminho)
        except ErroDocumento as erro:
            messagebox.showerror("Não foi possível abrir", str(erro))
            return
        self._pdf_organizar, self._resumos_organizar = caminho, resumos
        self.label_pdf_organizar.configure(text=f"{os.path.basename(caminho)}  ·  {len(resumos)} páginas")
        self._restaurar_paginas()

    def _item_pagina(self, numero):
        # O valor leva um contador: assim a mesma página pode aparecer duas vezes (a lista ignora repetidos).
        self._contador_copias += 1
        return (numero, self._contador_copias), f"Página {numero}  ·  {self._resumos_organizar[numero - 1]}"

    def _restaurar_paginas(self):
        if self._pdf_organizar is None or self.lista_paginas.bloqueada:
            return
        self.lista_paginas.limpar()
        for numero in range(1, len(self._resumos_organizar) + 1):
            self.lista_paginas.adicionar(*self._item_pagina(numero))

    def _duplicar_paginas(self):
        lista = self.lista_paginas
        selecionadas = sorted(lista.listbox.curselection())
        if not selecionadas or lista.bloqueada:
            return
        for deslocamento, indice in enumerate(selecionadas):
            posicao = indice + deslocamento  # cada cópia inserida empurra as próximas uma linha para baixo
            numero = lista.valores[posicao][0]
            lista.inserir(posicao + 1, *self._item_pagina(numero))

    def _mostrar_miniatura(self):
        if not hasattr(self, "label_miniatura") or self._pdf_organizar is None:
            return
        valor = self.lista_paginas.selecionado()
        if valor is None:
            self.label_miniatura.configure(image="", text="Prévia da página selecionada")
            return
        try:
            png = miniatura_da_pagina(self._pdf_organizar, valor[0] - 1, _LARGURA_MINIATURA)
            self._imagem_miniatura = tk.PhotoImage(master=self.root, data=base64.b64encode(png).decode("ascii"))
        except (ErroDocumento, tk.TclError):
            self.label_miniatura.configure(image="", text="(sem prévia)")
            return
        self.label_miniatura.configure(image=self._imagem_miniatura, text="")

    def _salvar_organizado(self):
        if self._pdf_organizar is None:
            messagebox.showwarning("Nenhum PDF", "Escolha um PDF primeiro.")
            return
        ordem = [numero for numero, _ in self.lista_paginas.valores]
        if not ordem:
            messagebox.showwarning("Sem páginas", "O PDF precisa ficar com pelo menos uma página.")
            return
        origem, tarefa = self._pdf_organizar, _Cancelavel()

        def trabalho():
            try:
                with pasta_temporaria("analisador-organizar-") as temp:
                    destino = os.path.join(temp, f"{_nome(origem)} (organizado).pdf")
                    _, _, progredir = self._progresso_em_lote("Salvando: ", chave="organizar")
                    organizar_paginas(origem, destino, ordem, progredir, tarefa.verificar)
                    final = mover_sem_sobrescrever(destino, config.PASTA_CONVERTIDOS, os.path.basename(destino))
                self._na_ui(messagebox.showinfo, "PDF organizado",
                            f"O PDF com {len(ordem)} página(s) foi salvo em:\n{final}")
                self._na_ui(abrir_pasta, config.PASTA_CONVERTIDOS)
            except ErroDocumento as erro:
                self._na_ui(messagebox.showerror, "Não foi possível salvar", str(erro))
            except ConversaoCancelada:
                pass  # cancelado: nada foi salvo (tudo estava na pasta temporária)

        self._iniciar_tarefa(tarefa, trabalho, chave="organizar")

    # ---------------------------------------------------------------- metadados

    def _montar_metadados(self):
        pg = self._nova_pagina(
            "metadados", "Propriedades do PDF", "Veja e edite título, autor e outras informações do PDF.",
            "Mostra as informações guardadas dentro do PDF (título, autor, programa que criou, datas, páginas, "
            "tamanho do papel) e deixa editar título, autor, assunto e palavras-chave.\n\nApagar tudo limpa "
            "esses campos: útil para não compartilhar sem querer o nome de quem fez o documento. Sai uma "
            "cópia \"(propriedades)\"; o original não muda.", pasta=config.PASTA_CONVERTIDOS)
        c = pg.corpo
        self._pdf_metadados = self._campo_de_pdf(c, 0, "PDF", ao_escolher=self._carregar_metadados)
        campos = ttk.Frame(c, style="Painel.TFrame")
        campos.grid(row=2, column=0, sticky="ew")
        campos.columnconfigure(1, weight=1)
        self.campos_metadados = {}
        for linha, (chave, rotulo) in enumerate(CAMPOS_EDITAVEIS.items()):
            ttk.Label(campos, text=rotulo, style="Suave.TLabel").grid(row=linha, column=0, sticky="w", pady=3)
            entrada = ttk.Entry(campos, width=60)
            entrada.grid(row=linha, column=1, sticky="ew", padx=(12, 0), pady=3)
            self.campos_metadados[chave] = entrada
        limpar = ttk.Button(campos, text="Apagar tudo", style="Pequeno.TButton",
                            command=lambda: [e.delete(0, tk.END) for e in self.campos_metadados.values()])
        limpar.grid(row=len(CAMPOS_EDITAVEIS), column=1, sticky="w", padx=(12, 0), pady=(6, 0))
        pg.botoes.append(limpar)
        self._botoes_acao.append(limpar)
        self._rotulo(c, "Outras informações").grid(row=3, column=0, sticky="w", pady=(18, 6))
        self.label_info_pdf = ttk.Label(c, style="Suave.TLabel", justify=tk.LEFT,
                                        text="Escolha ou arraste um PDF para ver as informações dele.")
        self.label_info_pdf.grid(row=4, column=0, sticky="w")
        self._acao(pg, "Salvar cópia com as alterações", self._salvar_metadados)

    def _carregar_metadados(self, caminho):
        try:
            info = ler_metadados(caminho)
        except ErroDocumento as erro:
            messagebox.showerror("Não foi possível abrir", str(erro))
            return
        for chave, entrada in self.campos_metadados.items():
            entrada.delete(0, tk.END)
            entrada.insert(0, info.campos.get(chave, ""))
        linhas = [
            f"Páginas: {info.paginas}    Papel: {info.tamanho_pagina or '-'}    Tamanho: {formatar_tamanho(info.tamanho_arquivo)}",
            f"Criado em: {info.criado_em or '-'}    Modificado em: {info.modificado_em or '-'}",
            f"Programa que criou: {info.criador or '-'}    Gerado por: {info.produtor or '-'}",
            f"Formato: {info.versao or '-'}    Protegido: {'sim' if info.protegido else 'não'}",
        ]
        self.label_info_pdf.configure(text="\n".join(linhas))

    def _salvar_metadados(self):
        origem = self._pdf_metadados.get()
        if not origem:
            messagebox.showwarning("Nenhum PDF", "Escolha um PDF primeiro.")
            return
        campos = {chave: entrada.get() for chave, entrada in self.campos_metadados.items()}
        tarefa = _Cancelavel()

        def trabalho():
            try:
                with pasta_temporaria("analisador-metadados-") as temp:
                    destino = os.path.join(temp, f"{_nome(origem)} (propriedades).pdf")
                    gravar_metadados(origem, destino, campos, verificar_cancelamento=tarefa.verificar)
                    final = mover_sem_sobrescrever(destino, config.PASTA_CONVERTIDOS, os.path.basename(destino))
                self._na_ui(messagebox.showinfo, "Propriedades salvas", f"A cópia foi salva em:\n{final}")
                self._na_ui(abrir_pasta, config.PASTA_CONVERTIDOS)
            except ErroDocumento as erro:
                self._na_ui(messagebox.showerror, "Não foi possível salvar", mensagem_de_erro_amigavel(erro))
            except ConversaoCancelada:
                pass  # cancelado: nada foi salvo (tudo estava na pasta temporária)

        self._iniciar_tarefa(tarefa, trabalho, chave="metadados")
