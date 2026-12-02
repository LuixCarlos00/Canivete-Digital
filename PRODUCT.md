# Product

<!-- impeccable:product-schema 1 -->

## Platform

desktop (Tkinter/ttk, Python). Roda principalmente no Windows 10/11; também Linux e macOS.

## Users
Público misto: pessoas leigas (família, colegas sem formação em TI) e pessoas técnicas usam o mesmo app.
Na tela, o texto é do dia a dia; o detalhe técnico (codec, CRF, AES-256, DPI) fica disponível sob demanda,
num ícone (i) ao lado do controle.

## Product Purpose
"Canivete Digital": várias ferramentas pequenas do dia a dia num só programa, que funcionam no computador
do usuário. Baixar vídeos/áudios do YouTube, editar vídeos/áudios locais (extrair áudio, comprimir, cortar),
transcrever falas em texto (e resumir), ferramentas de PDF, conversão/compressão de imagens e utilitários
(QR Code, texto, senha). Sucesso = a pessoa encontra a ferramenta, entende as opções e conclui a tarefa
sem ajuda.

## Operating Context
- Usado em sessões curtas e pontuais: abre, faz uma tarefa, fecha.
- Arquivos gerados vão para `Downloads/Canivete Digital/<subpasta>`; originais nunca são alterados.
- Tarefas longas (download, transcrição, compressão) rodam em segundo plano com progresso e Cancelar.

## Capabilities and Constraints
- Interface em Tkinter/ttk (tema "clam" com cores próprias); sem dependências de UI externas.
- Modo claro e escuro, alternáveis.
- Funciona offline, exceto YouTube, transcrição pelo Google e resumo pelo Claude.
- Recursos opcionais (faster-whisper, anthropic) podem não estar instalados; a tela avisa como instalar.
- Linguagem da interface: português do Brasil.

## Brand Commitments
- Nome: "Canivete Digital"; ícone de canivete em `analisador/assets/`.

## Product Principles
1. Uma ferramenta por tela: cada tarefa tem nome próprio e é achada em um clique, sem sub-escolhas escondidas.
2. Texto curto na tela, explicação no (i): ninguém precisa ler para usar, mas quem quiser entende.
3. Nunca perder trabalho: originais intocados, nada sobrescrito, cancelamento seguro.
4. Erros em português claro, dizendo o que fazer.

## Accessibility & Inclusion
Sem requisito formal registrado. Explicações do (i) também devem abrir por clique (não só ao passar o mouse).
