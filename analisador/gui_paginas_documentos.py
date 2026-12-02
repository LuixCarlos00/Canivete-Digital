"""Telas dos grupos "PDF" e "Imagens": uma tela por ferramenta, cada uma com a sua lista."""

import tkinter as tk
from tkinter import messagebox, ttk

from . import config
from .conversor import (
    COMPRIMIR,
    DIVIDIR,
    IMAGENS_PDF,
    JUNTAR,
    MARCA_DAGUA,
    PDF_JPG,
    PDF_WORD,
    PROTEGER,
    REMOVER_SENHA,
    ROTACIONAR,
    ConversorEmLote,
    extensoes_da_ferramenta,
)
from .ferramentas_imagem import (
    EXTENSOES_IMAGEM,
    FORMATOS_SAIDA,
    ErroImagem,
    ProcessadorImagensEmLote,
    interpretar_largura_maxima,
    validar_qualidade,
)
from .ferramentas_pdf import IntervaloInvalido, interpretar_intervalo
from .gui_componentes import Info

_AJUDA_PAGINAS = ("Números de página separados por vírgula, e faixas com hífen.\n"
                  "Exemplos: 1-3, 5  →  páginas 1, 2, 3 e 5.   2, 4-6  →  páginas 2, 4, 5 e 6.")


class PaginasDocumentosMixin:
    """Monta e controla as telas de PDF e de imagens."""

    def _paginas_pdf(self):
        # Edições de PDF. As conversões (PDF↔Word/imagem/texto, Office, OCR) vêm logo depois, no mesmo
        # grupo do menu (_paginas_converter_documentos, em gui_paginas_pdf_avancado.py).
        return [
            ("juntar", "Juntar PDFs", self._montar_juntar),
            ("dividir", "Dividir PDF", self._montar_dividir),
            ("organizar", "Organizar páginas", self._montar_organizar),
            ("comprimir_pdf", "Comprimir PDF", self._montar_comprimir_pdf),
            ("girar", "Girar páginas", self._montar_girar),
            ("senha_pdf", "Senha do PDF", self._montar_senha_pdf),
            ("marca", "Marca d'água", self._montar_marca),
            ("metadados", "Propriedades do PDF", self._montar_metadados),
            ("comparar", "Comparar PDFs", self._montar_comparar),
        ]

    def _paginas_imagens(self):
        return [
            ("converter_imagem", "Converter formato", self._montar_converter_imagem),
            ("comprimir_imagem", "Reduzir tamanho", self._montar_comprimir_imagem),
        ]

    # ------------------------------------------------------------- molde PDF

    def _tela_pdf(self, chave, titulo, resumo, ajuda, ferramenta, botao, ordem=False, opcoes=None):
        """Monta uma tela de PDF: escolher arquivos, lista, opções da ferramenta e botão principal.

        Args:
            ferramenta (str | Callable[[], str]): ferramenta do ``ConversorEmLote`` (ou função que a escolhe).
            botao (str): texto do botão principal.
            ordem (bool): a ordem da lista importa (mostra Subir/Descer).
            opcoes (Callable[[ttk.Frame], Callable[[], dict | None]] | None): monta os campos extras e
                devolve a função que os lê (None = campos inválidos; ela mesma avisa o usuário).
        """
        escolher_ferramenta = ferramenta if callable(ferramenta) else (lambda: ferramenta)
        pg = self._nova_pagina(chave, titulo, resumo, ajuda, pasta=config.PASTA_CONVERTIDOS)
        c = pg.corpo
        c.rowconfigure(1, weight=1)
        e_imagem = escolher_ferramenta() == IMAGENS_PDF
        vazio = ("Clique em Escolher arquivos para adicionar " + ("fotos (JPG ou PNG)." if e_imagem else "PDFs.")
                 + ("\nA ordem da lista é a ordem das páginas." if ordem else ""))
        lista = self._nova_lista(c, "imagem" if e_imagem else "arquivo", 7, com_ordenacao=ordem, vazio=vazio)
        lista.grid(row=1, column=0, sticky="nsew", pady=(12, 0))
        self._soltar_na_lista(lista, lambda: extensoes_da_ferramenta(escolher_ferramenta()))
        self._botao(c, "Escolher arquivos...", lambda: self._escolher_para_lista(
            lista, "Escolha um ou mais arquivos", "Imagens" if e_imagem else "Arquivos PDF",
            extensoes_da_ferramenta(escolher_ferramenta()))).grid(row=0, column=0, sticky="w")
        ler_opcoes = lambda: {}  # noqa: E731
        if opcoes:
            extras = ttk.Frame(c, style="Painel.TFrame")
            extras.grid(row=2, column=0, sticky="ew", pady=(18, 0))
            ler_opcoes = opcoes(extras)
        self._acao(pg, botao, lambda: self._converter_pdf(escolher_ferramenta(), lista, ler_opcoes))
        return pg

    def _converter_pdf(self, ferramenta, lista, ler_opcoes):
        arquivos = lista.valores
        if not arquivos:
            messagebox.showwarning("Lista vazia", "Adicione pelo menos um arquivo à lista.")
            return
        if ferramenta == JUNTAR and len(arquivos) < 2:
            messagebox.showwarning("Poucos arquivos", "Escolha pelo menos 2 PDFs para juntar.")
            return
        opcoes = ler_opcoes()  # variáveis Tk lidas aqui, na thread principal
        if opcoes is None:
            return
        conversor = ConversorEmLote(config.PASTA_CONVERTIDOS)
        self._rodar_lote(conversor, lista, config.PASTA_CONVERTIDOS,
                         lambda progredir, iniciar: conversor.converter(
                             ferramenta, arquivos, opcoes.get("intervalo", ""), progredir, iniciar,
                             senha=opcoes.get("senha", ""), angulo=opcoes.get("angulo", 90),
                             texto_marca=opcoes.get("texto_marca", "")),
                         "Convertendo")

    @staticmethod
    def _ler_intervalo(texto, obrigatorio):
        """Valida o texto de páginas; avisa e devolve None se inválido ("" se vazio e opcional)."""
        if not texto.strip() and not obrigatorio:
            return ""
        try:
            interpretar_intervalo(texto)
        except IntervaloInvalido:
            messagebox.showwarning("Páginas inválidas", "Digite as páginas assim: 1-3, 5")
            return None
        return texto

    # ---------------------------------------------------------------- telas PDF

    def _montar_juntar(self):
        self._tela_pdf("juntar", "Juntar PDFs", "Junte vários PDFs num arquivo só.",
                       "As páginas entram na ordem da lista: use Subir e Descer para arrumar.\n"
                       "Se algum arquivo tiver problema (senha, corrompido), nada é gerado e o programa diz qual foi.",
                       JUNTAR, "Juntar", ordem=True)

    def _montar_dividir(self):
        def opcoes(pai):
            self.modo_dividir = tk.StringVar(value="cada")
            ttk.Radiobutton(pai, text="Cada página vira um PDF", value="cada", variable=self.modo_dividir,
                            style="Painel.TRadiobutton").grid(row=0, column=0, sticky="w")
            linha = ttk.Frame(pai, style="Painel.TFrame")
            linha.grid(row=1, column=0, sticky="w", pady=(6, 0))
            ttk.Radiobutton(linha, text="Só as páginas:", value="paginas", variable=self.modo_dividir,
                            style="Painel.TRadiobutton").pack(side=tk.LEFT)
            self.entry_paginas = ttk.Entry(linha, width=18)
            self.entry_paginas.pack(side=tk.LEFT, padx=(8, 6))
            self.entry_paginas.bind("<Key>", lambda _e: self.modo_dividir.set("paginas"))
            Info(linha, _AJUDA_PAGINAS).pack(side=tk.LEFT)

            def ler():
                if self.modo_dividir.get() != "paginas":
                    return {}
                intervalo = self._ler_intervalo(self.entry_paginas.get(), obrigatorio=True)
                return None if intervalo is None else {"intervalo": intervalo}
            return ler

        self._tela_pdf("dividir", "Dividir PDF", "Separe as páginas de um PDF em arquivos menores.",
                       "Cada página pode virar um PDF próprio, ou você escolhe só algumas páginas para "
                       "formar um PDF novo.", DIVIDIR, "Dividir", opcoes=opcoes)

    def _montar_comprimir_pdf(self):
        self._tela_pdf("comprimir_pdf", "Comprimir PDF", "Gere uma cópia menor do PDF para enviar por e-mail.",
                       "Ajuda muito em PDFs escaneados ou com fotos: as imagens são reduzidas para 150 DPI "
                       "(boa leitura na tela e na impressora). Se a cópia não ficar pelo menos 5% menor, "
                       "ela não é gerada e o programa avisa.", COMPRIMIR, "Comprimir")

    def _montar_pdf_word(self):
        self._tela_pdf("pdf_word", "PDF para Word", "Transforme um PDF num documento do Word editável.",
                       "Gera um arquivo .docx. Funciona bem com PDFs de texto. PDF escaneado (foto de "
                       "papel) sai só com imagens, sem texto editável, e o programa avisa.",
                       PDF_WORD, "Converter")

    def _montar_pdf_jpg(self):
        self._tela_pdf("pdf_jpg", "PDF para imagens", "Transforme cada página do PDF numa imagem JPG.",
                       "Cria uma pasta com uma imagem por página (150 DPI), com o nome do PDF.",
                       PDF_JPG, "Converter")

    def _montar_imagens_pdf(self):
        self._tela_pdf("imagens_pdf", "Imagens para PDF", "Junte fotos num PDF, uma por página.",
                       "Aceita JPG e PNG. As fotos entram na ordem da lista e já giradas como aparecem no "
                       "celular. Cada página tem o formato da foto, no tamanho de uma folha A4.",
                       IMAGENS_PDF, "Criar PDF", ordem=True)

    def _montar_senha_pdf(self):
        self.acao_senha = tk.StringVar(value=PROTEGER)

        def opcoes(pai):
            linha = ttk.Frame(pai, style="Painel.TFrame")
            linha.grid(row=0, column=0, sticky="w")
            for valor, texto in ((PROTEGER, "Colocar senha"), (REMOVER_SENHA, "Tirar senha")):
                ttk.Radiobutton(linha, text=texto, value=valor, variable=self.acao_senha,
                                style="Painel.TRadiobutton", command=atualizar_rotulo).pack(side=tk.LEFT, padx=(0, 22))
            self.rotulo_senha = ttk.Label(pai, style="Secao.TLabel")
            self.rotulo_senha.grid(row=1, column=0, sticky="w", pady=(16, 6))
            campo = ttk.Frame(pai, style="Painel.TFrame")
            campo.grid(row=2, column=0, sticky="w")
            self.entry_senha_pdf = ttk.Entry(campo, width=28, show="•")
            self.entry_senha_pdf.pack(side=tk.LEFT)
            self.mostrar_senha = tk.BooleanVar(value=False)
            ttk.Checkbutton(campo, text="Mostrar", variable=self.mostrar_senha, style="Painel.TCheckbutton",
                            command=lambda: self.entry_senha_pdf.configure(show="" if self.mostrar_senha.get() else "•")) \
                .pack(side=tk.LEFT, padx=(10, 0))
            atualizar_rotulo()

            def ler():
                senha = self.entry_senha_pdf.get()
                if not senha.strip():
                    messagebox.showwarning("Senha", "Digite a senha.")
                    return None
                return {"senha": senha}
            return ler

        def atualizar_rotulo():
            colocar = self.acao_senha.get() == PROTEGER
            if hasattr(self, "rotulo_senha"):
                self.rotulo_senha.configure(text="Nova senha" if colocar else "Senha atual do PDF")
            pagina = self._paginas.get("senha_pdf")
            if pagina is not None and pagina.botao_principal is not None:  # o botão diz a ação escolhida
                pagina.botao_principal.configure(text="Colocar senha" if colocar else "Tirar senha")

        self._tela_pdf("senha_pdf", "Senha do PDF", "Proteja um PDF com senha, ou tire a senha de um PDF.",
                       "Colocar senha: o PDF só abre com a senha (criptografia AES-256, a mais forte do formato).\n"
                       "Tirar senha: gera uma cópia sem senha; você precisa saber a senha atual.\n\n"
                       "O arquivo original nunca é alterado.", lambda: self.acao_senha.get(), "Colocar senha",
                       opcoes=opcoes)

    def _montar_girar(self):
        def opcoes(pai):
            self.angulo_rotacao = tk.IntVar(value=90)
            self._rotulo(pai, "Girar").grid(row=0, column=0, sticky="w", pady=(0, 6))
            linha = ttk.Frame(pai, style="Painel.TFrame")
            linha.grid(row=1, column=0, sticky="w")
            for angulo, texto in ((90, "90° para a direita"), (180, "180° (de cabeça para baixo)"),
                                  (270, "90° para a esquerda")):
                ttk.Radiobutton(linha, text=texto, value=angulo, variable=self.angulo_rotacao,
                                style="Painel.TRadiobutton").pack(side=tk.LEFT, padx=(0, 22))
            self._rotulo(pai, "Páginas", "Deixe vazio para girar todas.\n\n" + _AJUDA_PAGINAS) \
                .grid(row=2, column=0, sticky="w", pady=(16, 6))
            self.entry_paginas_girar = ttk.Entry(pai, width=20)
            self.entry_paginas_girar.grid(row=3, column=0, sticky="w")

            def ler():
                intervalo = self._ler_intervalo(self.entry_paginas_girar.get(), obrigatorio=False)
                return None if intervalo is None else {"intervalo": intervalo, "angulo": self.angulo_rotacao.get()}
            return ler

        self._tela_pdf("girar", "Girar páginas", "Desvire páginas que ficaram de lado ou de cabeça para baixo.",
                       "Gira todas as páginas ou só as que você escolher. O giro soma ao que a página já tinha.",
                       ROTACIONAR, "Girar", opcoes=opcoes)

    def _montar_marca(self):
        def opcoes(pai):
            self._rotulo(pai, "Texto da marca d'água").grid(row=0, column=0, sticky="w", pady=(0, 6))
            self.entry_marca = ttk.Entry(pai, width=36)
            self.entry_marca.insert(0, "CONFIDENCIAL")
            self.entry_marca.grid(row=1, column=0, sticky="w")

            def ler():
                texto = self.entry_marca.get()
                if not texto.strip():
                    messagebox.showwarning("Marca d'água", "Digite o texto da marca d'água.")
                    return None
                return {"texto_marca": texto}
            return ler

        self._tela_pdf("marca", "Marca d'água", "Escreva um texto por cima de todas as páginas.",
                       "O texto aparece em diagonal, cinza e semitransparente, no centro de cada página "
                       "(ex.: CONFIDENCIAL, RASCUNHO, CÓPIA).", MARCA_DAGUA, "Aplicar marca d'água", opcoes=opcoes)

    # ----------------------------------------------------------------- imagens

    def _tela_imagens(self, chave, titulo, resumo, ajuda):
        pg = self._nova_pagina(chave, titulo, resumo, ajuda, pasta=config.PASTA_IMAGENS)
        c = pg.corpo
        c.rowconfigure(1, weight=1)
        lista = self._nova_lista(c, "imagem", 7, vazio="Clique em Escolher imagens para adicionar fotos.")
        lista.grid(row=1, column=0, sticky="nsew", pady=(12, 0))
        self._soltar_na_lista(lista, EXTENSOES_IMAGEM)
        self._botao(c, "Escolher imagens...", lambda: self._escolher_para_lista(
            lista, "Escolha uma ou mais imagens", "Imagens", EXTENSOES_IMAGEM)).grid(row=0, column=0, sticky="w")
        return pg, lista

    def _montar_converter_imagem(self):
        pg, self.lista_converter_imagem = self._tela_imagens(
            "converter_imagem", "Converter formato", "Troque o formato de imagens (ex.: WEBP para JPG).",
            "Aceita JPG, PNG, WEBP, BMP e ICO, em qualquer combinação. As imagens originais não são alteradas.")
        self.formato_imagem = tk.StringVar(value="jpg")
        self._rotulo(pg.corpo, "Converter para",
                     "JPG: fotos; arquivo pequeno, sem transparência (o fundo transparente vira branco).\n"
                     "PNG: logos e prints; sem perda de qualidade, mantém transparência.\n"
                     "WEBP: formato moderno da web; pequeno e com transparência.\n"
                     "BMP: sem compressão (arquivo grande); para programas antigos.\n"
                     "ICO: ícone do Windows (gera de 16 a 256 px).") \
            .grid(row=2, column=0, sticky="w", pady=(18, 6))
        ttk.Combobox(pg.corpo, textvariable=self.formato_imagem, values=[f.upper() for f in FORMATOS_SAIDA],
                     state="readonly", width=10).grid(row=3, column=0, sticky="w")
        self.formato_imagem.set("JPG")
        self._acao(pg, "Converter", self._converter_imagens)

    def _converter_imagens(self):
        arquivos = self.lista_converter_imagem.valores
        if not arquivos:
            messagebox.showwarning("Lista vazia", "Adicione pelo menos uma imagem à lista.")
            return
        formato = self.formato_imagem.get().lower()
        processador = ProcessadorImagensEmLote(config.PASTA_IMAGENS)
        self._rodar_lote(processador, self.lista_converter_imagem, config.PASTA_IMAGENS,
                         lambda p, i: processador.converter(arquivos, formato, p, i), "Convertendo")

    def _montar_comprimir_imagem(self):
        pg, self.lista_comprimir_imagem = self._tela_imagens(
            "comprimir_imagem", "Reduzir tamanho", "Deixe imagens mais leves, diminuindo a qualidade ou o tamanho.",
            "Gera cópias no mesmo formato, com \"(comprimida)\" no nome. Se a cópia não ficar pelo menos 5% "
            "menor e a imagem não for redimensionada, ela não é gerada e o programa avisa.")
        campos = ttk.Frame(pg.corpo, style="Painel.TFrame")
        campos.grid(row=2, column=0, sticky="w", pady=(18, 0))
        self._rotulo(campos, "Qualidade",
                     "De 1 a 100. 80 já é ótimo para fotos e corta bastante o peso; abaixo de 60 a perda "
                     "começa a aparecer.\n\nVale para JPG e WEBP. PNG não tem perda: só é otimizado.") \
            .grid(row=0, column=0, sticky="w", pady=(0, 6))
        self.qualidade_imagem = tk.StringVar(value="80")
        ttk.Spinbox(campos, from_=1, to=100, textvariable=self.qualidade_imagem, width=6) \
            .grid(row=1, column=0, sticky="w")
        self._rotulo(campos, "Largura máxima (px)",
                     "Opcional. Imagens mais largas que isso são reduzidas, mantendo a proporção "
                     "(nunca aumenta). Ex.: 1080 é o padrão de redes sociais; 1920 é Full HD.\n\n"
                     "Deixe vazio para manter o tamanho.") \
            .grid(row=0, column=1, sticky="w", padx=(36, 0), pady=(0, 6))
        self.entry_largura = ttk.Entry(campos, width=10)
        self.entry_largura.grid(row=1, column=1, sticky="w", padx=(36, 0))
        self._acao(pg, "Reduzir", self._comprimir_imagens)

    def _comprimir_imagens(self):
        arquivos = self.lista_comprimir_imagem.valores
        if not arquivos:
            messagebox.showwarning("Lista vazia", "Adicione pelo menos uma imagem à lista.")
            return
        try:
            qualidade = validar_qualidade(self.qualidade_imagem.get())
            largura = interpretar_largura_maxima(self.entry_largura.get())
        except ErroImagem as erro:
            messagebox.showwarning("Opções inválidas", str(erro))
            return
        processador = ProcessadorImagensEmLote(config.PASTA_IMAGENS)
        self._rodar_lote(processador, self.lista_comprimir_imagem, config.PASTA_IMAGENS,
                         lambda p, i: processador.comprimir(arquivos, qualidade, largura, p, i), "Reduzindo")
