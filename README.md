# Canivete Digital

Aplicativo com interface gráfica para **baixar vídeos e áudios do YouTube** (um ou vários de uma vez) e **transcrever arquivos de áudio em texto**. Também **junta, divide, comprime e converte PDFs** (PDF → Word, PDF → JPG, imagens → PDF), tudo no próprio computador.

[![My Skills](https://skillicons.dev/icons?i=py,vscode)](https://skillicons.dev)

📄 **[Apresentação do projeto (PDF)](docs/apresentacao.pdf)**: o problema, as ferramentas, as telas e as decisões de engenharia em 7 slides.

![Tela de boas-vindas do Canivete Digital, com o menu lateral de grupos](docs/imagens/01-inicio.png)

<table>
  <tr>
    <td width="50%"><img src="docs/imagens/02-youtube.png" alt="Baixar do YouTube com uma lista de links"><br><b>Baixar do YouTube</b>: vários links de uma vez, em vídeo ou áudio.</td>
    <td width="50%"><img src="docs/imagens/03-transcrever.png" alt="Transcrever links e áudios em texto"><br><b>Transcrever</b>: links e arquivos misturados, o texto sai na tela e num .txt.</td>
  </tr>
  <tr>
    <td><img src="docs/imagens/04-juntar-pdf.png" alt="Juntar PDFs na ordem da lista"><br><b>Juntar PDFs</b> na ordem da lista.</td>
    <td><img src="docs/imagens/05-qrcode.png" alt="Gerar QR Code com prévia"><br><b>QR Code</b> com prévia na hora.</td>
  </tr>
  <tr>
    <td colspan="2" align="center"><img src="docs/imagens/07-modo-claro.png" width="60%" alt="O app no modo claro"><br><b>Modo claro</b>, alternável no rodapé.</td>
  </tr>
</table>

---

## Instalação (para quem não é desenvolvedor)

Um comando só: ele instala tudo o que falta (Python, ffmpeg, bibliotecas), cria o atalho na Área de Trabalho e já abre o programa.

### Windows (10 ou 11)

**Requisitos:** internet e uns 15 minutos na primeira vez. **Não** precisa ser administrador nem ter nada instalado antes.

#### Opção 1 — Um comando só (recomendado)

1. Aperte a tecla **Windows**, digite **`PowerShell`** e abra o **Windows PowerShell** (a janela azul).
2. Copie o comando abaixo, cole na janela (clique com o botão direito do mouse) e aperte **Enter**:

   ```powershell
   irm https://raw.githubusercontent.com/LuixCarlos00/Canivete-Digital/main/instalar.ps1 | iex
   ```

3. Espere. O texto vai mostrando cada etapa (`==> ...`). **Não feche a janela** até aparecer:

   ```
   Pronto! Abra pelo atalho 'Canivete Digital' na Area de Trabalho.
   ```

   O programa abre sozinho no final.

#### Opção 2 — Baixando o projeto

1. Nesta página do GitHub, clique em **Code → Download ZIP**.
2. Clique com o botão direito no `.zip` baixado → **Extrair tudo...** → **Extrair**.
3. Dentro da pasta extraída, dê **duplo clique em `instalar.bat`**.
4. Se aparecer a tela azul **"O Windows protegeu o computador"**, clique em **Mais informações → Executar assim mesmo**. Isso acontece com qualquer script baixado da internet que não tem assinatura digital.
5. Espere até aparecer `Pronto!` e aperte qualquer tecla para fechar.

#### O que o instalador faz

| Etapa | Detalhe |
|---|---|
| Python | Instala o Python 3.12 só para o seu usuário, se ainda não tiver (via `winget` ou pelo site oficial python.org) |
| Programa | Copia o programa para `%LOCALAPPDATA%\Programs\CaniveteDigital` |
| Bibliotecas | Cria lá dentro um ambiente Python isolado com `pytubefix`, `SpeechRecognition`, `pydub`, `PyMuPDF`, `pdf2docx` e `Pillow` |
| ffmpeg | Baixa o ffmpeg (necessário para a transcrição e para baixar áudio em MP3) para dentro da pasta do programa, com barra de progresso. Usa o espelho do GitHub e, se ele falhar, o site gyan.dev. Se nenhum funcionar, o programa é instalado assim mesmo e avisa que falta o ffmpeg |
| Atalhos | Cria **"Canivete Digital"** na Área de Trabalho e no Menu Iniciar |
| Desinstalação | Registra em **Configurações → Aplicativos → Aplicativos instalados** |

O atalho abre o programa pelo `pythonw.exe` (o Python oficial, que tem assinatura digital) em vez de um `.exe` gerado na hora. Assim ele não é barrado pelo **Controle Inteligente de Aplicativos** do Windows 11, que bloqueia programas sem assinatura.

Para **atualizar** para uma versão nova, é só rodar o instalador de novo. Ele substitui o programa, atualiza as bibliotecas (importante para acompanhar as mudanças do YouTube) e mantém o ffmpeg já baixado.

#### Versão portátil (.exe) para distribuir — só para o desenvolvedor

Na pasta do projeto, rode `instalar.bat -GerarPortatil`. Além de instalar, ele gera `dist\CaniveteDigital-windows.zip`, com um `CaniveteDigital.exe` que roda sem instalar nada.

> Esse `.exe` não tem assinatura digital, então computadores com Controle Inteligente de Aplicativos ou com regras de segurança da empresa **vão bloqueá-lo**. Para esses casos, use o instalador normal.

#### Problemas comuns no Windows

| Mensagem | Solução |
|---|---|
| `a execução de scripts foi desabilitada neste sistema` | Use a **Opção 2** (`instalar.bat`), que já libera a execução só para o instalador. |
| `Nao foi possivel instalar o Python` | Instale o Python manualmente em [python.org/downloads](https://www.python.org/downloads/) marcando **"Add python.exe to PATH"** e rode o instalador de novo. |
| `uma política de controle de aplicativo bloqueou esse arquivo` | É o Windows barrando um programa sem assinatura digital. Se apareceu numa versão antiga do instalador (a que gerava `.exe`), **rode o instalador de novo**: a versão atual não usa mais `.exe`. Se aparecer **dentro do programa** ao transcrever, quem foi bloqueado é o ffmpeg; veja a linha abaixo. |
| Transcrição falha com "O Windows bloqueou um programa auxiliar" | O **Controle Inteligente de Aplicativos** bloqueou o ffmpeg. Abra **Segurança do Windows → Controle de aplicativos e navegador → Configurações do Controle Inteligente de Aplicativos** e veja se está **Ativado**. Desligar é opção sua: depois de desligado, ele não pode ser religado sem reinstalar o Windows. Em computador de empresa, peça à TI para liberar o `ffmpeg.exe`. Baixar vídeos e áudios continua funcionando normalmente. |
| Antivírus bloqueou o `CaniveteDigital.exe` (versão portátil) | Executáveis gerados pelo PyInstaller às vezes são confundidos com vírus (falso positivo). Libere o arquivo no antivírus ou use o instalador normal. |
| Parece travado em "Baixando ffmpeg" | São de 40 a 120 MB; acompanhe a barra de progresso. Se a conexão ficar parada por 1 minuto, o instalador desiste e tenta outra origem sozinho. Se terminar com `AVISO: Nao consegui baixar o ffmpeg`, o programa já está instalado: rode o instalador de novo mais tarde (ele baixa só o ffmpeg). Em rede de empresa, o proxy ou o antivírus podem estar segurando o download. |
| Erro ao baixar (`HTTP 403`, `bot`, etc.) | O YouTube muda com frequência. Rode o instalador de novo para atualizar a biblioteca `pytubefix`. |
| Qualquer outro `ERRO:` em vermelho | Tire um print da janela e envie para o desenvolvedor. |

### Linux (e macOS)

**Requisitos:** internet e a senha do seu usuário (para instalar o Python e o ffmpeg, se faltarem). Funciona no Ubuntu, Linux Mint, Debian, Fedora, Arch, openSUSE e derivados. No macOS é preciso ter o [Homebrew](https://brew.sh).

#### Um comando só (recomendado)

1. Abra o **Terminal** (no Ubuntu e no Mint: aperte **`Ctrl` + `Alt` + `T`**).
2. Copie o comando abaixo, cole no terminal (**`Ctrl` + `Shift` + `V`**) e aperte **Enter**:

   ```bash
   curl -fsSL https://raw.githubusercontent.com/LuixCarlos00/Canivete-Digital/main/instalar.sh | bash
   ```

   Se aparecer `curl: comando não encontrado`, use este no lugar:

   ```bash
   wget -qO- https://raw.githubusercontent.com/LuixCarlos00/Canivete-Digital/main/instalar.sh | bash
   ```

3. Se pedir a **senha**, digite a do seu usuário e aperte **Enter**. Nada aparece na tela enquanto você digita; é normal.
4. Espere as etapas (`==> ...`) terminarem e abra **"Canivete Digital"** pelo menu de aplicativos ou pela Área de Trabalho. Pelo terminal, o comando é `canivete-digital`.

#### Opção 2: com o projeto já baixado

Na pasta do projeto (baixada pelo **Code → Download ZIP** ou com `git clone`):

```bash
bash instalar.sh
```

Assim ele instala o código **dessa pasta**, em vez de baixar do GitHub.

#### O que o instalador faz

| Etapa | Detalhe |
|---|---|
| Sistema | Instala só o que faltar: Python 3 com `tkinter` e `venv`, e o `ffmpeg` (pelo `apt`, `dnf`, `pacman`, `zypper` ou `brew`) |
| Programa | Copia o programa para `~/.local/share/canivete-digital` |
| Bibliotecas | Cria lá dentro um ambiente Python isolado com as bibliotecas do `requirements.txt` |
| Atalhos | Cria **"Canivete Digital"** no menu de aplicativos e na Área de Trabalho, e o comando `canivete-digital` |

Para **atualizar**, rode o mesmo comando de novo: ele substitui o programa e atualiza as bibliotecas (importante para acompanhar as mudanças do YouTube).

#### Problemas comuns no Linux

| Mensagem | Solução |
|---|---|
| `curl: comando não encontrado` | Use o comando com `wget` acima, ou instale o curl: `sudo apt install curl` |
| `Gerenciador de pacotes nao reconhecido` | Instale manualmente Python 3 (com `tkinter` e `venv`) e o `ffmpeg`, depois rode o instalador com `--sem-sistema` (veja abaixo) |
| Parece travado em "Instalando ffmpeg" | O `ffmpeg` traz dezenas de bibliotecas; em internet lenta leva alguns minutos. Se aparecer que está esperando o *lock* do apt, é a atualização automática do sistema rodando: o instalador espera até 5 minutos. Se o ffmpeg falhar, o programa é instalado assim mesmo e avisa; rode o instalador de novo depois. |
| Atalho não aparece no menu | Saia e entre de novo na sessão, ou abra pelo terminal com `canivete-digital` |
| `canivete-digital: comando não encontrado` | A pasta `~/.local/bin` não está no `PATH`. Abra um terminal novo; se continuar, rode `~/.local/bin/canivete-digital` |

Para passar opções no modo "um comando só", use `bash -s --` antes delas:

```bash
curl -fsSL https://raw.githubusercontent.com/LuixCarlos00/Canivete-Digital/main/instalar.sh | bash -s -- --sem-sistema
```

### Desinstalar

- **Windows:** Configurações → Aplicativos instalados → *Canivete Digital* → Desinstalar
- **Linux/macOS:**

  ```bash
  curl -fsSL https://raw.githubusercontent.com/LuixCarlos00/Canivete-Digital/main/instalar.sh | bash -s -- --desinstalar
  ```

  Com o projeto baixado, também funciona `bash instalar.sh --desinstalar`.

Seus downloads e transcrições **não** são apagados.

---

## Funcionalidades

Cada ferramenta tem a sua tela, aberta pelo **menu lateral**, organizado em grupos: **Vídeo e áudio**, **Transcrição**, **PDF**, **Imagens** e **Utilitários**. Os grupos começam fechados: clique no nome do grupo para abrir ou fechar as ferramentas dele (com o grupo fechado, ele avisa se alguma ferramenta dele está trabalhando, ex.: "1 ativa"). O programa abre numa tela de boas-vindas que lista o que há em cada grupo. Toda tela segue o mesmo molde: o que a ferramenta faz numa linha, um **(i)** com a explicação completa (passe o mouse ou clique), **Salvo em** (clique para abrir a pasta) e o botão principal no canto inferior direito.

**Arrastar e soltar:** em todas as telas com lista dá para arrastar os arquivos (ou uma pasta inteira) direto do Explorador de Arquivos para a lista. Na tela do YouTube e na de transcrição, também dá para arrastar links do navegador; em "Contar e limpar texto", um arquivo .txt ou um trecho de texto. Arquivos que não servem para a ferramenta são recusados com aviso.

### Vídeo e áudio

#### Baixar do YouTube
- Cole **um ou vários links de uma vez** (um por linha, ou separados por espaço/vírgula) e clique em **Adicionar**, ou use o botão **Colar**, que cola e adiciona direto.
- Os links vão para uma **lista**. Dá para remover os selecionados (tecla `Delete`) ou limpar tudo.
- Escolha **Vídeo** (MP4 em até 1080p, H.264, que abre em qualquer player), **Áudio M4A** ou **Áudio MP3** e clique em **Baixar tudo**.

#### Extrair áudio, Comprimir vídeo e Cortar trecho (arquivos do computador)
Usa o ffmpeg que o instalador já coloca junto do programa. Barra de progresso real e **Cancelar** interrompe na hora.
- **Extrair áudio de vídeo**: `mp4`, `mkv`, `avi`, `mov` → **MP3** ou **M4A**.
- **Comprimir vídeo**: recodifica em MP4 (H.264) nos perfis **Leve**, **Médio** ou **Alta compressão** (CRF 23/28/32), bom para mandar por mensagem.
- **Cortar trecho**: de vídeo ou áudio, informando início e fim (`HH:MM:SS`, também aceita `MM:SS`) ou arrastando as bolinhas na linha do tempo. A prévia mostra o quadro do vídeo no início e no fim, e **▶ Assistir trecho** toca exatamente a parte que vai ser cortada (usa o `ffplay`, que vem com o ffmpeg; em instalações antigas do Windows, rode o instalador de novo para trazê-lo). O corte é exato (recodifica o trecho).

### Transcrever
- Adicione **links do YouTube** e/ou **vários arquivos de áudio do computador de uma vez** (`mp3`, `mp4`, `m4a`, `wav`, `ogg`, `webm`; segure `Ctrl` para selecionar vários).
- O áudio é dividido em trechos **cortados nas pausas da fala**, para nenhuma palavra ser partida ao meio, e é lido já em qualidade de voz (mono, 16 kHz), o que permite transcrever aulas de horas sem pesar na memória.
- Para links, **não é preciso baixar o áudio antes**. Se o vídeo tiver **legenda em português**, o texto sai na hora. Se não tiver, o programa baixa o áudio em segundo plano, transcreve e apaga o áudio.
- Cada transcrição vira um `.txt` com o título do vídeo (ou o nome do arquivo) e também aparece na tela, com o botão **Copiar texto**.
- **Reconhecimento de voz**: escolha entre **Google** (online) e **Whisper tiny/base** (offline, roda no computador e já devolve o texto pontuado). O Whisper é opcional: ao escolhê-lo pela primeira vez, o app pergunta se pode baixar o complemento (~100 MB) e instala sozinho; na primeira vez o modelo é baixado (~75 MB o tiny, ~145 MB o base) e depois funciona sem internet.
- **Resumir texto**: resume o que está no Resultado e salva um `Resumo_<data>.txt`. Dois modos: **Local** (sem internet; escolhe as frases mais importantes do próprio texto) ou **Claude** (IA da Anthropic, com a **sua** chave de API; precisa de `pip install anthropic`). A chave não é salva: o campo já vem preenchido se a variável de ambiente `ANTHROPIC_API_KEY` existir.

### Documentos PDF
Escolha a ferramenta, clique em **Escolher arquivos...** e depois em **Converter**. Nada sai do seu computador.

| Ferramenta | O que faz |
|---|---|
| **Juntar PDFs** | Um PDF só com todos os arquivos, **na ordem da lista** (use **Subir**/**Descer** para arrumar) |
| **Dividir PDF** | Cada página vira um PDF, ou só as páginas que você digitar (ex.: `1-3, 5`) |
| **Comprimir PDF** | Cópia menor do PDF, mostrando o tamanho antes e depois. Ajuda muito em PDF escaneado ou com fotos; se não der para diminuir pelo menos 5%, avisa e não gera cópia |
| **PDF → Word** | Gera um `.docx` editável. PDF escaneado (foto de papel) sai só com imagens, sem texto editável |
| **PDF → JPG** | Uma pasta com uma imagem por página |
| **Imagens → PDF** | Um PDF com as fotos (`jpg`, `png`) na ordem da lista, já giradas como aparecem no celular |
| **Proteger com senha** | Cópia do PDF que só abre com a senha (criptografia AES-256) |
| **Remover senha** | Cópia sem senha (você precisa saber a senha atual) |
| **Girar páginas** | Gira 90°, 180° ou 270° todas as páginas ou só as digitadas (ex.: `2, 4-6`) |
| **Marca d'água** | Escreve um texto em diagonal, cinza e semitransparente, no centro de cada página |

O arquivo original nunca é alterado. Para **Word → PDF**, use o próprio Word: **Arquivo → Salvar como → PDF**.

### Imagens
- **Converter formato**: JPG, PNG, WEBP, BMP e ICO entre si, em lote. Transparência vira fundo branco no JPG; o ICO sai com todos os tamanhos (16 a 256 px).
- **Comprimir e redimensionar**: qualidade de 1 a 100 (vale para JPG e WEBP; PNG é sem perda e só é otimizado) e/ou largura máxima (ex.: 1080 px), mantendo a proporção. Se a cópia não ficar pelo menos 5% menor e não houver redimensionamento, avisa e não gera cópia.

### Utilitários
- **QR Code**: gera um PNG a partir de um link ou texto, com prévia na tela.
- **Texto**: contador de caracteres/palavras/linhas/parágrafos (ao vivo) e **Remover quebras de linha** (ótimo para texto copiado de PDF; mantém ou não os parágrafos).
- **Gerador de senha**: 4 a 128 caracteres, escolhendo letras minúsculas/maiúsculas, números e símbolos (usa o gerador criptográfico do sistema).

### Onde os arquivos ficam

Tudo fica na pasta **Downloads** do usuário:

```
Downloads/
└── Canivete Digital/
    ├── Videos/
    ├── Audios/
    ├── Transcricoes/   (também os resumos)
    ├── Convertidos/    (PDFs)
    ├── Imagens/
    ├── Midia/
    └── QR Codes/
```

O botão **Abrir pasta dos arquivos** abre essa pasta.

> O programa se chamava **Analisador YouTube**. Quem já usava não perde nada: na primeira vez que o Canivete Digital abre, a pasta `Downloads/Analisador YouTube` é renomeada para `Downloads/Canivete Digital` com tudo dentro, e o instalador novo remove os atalhos antigos.

### Em todas as operações
- Botão **Atualizar** verifica se o programa está na última versão do GitHub e, se houver versão nova, atualiza a instalação.
- **As ferramentas são independentes:** dá para baixar um vídeo enquanto transcreve um áudio, comprime um PDF ou gera uma senha. Cada tela mostra o próprio andamento (barra + **Cancelar**) no rodapé dela, o menu lateral mostra o percentual ao lado de cada ferramenta em uso, e só a tela que está trabalhando fica travada.
- Botão **Cancelar** interrompe de verdade e apaga o arquivo incompleto.
- Em listas, um item com problema não interrompe os outros. No final aparece um resumo, e **os itens que falharam continuam na lista** para tentar de novo.
- Mensagens de erro em português (vídeo privado, removido, com restrição de idade etc.).
- A janela abre no modo escuro e pode ser alternada para o modo claro (botão no rodapé). Não trava durante o trabalho.

> Com o motor **Google**, transcrever áudio (arquivos e vídeos sem legenda) usa o serviço gratuito de reconhecimento de fala do Google: precisa de internet, é mais lento e trechos com muito ruído podem se perder (o programa avisa quantos). O **Whisper** roda offline e pontua o texto. Legendas automáticas do YouTube costumam vir sem pontuação.

---

## Para desenvolvedores

Padrões do projeto (valem para todo código novo e são conferidos por `tests/test_padrao.py`):
- [`CLAUDE.md`](CLAUDE.md): regras de tela, de código e de commit.
- [`DESIGN.md`](DESIGN.md): sistema visual (cores, tipografia, molde de tela, componentes).
- [`PRODUCT.md`](PRODUCT.md): para quem é o produto e seus princípios.

### Estrutura

```
main.py                  # ponto de entrada
analisador/
  config.py              # pastas de saída (dentro de Downloads), idioma, ffmpeg embutido
  utils.py               # validação de URL, parsing de listas, nomes de arquivo
  downloader.py          # download com progresso e cancelamento (pytubefix); vídeo = imagem + áudio juntados no ffmpeg; MP3 é convertido com ffmpeg
  download_paralelo.py   # baixa o arquivo em 8 conexões ao mesmo tempo (o YouTube limita cada conexão); volta ao modo tradicional se falhar
  atualizador.py         # verifica o commit da main no GitHub e atualiza a instalação
  transcriber.py         # transcrição de áudio: Google em trechos (SpeechRecognition + pydub) ou Whisper offline (faster-whisper, opcional)
  transcricao_youtube.py # transcrição a partir do link: legenda do YouTube ou áudio temporário
  lote_transcricao.py    # fila de transcrição (links e arquivos misturados), salva cada .txt
  ferramentas_pdf.py     # juntar, dividir, comprimir, PDF→Word/JPG, imagens→PDF (PyMuPDF, pdf2docx, Pillow)
  conversor.py           # fila de conversão: pasta temporária, cancelamento, nomes sem sobrescrever
  lote.py                # fila genérica (imagens e mídia): pasta temporária, falha isolada, cancelamento
  ferramentas_imagem.py  # converter formato, comprimir e redimensionar imagens (Pillow)
  ferramentas_midia.py   # extrair áudio, comprimir vídeo e cortar trecho (ffmpeg, com progresso e cancelamento)
  resumo.py              # resumo local (extrativo) ou com o Claude (pacote anthropic, opcional)
  utilitarios.py         # QR Code, contagem de texto, remover quebras de linha, gerador de senha
  gui.py                 # janela: menu lateral, molde das telas, rodapé, tema (threads falam com a UI por fila)
  gui_componentes.py     # paleta, ícone (i) com explicação, lista de arquivos
  arrastar.py            # arrastar e soltar arquivos/links nas telas (tkinterdnd2)
  gui_paginas_midia.py   # telas de vídeo e áudio
  gui_paginas_texto.py   # transcrição (com resumo) e utilitários
  gui_paginas_documentos.py # telas de PDF e de imagens
  gui_previa.py          # prévia do corte: linha do tempo arrastável, quadros de início/fim e "Assistir trecho"
tests/                   # testes unitários (pytest), sem acesso à rede
instalar.ps1 / .bat      # instalador Windows (gera .exe com PyInstaller)
instalar.sh              # instalador Linux/macOS
main.spec                # configuração do PyInstaller
```

### Rodando a partir do código

Requer Python 3.10+ com tkinter e o [ffmpeg](https://ffmpeg.org/download.html) no PATH.

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
pip install -r requirements-opcional.txt   # opcional: Whisper offline e resumo com Claude
python main.py
```

### Testes

```bash
python -m pytest
```

### Gerar o executável manualmente

```bash
pyinstaller main.spec --noconfirm
```

O resultado fica em `dist/CaniveteDigital/`. No Windows, o `instalar.ps1` faz isso e ainda instala.

---

## Ideias para o futuro

- Download de playlists inteiras
- Escolha de qualidade do vídeo (hoje é sempre a melhor até 1080p)
- Escolha do idioma da transcrição na interface
- Histórico de downloads

### Veja mais

- [Portfólio](https://luizcarlos-cv.netlify.app/)
