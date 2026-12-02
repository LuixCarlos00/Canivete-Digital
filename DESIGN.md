---
name: Canivete Digital
description: Ferramentas do dia a dia num só programa desktop — sóbrio, direto, uma ferramenta por tela.
colors:
  # Tema escuro (padrão ao abrir)
  escuro-painel: "#16191D"
  escuro-lateral: "#1E2227"
  escuro-lateral-hover: "#262B32"
  escuro-lateral-selecao: "#22324D"
  escuro-texto: "#E6E9ED"
  escuro-suave: "#9AA3AD"
  escuro-destaque: "#4C8DF6"
  escuro-botao: "#2F6BD8"
  escuro-botao-ativo: "#2A5FC4"
  escuro-menu-ativo: "#8DB6FF"
  escuro-borda: "#2F353C"
  escuro-campo: "#101316"
  escuro-selecao: "#22324D"
  escuro-perigo: "#E5484D"
  # Tema claro
  claro-painel: "#FFFFFF"
  claro-lateral: "#F2F4F7"
  claro-lateral-hover: "#E6EAF0"
  claro-lateral-selecao: "#DCE6F9"
  claro-texto: "#1B1F24"
  claro-suave: "#5B6470"
  claro-destaque: "#2563EB"
  claro-botao: "#2563EB"
  claro-botao-ativo: "#1D4ED8"
  claro-menu-ativo: "#1D4ED8"
  claro-borda: "#D8DDE3"
  claro-campo: "#FFFFFF"
  claro-selecao: "#DBE7FD"
  claro-perigo: "#C62828"
  dica-fundo: "#1B1F24"
  dica-texto: "#F3F4F6"
typography:
  titulo:
    fontFamily: "Segoe UI (Windows) / fonte padrão do sistema"
    fontSize: "16pt"
    fontWeight: 700
  marca:
    fontFamily: "Segoe UI / sistema"
    fontSize: "12pt"
    fontWeight: 700
  secao:
    fontFamily: "Segoe UI / sistema"
    fontSize: "10pt"
    fontWeight: 700
  corpo:
    fontFamily: "Segoe UI / sistema"
    fontSize: "10pt"
    fontWeight: 400
  menu:
    fontFamily: "Segoe UI / sistema"
    fontSize: "10pt"
    fontWeight: 400
  grupo-menu:
    fontFamily: "Segoe UI / sistema"
    fontSize: "8pt"
    fontWeight: 700
  pequeno:
    fontFamily: "Segoe UI / sistema"
    fontSize: "9pt"
    fontWeight: 400
rounded:
  nenhum: "0px"
spacing:
  xs: "4px"
  sm: "8px"
  md: "12px"
  lg: "16px"
  xl: "18px"
  margem-tela: "28px"
  topo-tela: "24px"
components:
  botao-principal:
    backgroundColor: "{colors.escuro-botao}"
    textColor: "#FFFFFF"
    typography: "{typography.secao}"
    padding: "8px 24px"
  botao-principal-hover:
    backgroundColor: "{colors.escuro-botao-ativo}"
  botao-secundario:
    backgroundColor: "{colors.escuro-painel}"
    textColor: "{colors.escuro-texto}"
    padding: "6px 14px"
  botao-pequeno:
    typography: "{typography.pequeno}"
    padding: "3px 10px"
  botao-perigo:
    backgroundColor: "{colors.escuro-perigo}"
    textColor: "#FFFFFF"
  menu-lateral:
    backgroundColor: "{colors.escuro-lateral}"
    width: "250px"
  item-menu-ativo:
    backgroundColor: "{colors.escuro-lateral-selecao}"
    textColor: "{colors.escuro-menu-ativo}"
  icone-info:
    size: "17px"
  campo:
    backgroundColor: "{colors.escuro-campo}"
    textColor: "{colors.escuro-texto}"
    padding: "6px"
---

# Canivete Digital — sistema visual

Fonte da verdade no código: `analisador/gui_componentes.py` (`PALETAS`) e `analisador/gui.py`
(`_configurar_fontes`, `_aplicar_tema`, `_nova_pagina`). Este arquivo descreve o padrão; se o código
mudar, este arquivo muda junto.

## Overview

App desktop (Tkinter/ttk, tema "clam" recolorido) de **operação**: a pessoa abre, faz uma tarefa e
fecha. O visual é sóbrio e previsível — neutros e **uma única cor de destaque** (azul) reservada para
o que é clicável, selecionado ou em foco. Público misto (leigos e técnicos): a tela fala a língua do
dia a dia e o detalhe técnico mora no ícone (i). Abre no **modo escuro**; o claro é alternável.

## Colors

- **Restrito por princípio.** Neutros para fundo, texto e bordas; o azul só em: botão principal,
  link ("Salvo em"), item ativo do menu, foco e barra de progresso. Vermelho só no botão Cancelar.
- **Duas camadas neutras:** `painel` (conteúdo) e `lateral` (menu), levemente diferentes.
- **Contraste mínimo 4,5:1** para todo texto (verificado): por isso o fundo do botão principal
  (`botao`) e o texto do item ativo (`menu-ativo`) são tons separados do `destaque` no tema escuro.
- Os dois temas têm **exatamente as mesmas chaves** (há teste para isso). Cor nova = chave nova nas
  duas paletas.

## Typography

Uma família só (Segoe UI no Windows, padrão do sistema no Linux/macOS), sem fonte decorativa.
Escala curta: título da tela 16 negrito → seção/rótulo 10 negrito → corpo 10 → pequeno 9 →
cabeçalho de grupo do menu 8 negrito em MAIÚSCULAS. Ênfase por peso, nunca por cor extra.

## Layout

```
┌ menu lateral (250px) ┬ tela da ferramenta ───────────────────────────┐
│ marca                │ Título (16 negrito)  (i)                       │
│ ▶ GRUPO   [1 ativa]  │ Resumo de uma linha (suave)                    │
│ ▼ GRUPO              │                                                │
│    Ferramenta        │ [Escolher arquivos...]                         │
│    Ferramenta · 45%  │ ┌ lista (arrastar aqui) ───────────────────┐   │
│                      │ └──────────────────────────────────────────┘   │
│                      │ Opção (i)  ( ) a  ( ) b                        │
│                      │ Salvo em: Downloads › … | progresso [Cancelar] │
│                      │                              [Botão principal] │
├──────────────────────┴────────────────────────────────────────────────┤
│ rodapé geral: "Pronto." / "Em andamento: …"   [Modo claro][Atualizar](i)│
└───────────────────────────────────────────────────────────────────────┘
```

- Margem lateral do conteúdo 28px, topo 24px. Grupos de controles: 12–18px entre si; mais espaço
  acima de um rótulo de seção do que abaixo.
- **Uma ferramenta por tela.** Nada de sub-escolhas escondendo ferramentas inteiras.
- O menu tem rolagem quando a janela é baixa. Janela mínima 920×640.

## Elevation & Depth

Plano: sem sombras. Separação por cor de camada (painel × lateral) e linhas de 1px na cor `borda`
(divisória do menu, linha acima do rodapé). A única "camada" flutuante é o balão do (i).

## Shapes

Cantos retos (o "clam" não arredonda). Bordas de 1px; foco e "solte aqui" acendem a borda em azul
(2px na lista durante o arrastar).

## Components

- **Molde de tela** (`Aplicacao._nova_pagina`): título + (i) com a explicação completa + resumo de
  uma linha + corpo + barra inferior. Na barra: "Salvo em: …" clicável (abre a pasta) à esquerda,
  **um** botão principal à direita (`_acao`). Enquanto a ferramenta trabalha, o "Salvo em" dá lugar à
  barra de progresso, ao texto do andamento e ao Cancelar.
- **Ícone (i)** (`gui_componentes.Info`): círculo preenchido com "i", 17px, desenhado (não é emoji).
  Abre ao passar o mouse, ao focar pelo Tab e ao clicar (fica aberto; Esc fecha). Texto do balão:
  o que é, quando usar e, se houver, o detalhe técnico no fim.
- **Lista de arquivos** (`ListaDeItens`): rolagem, Remover selecionados/Limpar, contador ("3 arquivos")
  e **estado vazio que ensina** ("Clique em Escolher arquivos… / Você também pode arrastar…").
  Aceita arrastar arquivos e pastas (`_soltar_na_lista`).
- **Menu lateral:** grupos recolhíveis, **todos fechados ao abrir** o app (tela de boas-vindas). Seta
  desenhada (▶ fechado, ▼ aberto). Grupo fechado com ferramenta trabalhando mostra "1 ativa".
  Item em andamento mostra o percentual ("Nome · 45%").
- **Botões:** principal (azul, negrito, um por tela), secundário (contorno), pequeno (ações de lista),
  perigo (Cancelar). Todos com estados hover, pressionado, desabilitado e foco.
- **Rodapé geral:** mensagens curtas ("Texto copiado.") e o resumo do que está rodando; tema e
  Atualizar à direita.

## Do's and Don'ts

- **Faça:** texto curto e do dia a dia na tela; o técnico vai no (i).
- **Faça:** nomear o botão principal pelo que ele faz ("Comprimir", "Gerar QR Code"), nunca "OK"/"Processar".
- **Faça:** toda lista com estado vazio explicando o próximo passo e com arrastar-e-soltar.
- **Faça:** toda opção que não é óbvia com (i) ao lado do rótulo.
- **Não faça:** numerar seções ("1.", "2."), rótulo acima de título, emoji/caractere Unicode como ícone,
  sombras, cantos arredondados, cor de destaque em coisa não clicável.
- **Não faça:** janela modal para escolher opções que cabem na própria tela (ex.: o resumo abre inline).
- **Não faça:** travar o app inteiro durante uma tarefa — só a tela da ferramenta que está trabalhando.
