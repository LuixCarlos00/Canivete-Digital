#!/usr/bin/env bash
# Instalador "um comando so" do Canivete Digital para Linux e macOS.
#
# Um comando so (sem baixar nada antes):
#   curl -fsSL https://raw.githubusercontent.com/LuixCarlos00/Canivete-Digital/main/instalar.sh | bash
# Com o projeto ja baixado:
#   bash instalar.sh
# Opcoes:
#   --desinstalar   remove o app (mantem seus downloads e transcricoes)
#   --sem-sistema   nao instala pacotes do sistema (python3-tk, ffmpeg...), so o app
#
# O que ele faz:
#   1. Instala o que faltar no sistema: Python 3 (com venv e tkinter) e ffmpeg (pede sua senha via sudo).
#   2. Copia o app para ~/.local/share/canivete-digital e cria um ambiente Python isolado nele.
#   3. Cria o comando "canivete-digital" e o atalho no menu de aplicativos / Area de Trabalho.
#
# Num terminal de pelo menos 78x24 a instalacao aparece numa tela desenhada (logo, canivete cuja
# lamina e a barra de progresso, lista de etapas). Em terminal menor ou com a saida redirecionada,
# cai no modo texto simples. A saida dos comandos (pip, apt...) vai para o arquivo de log.
#
# Compativel com o bash 3.2 do macOS: nada de array associativo, mapfile ou ${var,,}.
set -euo pipefail

REPOSITORIO="LuixCarlos00/Canivete-Digital"
NOME_ATALHO="Canivete Digital"
PASTA_APP="${CANIVETE_DIR:-$HOME/.local/share/canivete-digital}"
PASTA_BIN="$HOME/.local/bin"
LANCADOR="$PASTA_BIN/canivete-digital"
ARQUIVO_DESKTOP="$HOME/.local/share/applications/canivete-digital.desktop"
LOG="${TMPDIR:-/tmp}/canivete-digital-instalacao.log"

# ======================================================================= tela
TELA=0                 # 1 = tela desenhada ativa; 0 = modo texto
TELA_FINAL=0           # 1 = desenha o canivete aberto (instalacao concluida)
ETAPAS_CHAVE=(); ETAPAS_NOME=(); ETAPAS_PESO=(); ETAPAS_ESPERADO=(); ETAPAS_ESTADO=(); ETAPAS_DETALHE=()
N_ETAPAS=0
ATUAL=-1               # indice da etapa em andamento
INICIO_ETAPA=0
INICIO_GERAL=$SECONDS
GIRO=0
COLUNAS=80
AVISOS=(); N_AVISOS=0
TEMP_FONTE=""

# Cores: 256 cores quando o terminal suporta (degrade ciano -> roxo no logo); senao as 8 basicas.
R=$'\033[0m'
if [[ "$(tput colors 2>/dev/null || echo 8)" -ge 256 ]]; then
    LOGO_CORES=($'\033[1;38;5;51m' $'\033[1;38;5;45m' $'\033[1;38;5;39m' $'\033[1;38;5;63m' $'\033[1;38;5;99m' $'\033[1;38;5;135m')
    C_CABO=$'\033[1;38;5;196m'; C_CRUZ=$'\033[1;38;5;231m'; C_LAMINA=$'\033[38;5;252m'
    C_FERRAMENTA=$'\033[38;5;248m'; C_APAGADO=$'\033[38;5;242m'
else
    LOGO_CORES=($'\033[1;36m' $'\033[1;36m' $'\033[1;34m' $'\033[1;34m' $'\033[1;35m' $'\033[1;35m')
    C_CABO=$'\033[1;31m'; C_CRUZ=$'\033[1;37m'; C_LAMINA=$'\033[37m'; C_FERRAMENTA=$'\033[37m'; C_APAGADO=$'\033[2m'
fi
C_OK=$'\033[1;32m'; C_GIRO=$'\033[1;36m'; C_ERRO=$'\033[1;31m'; C_AVISO=$'\033[33m'; C_NEGRITO=$'\033[1m'

LOGO=(
    " ____     _     _   _  ___ __     __ _____  _____  _____ "
    "/ ___|   / \\   | \\ | ||_ _|\\ \\   / /| ____||_   _|| ____|"
    "| |      / _ \\  |  \\| | | |  \\ \\ / / |  _|    | |  |  _|  "
    "| |___  / ___ \\ | |\\  | | |   \\ V /  | |___   | |  | |___ "
    " \\____|/_/   \\_\\|_| \\_||___|   \\_/   |_____|  |_|  |_____|"
    "                   D  I  G  I  T  A  L                    "
)
LARGURA_LAMINA=36
GIROS=('|' '/' '-' '\')

# Imprime uma linha da tela e apaga o resto dela (sobra de um quadro anterior mais largo).
linha() { printf '%s\033[K\n' "$1"; }

repetir() { local s="" i; for ((i = 0; i < $1; i++)); do s+="$2"; done; printf '%s' "$s"; }

# Percentual geral: etapas concluidas pelo peso, mais a fracao da etapa atual. A fracao da etapa e
# uma ESTIMATA pelo tempo esperado (pip e apt nao dizem quanto falta), limitada a 90%: a barra nunca
# chega ao fim antes de a etapa terminar de verdade.
percentual() {
    local total=0 feito=0 i
    for ((i = 0; i < N_ETAPAS; i++)); do
        total=$((total + ETAPAS_PESO[i]))
        case "${ETAPAS_ESTADO[i]}" in ok|pulado) feito=$((feito + ETAPAS_PESO[i] * 1000)) ;; esac
    done
    if [[ "$ATUAL" -ge 0 && "${ETAPAS_ESTADO[ATUAL]}" == "andando" ]]; then
        local permil=$(( (SECONDS - INICIO_ETAPA) * 1000 / ETAPAS_ESPERADO[ATUAL] ))
        [[ "$permil" -gt 900 ]] && permil=900
        feito=$((feito + ETAPAS_PESO[ATUAL] * permil))
    fi
    [[ "$total" -eq 0 ]] && { echo 0; return; }
    echo $((feito / (total * 10)))
}

desenhar_canivete() {
    local pct=$1 n lamina
    n=$((pct * LARGURA_LAMINA / 100))
    lamina="$(repetir "$n" '=')"
    [[ "$n" -gt 0 ]] && lamina+=">"
    lamina="$lamina$(repetir $((LARGURA_LAMINA + 1 - ${#lamina})) ' ')"
    if [[ "$TELA_FINAL" -eq 1 ]]; then
        linha "${C_FERRAMENTA}          ___     __${R}"
        linha "     ${C_CABO}.---${C_FERRAMENTA}/ _/${C_CABO}----${C_FERRAMENTA}/ /${C_CABO}--.${R}"
    else
        linha ""
        linha "     ${C_CABO}.----------------.${R}"
    fi
    linha "     ${C_CABO}|  ${C_CRUZ}+${C_CABO}  CANIVETE   |${C_LAMINA}${lamina}${R} ${C_NEGRITO}$(printf '%3d%%' "$pct")${R}"
    if [[ "$TELA_FINAL" -eq 1 ]]; then
        linha "     ${C_CABO}'-----${C_FERRAMENTA}\\ \\${C_CABO}---${C_FERRAMENTA}\\__/${C_CABO}-'${R}"
        linha "            ${C_FERRAMENTA}\\_\\${R}"
    else
        linha "     ${C_CABO}'----------------'${R}"
        linha ""
    fi
}

desenhar_etapa() {
    local i=$1 marca nome detalhe pontos
    case "${ETAPAS_ESTADO[i]}" in
        ok)      marca="${C_OK}[ok]${R} " ;;
        andando) marca="${C_GIRO}[ ${GIROS[GIRO % 4]} ]${R}" ;;
        erro)    marca="${C_ERRO}[!!]${R} " ;;
        pulado)  marca="${C_AVISO}[--]${R} " ;;
        *)       marca="${C_APAGADO}[  ]${R} " ;;
    esac
    nome="${ETAPAS_NOME[i]}"
    detalhe="${ETAPAS_DETALHE[i]:0:34}"
    if [[ -n "$detalhe" ]]; then
        pontos="$(repetir $((30 - ${#nome})) '.')"
        linha "   $marca  $nome ${C_APAGADO}${pontos}${R} $detalhe"
    elif [[ "${ETAPAS_ESTADO[i]}" == "pendente" ]]; then
        linha "   $marca  ${C_APAGADO}${nome}${R}"
    else
        linha "   $marca  $nome"
    fi
}

desenhar() {
    [[ "$TELA" -eq 1 ]] || return 0
    GIRO=$((GIRO + 1))
    local i pct tempo
    pct=$( [[ "$TELA_FINAL" -eq 1 ]] && echo 100 || percentual )
    printf '\033[H'
    for ((i = 0; i < ${#LOGO[@]}; i++)); do linha "   ${LOGO_CORES[i]}${LOGO[i]}${R}"; done
    desenhar_canivete "$pct"
    linha ""
    for ((i = 0; i < N_ETAPAS; i++)); do desenhar_etapa "$i"; done
    linha ""
    if [[ "$N_AVISOS" -gt 0 ]]; then
        linha "   ${C_AVISO}AVISO: ${AVISOS[N_AVISOS - 1]:0:66}${R}"
    else
        linha ""
    fi
    tempo=$((SECONDS - INICIO_GERAL))
    # O caminho do log pode ser longo (TMPDIR do macOS em /var/folders/...): uma linha que quebra
    # empurraria o quadro inteiro para baixo, entao mostra so o final dele.
    local log="$LOG" cabe=$((COLUNAS - 36))
    [[ "${#log}" -gt "$cabe" ]] && log="...${log:$((${#log} - cabe + 3))}"
    linha "   ${C_APAGADO}Tempo $(printf '%02d:%02d' $((tempo / 60)) $((tempo % 60)))   |   Detalhes em $log${R}"
    printf '\033[J'
}

# Liga a tela se o terminal comporta; cada argumento e "chave|Nome|peso|segundos esperados".
tela_iniciar() {
    local item cols lin
    for item in "$@"; do
        IFS='|' read -r ETAPAS_CHAVE[N_ETAPAS] ETAPAS_NOME[N_ETAPAS] ETAPAS_PESO[N_ETAPAS] ETAPAS_ESPERADO[N_ETAPAS] <<<"$item"
        ETAPAS_ESTADO[N_ETAPAS]="pendente"; ETAPAS_DETALHE[N_ETAPAS]=""
        N_ETAPAS=$((N_ETAPAS + 1))
    done
    : >"$LOG"
    cols="$(tput cols 2>/dev/null || echo 0)"; lin="$(tput lines 2>/dev/null || echo 0)"
    if [[ -t 1 && "${TERM:-dumb}" != "dumb" && "$cols" -ge 78 && "$lin" -ge 24 ]]; then
        TELA=1; COLUNAS=$cols
        printf '\033[?25l\033[2J'   # esconde o cursor e limpa a tela
        desenhar
    fi
}

# Sai da tela desenhada e devolve o terminal ao normal, com o cursor abaixo do ultimo quadro.
tela_sair() {
    [[ "$TELA" -eq 1 ]] || return 0
    desenhar
    TELA=0
    printf '\033[?25h\n'
}

indice_da_etapa() {
    local i
    for ((i = 0; i < N_ETAPAS; i++)); do [[ "${ETAPAS_CHAVE[i]}" == "$1" ]] && { echo "$i"; return; }; done
    echo -1
}

passo_inicio() {
    ATUAL="$(indice_da_etapa "$1")"
    ETAPAS_ESTADO[ATUAL]="andando"; ETAPAS_DETALHE[ATUAL]=""
    INICIO_ETAPA=$SECONDS
    printf '\n==> %s\n' "${ETAPAS_NOME[ATUAL]}" >>"$LOG"
    if [[ "$TELA" -eq 1 ]]; then desenhar; else printf '\n\033[1;36m==> %s\033[0m\n' "${ETAPAS_NOME[ATUAL]}"; fi
}

passo_fim() {   # $1 = ok|pulado, $2 = texto opcional na frente da etapa
    ETAPAS_ESTADO[ATUAL]="$1"; ETAPAS_DETALHE[ATUAL]="${2:-}"
    [[ -n "${2:-}" ]] && ok "$2"
    desenhar
}

ok() {
    printf '    %s\n' "$1" >>"$LOG"
    if [[ "$TELA" -eq 1 ]]; then
        [[ "$ATUAL" -ge 0 ]] && ETAPAS_DETALHE[ATUAL]="$1"
        desenhar
    else
        printf '    \033[32m%s\033[0m\n' "$1"
    fi
}

aviso() {
    printf '    AVISO: %s\n' "$1" >>"$LOG"
    AVISOS[N_AVISOS]="$1"; N_AVISOS=$((N_AVISOS + 1))
    if [[ "$TELA" -eq 1 ]]; then desenhar; else printf '    \033[33mAVISO: %s\033[0m\n' "$1"; fi
}

erro() {
    printf 'ERRO: %s\n' "$1" >>"$LOG"
    if [[ "$ATUAL" -ge 0 && "${ETAPAS_ESTADO[ATUAL]:-}" == "andando" ]]; then ETAPAS_ESTADO[ATUAL]="erro"; fi
    tela_sair
    printf '\n\033[1;31mERRO: %s\033[0m\n' "$1" >&2
    if [[ -s "$LOG" ]]; then
        printf '\nUltimas linhas do log (%s):\n' "$LOG" >&2
        tail -n 15 "$LOG" >&2
    fi
    exit 1
}

# Roda um comando. Na tela: saida no log e o marcador da etapa girando enquanto ele trabalha.
# "</dev/null": via "curl | bash" a entrada padrao E o resto deste script; um comando que lesse
# dela consumiria o instalador ou ficaria esperando resposta.
rodar() {
    printf '$ %s\n' "$*" >>"$LOG"
    if [[ "$TELA" -eq 0 ]]; then "$@" </dev/null; return; fi
    "$@" >>"$LOG" 2>&1 </dev/null &
    local pid=$! st=0
    while kill -0 "$pid" 2>/dev/null; do desenhar; sleep 0.15; done
    wait "$pid" || st=$?
    desenhar
    return "$st"
}

ao_sair() {
    local st=$?
    [[ -n "$TEMP_FONTE" ]] && rm -rf "$TEMP_FONTE"
    if [[ "$TELA" -eq 1 ]]; then
        [[ "$ATUAL" -ge 0 && "${ETAPAS_ESTADO[ATUAL]}" == "andando" ]] && ETAPAS_ESTADO[ATUAL]="erro"
        tela_sair
        [[ "$st" -ne 0 ]] && printf '\033[1;31mA instalacao parou (codigo %s). Detalhes em %s\033[0m\n' "$st" "$LOG" >&2
    fi
    printf '\033[?25h'   # garante o cursor de volta, ate em Ctrl+C
}
trap ao_sair EXIT
trap 'exit 130' INT TERM

# ================================================================== utilitarios
etapa() { printf '\n\033[1;36m==> %s\033[0m\n' "$1"; }   # so no modo texto (desinstalar)

pasta_desktop() {
    if command -v xdg-user-dir >/dev/null 2>&1; then xdg-user-dir DESKTOP; else echo "$HOME/Desktop"; fi
}

# Nome usado ate 2026-11 ("Analisador YouTube"): removido para nao ficar atalho duplicado.
remover_versao_antiga() {
    local antiga="$HOME/.local/share/analisador-youtube"
    rm -f "$PASTA_BIN/analisador-youtube" "$HOME/.local/share/applications/analisador-youtube.desktop" \
          "$(pasta_desktop)/analisador-youtube.desktop" "$HOME/Desktop/Analisador YouTube.command"
    if [[ -d "$antiga" ]]; then
        rm -rf "$antiga"
        ok "Versao antiga (Analisador YouTube) removida"
    fi
}

desinstalar() {
    etapa "Desinstalando $NOME_ATALHO"
    rm -rf "$PASTA_APP" "$LANCADOR" "$ARQUIVO_DESKTOP" \
           "$(pasta_desktop)/canivete-digital.desktop" "$HOME/Desktop/$NOME_ATALHO.command"
    remover_versao_antiga
    ok "Removido. Seus videos, audios, transcricoes e documentos foram mantidos."
}

SEM_SISTEMA=0
for arg in "$@"; do
    case "$arg" in
        --desinstalar) desinstalar; exit 0 ;;
        --sem-sistema) SEM_SISTEMA=1 ;;
        *) erro "Opcao desconhecida: $arg" ;;
    esac
done

# ------------------------------------------------------------ pacotes do sistema
python_ok() {
    command -v python3 >/dev/null 2>&1 &&
    python3 -c 'import sys, tkinter, venv, ensurepip; sys.exit(sys.version_info < (3, 10))' >/dev/null 2>&1
}

# Nomes dos pacotes em cada gerenciador. O do ffmpeg so e pedido quando nao ha nenhum ffmpeg:
# pedir "ffmpeg" com outro ja instalado (ex.: Fedora com RPM Fusion) gera conflito e aborta.
PKGS_PYTHON=()
PKG_FFMPEG=""
descobrir_pacotes() {
    if [[ "$(uname)" == "Darwin" ]]; then
        command -v brew >/dev/null 2>&1 || erro "Instale o Homebrew (https://brew.sh) e rode de novo."
        PKGS_PYTHON=(python python-tk); PKG_FFMPEG=ffmpeg
    elif command -v apt-get >/dev/null 2>&1; then
        PKGS_PYTHON=(python3 python3-venv python3-pip python3-tk); PKG_FFMPEG=ffmpeg
    elif command -v dnf >/dev/null 2>&1; then
        PKGS_PYTHON=(python3 python3-tkinter); PKG_FFMPEG=ffmpeg-free
    elif command -v pacman >/dev/null 2>&1; then
        PKGS_PYTHON=(python tk); PKG_FFMPEG=ffmpeg
    elif command -v zypper >/dev/null 2>&1; then
        PKGS_PYTHON=(python3 python3-tk); PKG_FFMPEG=ffmpeg
    else
        erro "Gerenciador de pacotes nao reconhecido. Instale Python 3 (com tkinter e venv) e ffmpeg manualmente."
    fi
}

# "sudo -n": com a tela ativa, o sudo nao pode pedir senha (baguncaria o desenho). A senha e pedida
# uma vez antes da tela (ver "preparar_sudo") e mantida valida em segundo plano.
SUDO=""
preparar_sudo() {
    [[ "$(id -u)" -eq 0 || "$(uname)" == "Darwin" ]] && return 0
    printf '\nO instalador vai instalar pacotes do sistema e precisa da sua senha (sudo).\n'
    sudo -v </dev/tty || erro "Sem a senha do sudo nao da para instalar os pacotes do sistema."
    SUDO="sudo -n"
    # Renova a senha a cada 50 s enquanto o instalador roda: o apt pode passar dos 15 min do sudo.
    ( while kill -0 $$ 2>/dev/null; do sudo -n true; sleep 50; done ) >/dev/null 2>&1 &
}

# Instala os pacotes recebidos; o codigo de saida e o do gerenciador (quem chama decide se aborta).
instalar_pacotes() {
    ok "Instalando $*"
    if [[ "$(uname)" == "Darwin" ]]; then
        rodar brew install "$@"
    elif command -v apt-get >/dev/null 2>&1; then
        # Um repositorio de terceiro quebrado faz o update falhar; a lista atual costuma bastar.
        rodar $SUDO apt-get update || aviso "apt-get update falhou; tentando com a lista atual."
        ok "Instalando $*"
        # Lock::Timeout: espera ate 5 min a atualizacao automatica do sistema liberar o apt,
        # em vez de falhar na hora.
        rodar $SUDO env DEBIAN_FRONTEND=noninteractive \
            apt-get install -y -o DPkg::Lock::Timeout=300 "$@"
    elif command -v dnf >/dev/null 2>&1; then
        rodar $SUDO dnf install -y "$@"
    elif command -v pacman >/dev/null 2>&1; then
        rodar $SUDO pacman -S --needed --noconfirm "$@"
    else
        rodar $SUDO zypper --non-interactive install "$@"
    fi
}

baixar_fonte() {   # $1 = pasta de destino
    curl -fsSL "https://github.com/$REPOSITORIO/archive/refs/heads/main.tar.gz" | tar -xz -C "$1"
}

# ======================================================================= main
# Rodando via "curl | bash" nao existe arquivo do script: o projeto e baixado do GitHub.
ORIGEM=""
PRECISA_FONTE=1
if [[ -n "${BASH_SOURCE[0]:-}" && -f "$(dirname "${BASH_SOURCE[0]}")/main.py" ]]; then
    ORIGEM="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
    PRECISA_FONTE=0
fi

PRECISA_PYTHON=0; python_ok || PRECISA_PYTHON=1
PRECISA_FFMPEG=0; command -v ffmpeg >/dev/null 2>&1 || PRECISA_FFMPEG=1
[[ "$PRECISA_PYTHON" -eq 1 && "$SEM_SISTEMA" -eq 1 ]] &&
    erro "Falta Python 3.10+ com tkinter/venv (rode sem --sem-sistema para instalar)."
if [[ "$SEM_SISTEMA" -eq 0 && $((PRECISA_PYTHON + PRECISA_FFMPEG)) -gt 0 ]]; then
    descobrir_pacotes
    preparar_sudo
fi

# Pesos = quanto da barra cada etapa ocupa; segundos = estimativa para a barra andar dentro dela.
ETAPAS=()
[[ "$PRECISA_FONTE" -eq 1 ]] && ETAPAS+=("fonte|Baixando o codigo do GitHub|5|15")
ETAPAS+=(
    "python|Python 3 e tkinter|10|90"
    "ffmpeg|ffmpeg (audio e video)|20|120"
    "programa|Copiando o programa|5|3"
    "bibliotecas|Bibliotecas Python|50|150"
    "atalhos|Atalhos e menu|10|3"
)
tela_iniciar "${ETAPAS[@]}"

if [[ "$PRECISA_FONTE" -eq 1 ]]; then
    passo_inicio fonte
    TEMP_FONTE="$(mktemp -d)"
    rodar baixar_fonte "$TEMP_FONTE" || erro "Nao consegui baixar o codigo do GitHub (verifique a internet)."
    ORIGEM="$(find "$TEMP_FONTE" -mindepth 1 -maxdepth 1 -type d | head -n1)"
    passo_fim ok "baixado"
fi

passo_inicio python
if [[ "$PRECISA_PYTHON" -eq 0 ]]; then
    passo_fim ok "ja instalado"
else
    instalar_pacotes "${PKGS_PYTHON[@]}" || erro "Nao consegui instalar o Python pelo gerenciador de pacotes."
    python_ok || erro "Python 3.10+ com tkinter/venv continua indisponivel (sua distribuicao pode ter um Python antigo demais)."
    passo_fim ok "instalado"
fi

# Sem ffmpeg o app abre e baixa videos/PDFs; so converter audio/video fica indisponivel.
# Por isso a falha vira aviso: rodar o instalador de novo tenta instalar so o que falta.
passo_inicio ffmpeg
FFMPEG_FALTANDO=0
if [[ "$PRECISA_FFMPEG" -eq 0 ]]; then
    passo_fim ok "ja instalado"
elif [[ "$SEM_SISTEMA" -eq 1 ]]; then
    FFMPEG_FALTANDO=1
    aviso "ffmpeg ausente: transcrever e converter audio/video nao vao funcionar (--sem-sistema)."
    passo_fim pulado "pulado"
else
    instalar_pacotes "$PKG_FFMPEG" || true
    if command -v ffmpeg >/dev/null 2>&1; then
        passo_fim ok "instalado"
    else
        FFMPEG_FALTANDO=1
        aviso "Nao consegui instalar o ffmpeg; rode o instalador de novo depois."
        passo_fim pulado "falhou (o resto continua)"
    fi
fi

passo_inicio programa
mkdir -p "$PASTA_APP"
rm -rf "$PASTA_APP/analisador"
cp -R "$ORIGEM/analisador" "$ORIGEM/main.py" "$ORIGEM/requirements.txt" "$PASTA_APP/"
passo_fim ok "pronto"

passo_inicio bibliotecas
if [[ ! -x "$PASTA_APP/.venv/bin/python" ]]; then
    ok "Criando ambiente isolado"
    rodar python3 -m venv "$PASTA_APP/.venv" || erro "Nao consegui criar o ambiente Python isolado."
fi
ok "Atualizando o pip"
rodar "$PASTA_APP/.venv/bin/python" -m pip install --upgrade pip --quiet --disable-pip-version-check ||
    erro "Nao consegui atualizar o pip."
ok "Baixando bibliotecas"
rodar "$PASTA_APP/.venv/bin/python" -m pip install -r "$PASTA_APP/requirements.txt" --quiet --disable-pip-version-check ||
    erro "Nao consegui instalar as bibliotecas Python."

# O app compara esse commit com o da branch main no GitHub para saber se ha versao nova.
commit=""
if [[ -d "$ORIGEM/.git" ]] && command -v git >/dev/null 2>&1; then
    commit="$(git -C "$ORIGEM" rev-parse HEAD 2>/dev/null || true)"
fi
if [[ -z "$commit" ]]; then
    commit="$(curl -fsSL -H 'Accept: application/vnd.github+json' -H 'User-Agent: Canivete Digital' \
        "https://api.github.com/repos/$REPOSITORIO/commits/main" 2>/dev/null | python3 -c \
        'import sys, json; print(json.load(sys.stdin).get("sha", ""))' 2>/dev/null || true)"
fi
if [[ -n "$commit" ]]; then
    printf '{"commit":"%s","repositorio":"%s","atualizado_em":"%s"}\n' \
        "$commit" "$REPOSITORIO" "$(date -u +%Y-%m-%dT%H:%M:%SZ)" > "$PASTA_APP/versao.json"
fi
passo_fim ok "instaladas"

passo_inicio atalhos
# So agora, com o app novo funcionando, a versao antiga sai: se algo falhar antes, ela continua usavel.
remover_versao_antiga
mkdir -p "$PASTA_BIN"
cat > "$LANCADOR" <<EOF
#!/usr/bin/env bash
exec "$PASTA_APP/.venv/bin/python" "$PASTA_APP/main.py" "\$@"
EOF
chmod +x "$LANCADOR"

if [[ "$(uname)" == "Darwin" ]]; then
    mkdir -p "$HOME/Desktop"
    printf '#!/bin/bash\n"%s"\n' "$LANCADOR" > "$HOME/Desktop/$NOME_ATALHO.command"
    chmod +x "$HOME/Desktop/$NOME_ATALHO.command"
    passo_fim ok "na Mesa"
else
    mkdir -p "$(dirname "$ARQUIVO_DESKTOP")"
    cat > "$ARQUIVO_DESKTOP" <<EOF
[Desktop Entry]
Type=Application
Name=$NOME_ATALHO
Comment=Baixar videos e audios do YouTube, transcrever falas e converter PDFs
Exec="$LANCADOR"
Icon=$PASTA_APP/analisador/assets/icone.png
Terminal=false
Categories=AudioVideo;Office;Utility;
EOF
    chmod +x "$ARQUIVO_DESKTOP"
    DESKTOP_DIR="$(pasta_desktop)"
    if [[ -d "$DESKTOP_DIR" ]]; then
        cp "$ARQUIVO_DESKTOP" "$DESKTOP_DIR/"
        # GNOME so permite abrir atalhos da Area de Trabalho marcados como confiaveis.
        gio set "$DESKTOP_DIR/canivete-digital.desktop" metadata::trusted true 2>/dev/null || true
        passo_fim ok "menu e Area de Trabalho"
    else
        passo_fim ok "menu de aplicativos"
    fi
fi

# Final: o canivete abre por completo com as ferramentas para fora.
ATUAL=-1
TELA_FINAL=1
tela_sair

printf '\n\033[1;32m  Pronto! Abra "%s" pelo menu de aplicativos ou pela Area de Trabalho.\033[0m\n' "$NOME_ATALHO"
printf '  Instalado em: %s\n  Comando no terminal: %s\n' "$PASTA_APP" "$LANCADOR"
case ":$PATH:" in
    *":$PASTA_BIN:"*) ;;
    *) printf '  Dica: adicione %s ao PATH para usar o comando "canivete-digital".\n' "$PASTA_BIN" ;;
esac
for ((i = 0; i < N_AVISOS; i++)); do printf '  \033[33mAVISO: %s\033[0m\n' "${AVISOS[i]}"; done
if [[ "$FFMPEG_FALTANDO" -eq 1 ]]; then
    printf '  \033[33mSem o ffmpeg, transcrever e converter audio/video ficam indisponiveis.\033[0m\n'
fi
