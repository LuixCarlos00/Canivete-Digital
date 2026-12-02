# Canivete Digital — regras do projeto

App desktop em Python/Tkinter. Produto: `PRODUCT.md`. Sistema visual: `DESIGN.md`.
Estas regras valem para qualquer código novo; `tests/test_padrao.py` e `tests/test_gui_layout.py`
verificam as de tela.

## Comandos

```bash
.venv/bin/python -m pytest -q                    # testes (os de janela pulam sem display)
xvfb-run -a .venv/bin/python -m pytest -q         # com janela, em máquina sem tela
.venv/bin/python -m pyflakes analisador tests     # lint
.venv/bin/python main.py                          # abrir o app
```

## Tela (ver DESIGN.md)

1. **Ferramenta nova = tela nova no menu.** Registre em `_paginas_<grupo>()` do mixin do grupo
   (`gui_paginas_midia.py`, `gui_paginas_texto.py`, `gui_paginas_documentos.py`,
   `gui_paginas_pdf_avancado.py`) e monte com
   `self._nova_pagina(chave, titulo, resumo, ajuda, pasta=...)`. Nunca esconda uma ferramenta dentro
   de outra com Radiobutton.
2. **Toda tela tem:** título, resumo de UMA linha em linguagem do dia a dia, (i) com a explicação
   completa (`ajuda`), e exatamente **um** botão principal via `self._acao(pg, "Verbo", comando)`.
   O texto do botão diz a ação ("Comprimir"), nunca "OK"/"Processar".
3. **Opção não óbvia ganha (i):** use `self._rotulo(pai, "Rótulo", "explicação")`. Texto técnico
   (CRF, AES, DPI) só dentro do (i).
4. **Toda lista** é criada com `self._nova_lista(..., vazio="frase que ensina o próximo passo")` e
   aceita arrastar com `self._soltar_na_lista(lista, extensoes)`.
5. **Trabalho demorado** roda com `self._iniciar_tarefa(tarefa, trabalho)` (trava só a própria tela,
   mostra progresso/Cancelar no rodapé dela). Progresso com `self._progresso_em_lote(...)`.
   Nunca trave o app inteiro; nunca chame `_finalizar_tarefa` dentro do trabalho (o
   `_iniciar_tarefa` já faz isso no fim, mesmo com erro).
6. **Widgets só na thread principal:** dentro do trabalho, toque na tela apenas via `self._na_ui(func, *args)`.
   Leia variáveis Tk (`StringVar.get()`) no clique, antes de iniciar a thread.
7. **Cores só da paleta** (`gui_componentes.PALETAS`), mesmas chaves nos dois temas; texto com
   contraste ≥ 4,5:1. Widget tk "clássico" (Listbox, Text, Canvas) precisa ser recolorido em
   `_aplicar_tema` (registre em `_listas`, `_textos` ou `_com_tema_proprio`).
8. Proibido: numerar seções ("1.", "2."), emoji/Unicode como ícone, sombras, cantos arredondados,
   janela modal para opções que cabem na tela.

## Código

1. **Lógica fora da tela:** regras de negócio em módulos sem Tkinter (`ferramentas_*.py`,
   `downloader.py`, `transcriber.py`, `utilitarios.py`...). A tela só lê opções, chama e mostra.
2. **Funções de trabalho** recebem `ao_progredir(percentual)` e `verificar_cancelamento()` opcionais
   e levantam uma exceção própria com mensagem em português claro para o usuário
   (`ErroDocumento`, `ErroImagem`, `ErroMidia`...). Cancelamento = `ConversaoCancelada`/`DownloadCancelado`.
3. **Lotes** usam `ProcessadorEmLote` (`lote.py`) ou o mesmo contrato: um arquivo ruim vira falha e
   o lote continua; o cancelamento leva junto o que já foi salvo.
4. **Nunca perder trabalho:** gere na pasta temporária (`pasta_temporaria`) e só mova com
   `mover_sem_sobrescrever` quando completo. Originais nunca são alterados.
5. **Saídas** em `config.PASTA_*` (dentro de `Downloads/Canivete Digital/`). Pasta nova = constante
   nova em `config.py`.
6. **Dependências externas injetáveis** (ffmpeg, rede, bibliotecas pesadas) para testar sem elas;
   import tardio de biblioteca opcional, com mensagem de como instalar.
7. **Testes pytest para todo módulo novo:** caso normal, de erro e extremo. Teste de janela usa a
   fixture `app` de `tests/test_gui_layout.py` (pula sem display). Nada de escrever na pasta
   Downloads real nos testes: use `tmp_path`.
8. Nomes em português, docstring em toda função pública (descrição, Args, Returns, Raises),
   comentário explica o porquê, não o óbvio.

## Commit

- Formato **Conventional Commits em português**: `feat: ...`, `fix(escopo): ...`, `refactor: ...`,
  `test: ...`, `docs: ...`. Assunto curto no imperativo/presente; corpo em tópicos dizendo o quê e por quê.
- **Sem linha de coautoria do Claude** (`Co-Authored-By`): o autor é o dono do repositório.
- Um assunto por commit; rode os testes antes de commitar.
