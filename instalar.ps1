<#
.SYNOPSIS
    Instalador "um comando so" do Canivete Digital para Windows.

.DESCRIPTION
    1. Baixa o codigo do GitHub (se o script foi rodado fora da pasta do projeto).
    2. Instala o Python (se faltar) - via winget ou instalador oficial do python.org.
    3. Copia o app para %LOCALAPPDATA%\Programs\CaniveteDigital, cria nele um ambiente
       Python isolado com as dependencias e baixa o ffmpeg para dentro dele.
    4. Cria atalhos na Area de Trabalho e no Menu Iniciar e registra em "Aplicativos instalados".

    O atalho abre o app pelo pythonw.exe (Python oficial, assinado digitalmente) em vez de um
    .exe gerado na hora: o Controle Inteligente de Aplicativos do Windows 11 e politicas de
    empresa (AppLocker/WDAC) bloqueiam executaveis sem assinatura nem reputacao.

    Numa janela de pelo menos 78x26 a instalacao aparece numa tela desenhada: logo, um canivete
    cuja lamina e a barra de progresso e a lista de etapas. Em janela menor, no PowerShell ISE ou
    com a saida redirecionada, cai no modo texto simples. A saida dos programas (pip, curl...) vai
    para %TEMP%\CaniveteDigital-instalacao.log.

    Com -GerarPortatil (uso do desenvolvedor), tambem gera dist\CaniveteDigital-windows.zip,
    uma versao .exe portatil feita com PyInstaller.

    Nao precisa de administrador: tudo e instalado na pasta do usuario.

.EXAMPLE
    # Sem baixar nada antes (um comando so, no PowerShell):
    irm https://raw.githubusercontent.com/LuixCarlos00/Canivete-Digital/main/instalar.ps1 | iex

    # Com o projeto ja baixado: duplo clique em instalar.bat

    # Desinstalar:
    powershell -ExecutionPolicy Bypass -File instalar.ps1 -Desinstalar

    # Gerar tambem o .exe portatil (.zip) para distribuir:
    powershell -ExecutionPolicy Bypass -File instalar.ps1 -GerarPortatil
#>
param([switch]$Desinstalar, [switch]$GerarPortatil)

# Via "irm | iex" o script roda no escopo da janela do usuario: guardamos as preferencias
# para restaura-las no final e nao alterar o comportamento do PowerShell dele.
$PreferenciasOriginais = @{ Erro = $ErrorActionPreference; Progresso = $ProgressPreference }
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'   # deixa o Invoke-WebRequest muito mais rapido
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12

$NomeApp         = 'CaniveteDigital'
$NomeAtalho      = 'Canivete Digital'
$Repositorio     = 'LuixCarlos00/Canivete-Digital'
$VersaoPython    = '3.12.8'
# ffmpeg: build "essentials" do gyan.dev. O espelho oficial no GitHub e servido por CDN; o servidor
# do gyan.dev entregou ~150 KB/s em teste de 2026-12 (o zip de ~120 MB levava mais de 10 minutos).
$RepositorioFfmpeg = 'GyanD/codexffmpeg'
$UrlFfmpegReserva  = 'https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip'
# Ferramentas do proprio Windows 10 1803+. Caminho completo: o tar do Git for Windows (GNU) nao le .zip.
$CurlWindows     = Join-Path $env:SystemRoot 'System32\curl.exe'
$TarWindows      = Join-Path $env:SystemRoot 'System32\tar.exe'
$PastaInstalacao = Join-Path $env:LOCALAPPDATA "Programs\$NomeApp"
$ChaveRegistro   = "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\$NomeApp"
$Atalhos = @(
    (Join-Path ([Environment]::GetFolderPath('Desktop'))  "$NomeAtalho.lnk"),
    (Join-Path ([Environment]::GetFolderPath('Programs')) "$NomeAtalho.lnk")
)
# Nome usado ate 2026-11 ("Analisador YouTube"): a instalacao antiga e removida para nao ficar atalho duplicado.
$PastaAntiga    = Join-Path $env:LOCALAPPDATA 'Programs\AnalisadorYoutube'
$ChaveAntiga    = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\AnalisadorYoutube'
$AtalhosAntigos = @(
    (Join-Path ([Environment]::GetFolderPath('Desktop'))  'Analisador YouTube.lnk'),
    (Join-Path ([Environment]::GetFolderPath('Programs')) 'Analisador YouTube.lnk')
)

# ======================================================================= tela
# Estado da tela num hashtable: as funcoes alteram os campos sem depender de escopo de variavel
# (o script roda tanto por -File quanto por "irm | iex").
$Tela = @{
    Ativa       = $false          # tela desenhada ligada; $false = modo texto
    Final       = $false          # desenha o canivete aberto (instalacao concluida)
    Etapas      = @()
    Atual       = $null           # etapa em andamento
    InicioEtapa = [DateTime]::Now
    Fracao      = $null           # progresso medido da etapa atual (0 a 1), quando ha (download)
    Inicio      = [DateTime]::Now
    Giro        = 0
    Topo        = 0               # linha do buffer onde o quadro comeca
    Avisos      = @()
    Log         = (Join-Path $env:TEMP "$NomeApp-instalacao.log")
}
$Logo = @(
    ' ____     _     _   _  ___ __     __ _____  _____  _____ ',
    '/ ___|   / \   | \ | ||_ _|\ \   / /| ____||_   _|| ____|',
    '| |      / _ \  |  \| | | |  \ \ / / |  _|    | |  |  _|  ',
    '| |___  / ___ \ | |\  | | |   \ V /  | |___   | |  | |___ ',
    ' \____|/_/   \_\|_| \_||___|   \_/   |_____|  |_|  |_____|',
    '                   D  I  G  I  T  A  L                    '
)
# Degrade ciano -> roxo. Nada de Blue/DarkBlue: o fundo padrao do PowerShell e azul-escuro.
$CoresLogo     = @('Cyan', 'Cyan', 'Cyan', 'Magenta', 'Magenta', 'Gray')
$LarguraLamina = 36
$Giros         = @('|', '/', '-', '\')

function Registrar-Log([string]$texto) {
    try { Add-Content -Path $Tela.Log -Value $texto -Encoding UTF8 } catch { }
}

# Escreve uma linha da tela a partir de pares (texto, cor) e completa com espacos ate a borda,
# apagando a sobra do quadro anterior. O que passa da borda e cortado: uma linha quebrada empurraria
# o quadro inteiro para baixo (ex.: o caminho do log em %TEMP%, que varia com o nome do usuario).
function Linha-Tela([object[]]$partes = @()) {
    $largura = [Console]::WindowWidth - 1
    $usado = 0
    for ($i = 0; $i -lt $partes.Count; $i += 2) {
        $texto = [string]$partes[$i]
        $cor = $partes[$i + 1]
        $cabe = $largura - $usado
        if ($cabe -le 0) { break }
        if ($texto.Length -gt $cabe) { $texto = $texto.Substring(0, $cabe) }
        if ($texto.Length -eq 0) { continue }
        Write-Host $texto -NoNewline -ForegroundColor $cor
        $usado += $texto.Length
    }
    if ($usado -lt $largura) { Write-Host (' ' * ($largura - $usado)) -NoNewline }
    Write-Host ''
}

# Percentual geral: etapas concluidas pelo peso, mais a fracao da etapa atual. Sem medida real
# (pip, instalador do Python), a fracao e uma ESTIMATIVA pelo tempo esperado, limitada a 90%:
# a barra nunca chega ao fim antes de a etapa terminar de verdade.
function Percentual-Tela {
    $total = 0; $feito = 0.0
    foreach ($e in $Tela.Etapas) {
        $total += $e.Peso
        if ($e.Estado -eq 'ok' -or $e.Estado -eq 'pulado') { $feito += $e.Peso }
    }
    $atual = $Tela.Atual
    if ($atual -and $atual.Estado -eq 'andando') {
        if ($null -ne $Tela.Fracao) { $fracao = [Math]::Min(0.99, [double]$Tela.Fracao) }
        else { $fracao = [Math]::Min(0.9, ([DateTime]::Now - $Tela.InicioEtapa).TotalSeconds / $atual.Esperado) }
        $feito += $atual.Peso * $fracao
    }
    if ($total -eq 0) { return 0 }
    return [int][Math]::Floor(100 * $feito / $total)
}

function Desenhar-Etapa($e) {
    switch ($e.Estado) {
        'ok'      { $marca = '[ok] '; $cor = 'Green' }
        'andando' { $marca = "[ $($Giros[$Tela.Giro % 4]) ]"; $cor = 'Cyan' }
        'erro'    { $marca = '[!!] '; $cor = 'Red' }
        'pulado'  { $marca = '[--] '; $cor = 'Yellow' }
        default   { $marca = '[  ] '; $cor = 'DarkGray' }
    }
    $detalhe = [string]$e.Detalhe
    if ($detalhe.Length -gt 34) { $detalhe = $detalhe.Substring(0, 34) }
    if ($detalhe) {
        $pontos = '.' * [Math]::Max(1, 30 - $e.Nome.Length)
        Linha-Tela @('   ', 'Gray', $marca, $cor, "  $($e.Nome) ", 'White', $pontos, 'DarkGray', " $detalhe", 'Gray')
    } elseif ($e.Estado -eq 'pendente') {
        Linha-Tela @('   ', 'Gray', $marca, $cor, "  $($e.Nome)", 'DarkGray')
    } else {
        Linha-Tela @('   ', 'Gray', $marca, $cor, "  $($e.Nome)", 'White')
    }
}

function Desenhar-Tela {
    if (-not $Tela.Ativa) { return }
    # Janela encolhida no meio da instalacao: o quadro (~22 linhas) passaria a rolar e se empilhar.
    # Desliga a tela e segue em modo texto.
    try {
        if ([Console]::WindowHeight -lt 23 -or [Console]::WindowWidth -lt 70) {
            $Tela.Ativa = $false
            [Console]::CursorVisible = $true
            Write-Host "`n(janela pequena demais para a tela do instalador; seguindo em modo texto)"
            return
        }
        [Console]::SetCursorPosition(0, $Tela.Topo)
    } catch { $Tela.Ativa = $false; return }
    $Tela.Giro++
    for ($i = 0; $i -lt $Logo.Count; $i++) { Linha-Tela @('   ', 'Gray', $Logo[$i], $CoresLogo[$i]) }

    if ($Tela.Final) { $pct = 100 } else { $pct = Percentual-Tela }
    $n = [int][Math]::Floor($pct * $LarguraLamina / 100)
    $lamina = '=' * $n
    if ($n -gt 0) { $lamina += '>' }
    $lamina = $lamina.PadRight($LarguraLamina + 1)
    if ($Tela.Final) {
        # Canivete aberto: ferramentas para fora do cabo.
        Linha-Tela @('          ___     __', 'Gray')
        Linha-Tela @('     ', 'Gray', '.---', 'Red', '/ _/', 'Gray', '----', 'Red', '/ /', 'Gray', '--.', 'Red')
    } else {
        Linha-Tela
        Linha-Tela @('     ', 'Gray', '.----------------.', 'Red')
    }
    Linha-Tela @('     ', 'Gray', '|  ', 'Red', '+', 'White', '  CANIVETE   |', 'Red', $lamina, 'Gray', (' {0,3}%' -f $pct), 'White')
    if ($Tela.Final) {
        Linha-Tela @('     ', 'Gray', "'-----", 'Red', '\ \', 'Gray', '---', 'Red', '\__/', 'Gray', "-'", 'Red')
        Linha-Tela @('            \_\', 'Gray')
    } else {
        Linha-Tela @('     ', 'Gray', "'----------------'", 'Red')
        Linha-Tela
    }
    Linha-Tela
    foreach ($e in $Tela.Etapas) { Desenhar-Etapa $e }
    Linha-Tela
    if ($Tela.Avisos.Count -gt 0) {
        $ultimo = [string]$Tela.Avisos[-1]
        if ($ultimo.Length -gt 66) { $ultimo = $ultimo.Substring(0, 66) }
        Linha-Tela @('   AVISO: ', 'Yellow', $ultimo, 'Yellow')
    } else {
        Linha-Tela
    }
    $tempo = [DateTime]::Now - $Tela.Inicio
    Linha-Tela @(('   Tempo {0:00}:{1:00}   |   Detalhes em {2}' -f [Math]::Floor($tempo.TotalMinutes), $tempo.Seconds, $Tela.Log), 'DarkGray')
}

function Nova-Etapa([string]$chave, [string]$nome, [int]$peso, [int]$esperado) {
    [pscustomobject]@{ Chave = $chave; Nome = $nome; Peso = $peso; Esperado = $esperado; Estado = 'pendente'; Detalhe = '' }
}

# Liga a tela se a janela comporta. Sempre cria o log novo.
function Iniciar-Tela([object[]]$etapas) {
    $Tela.Etapas = $etapas
    try { Set-Content -Path $Tela.Log -Value "Instalador do $NomeAtalho - $(Get-Date -Format s)" -Encoding UTF8 } catch { }
    $pode = $false
    try {
        $pode = ($Host.Name -eq 'ConsoleHost') -and (-not [Console]::IsOutputRedirected) -and
                ([Console]::WindowWidth -ge 78) -and ([Console]::WindowHeight -ge 26)
    } catch { $pode = $false }
    if (-not $pode) { return }
    Clear-Host
    # SetCursorPosition usa linhas do BUFFER, nao da janela: no conhost com historico rolado o quadro
    # comeca onde o cursor ficou depois do Clear-Host, e precisa caber no buffer dali para baixo.
    try {
        $Tela.Topo = [Console]::CursorTop
        if ($Tela.Topo + 24 -gt [Console]::BufferHeight) { return }
    } catch { return }
    $Tela.Ativa = $true
    try { [Console]::CursorVisible = $false } catch { }
    Desenhar-Tela
}

# Desenha o ultimo quadro e devolve a janela ao normal, com o cursor abaixo dele.
function Sair-Tela {
    if (-not $Tela.Ativa) { return }
    Desenhar-Tela
    $Tela.Ativa = $false
    try { [Console]::CursorVisible = $true } catch { }
    Write-Host ''
}

function Iniciar-Passo([string]$chave) {
    $Tela.Atual = $Tela.Etapas | Where-Object { $_.Chave -eq $chave } | Select-Object -First 1
    $Tela.Atual.Estado = 'andando'
    $Tela.Atual.Detalhe = ''
    $Tela.Fracao = $null
    $Tela.InicioEtapa = [DateTime]::Now
    Registrar-Log "`n==> $($Tela.Atual.Nome)"
    if ($Tela.Ativa) { Desenhar-Tela } else { Write-Host "`n==> $($Tela.Atual.Nome)" -ForegroundColor Cyan }
}

function Concluir-Passo([string]$estado, [string]$texto = '') {
    $Tela.Atual.Estado = $estado
    if ($texto) { Ok $texto }
    Desenhar-Tela
}

# Titulo de secao: na tela vai so para o log (a lista de etapas ja diz onde estamos).
function Etapa([string]$texto) {
    Registrar-Log "`n==> $texto"
    if (-not $Tela.Ativa) { Write-Host "`n==> $texto" -ForegroundColor Cyan }
}

# Andamento: na tela vira o texto na frente da etapa atual.
function Ok([string]$texto) {
    Registrar-Log "    $texto"
    if ($Tela.Ativa) {
        if ($Tela.Atual) { $Tela.Atual.Detalhe = $texto }
        Desenhar-Tela
    } else {
        Write-Host "    $texto" -ForegroundColor Green
    }
}

function Aviso([string]$texto) {
    Registrar-Log "    AVISO: $texto"
    $Tela.Avisos += $texto
    if ($Tela.Ativa) { Desenhar-Tela } else { Write-Host "    AVISO: $texto" -ForegroundColor Yellow }
}

# Monta a linha de comando de um processo com as regras de aspas do Windows: Start-Process so junta
# os argumentos com espaco, e um caminho como C:\Users\Luiz Carlos\... viraria dois argumentos.
function Juntar-Argumentos([string[]]$argumentos) {
    ($argumentos | ForEach-Object {
        if ($_ -eq '') { '""' }
        elseif ($_ -notmatch '[\s"]') { $_ }
        else { '"' + (($_ -replace '(\\*)"', '$1$1\"') -replace '(\\+)$', '$1$1') + '"' }
    }) -join ' '
}

# Espera um processo terminar girando o marcador da etapa; $aoEsperar roda a cada volta
# (ex.: medir o tamanho do arquivo baixado).
function Aguardar-Processo($processo, [scriptblock]$aoEsperar = $null) {
    try {
        while (-not $processo.HasExited) {
            if ($aoEsperar) { & $aoEsperar }
            Desenhar-Tela
            Start-Sleep -Milliseconds 150
        }
    } catch {
        # Erro aqui (ou Ctrl+C) nao pode deixar o programa rodando sozinho: o plano B de quem chama
        # escreveria no mesmo arquivo ao mesmo tempo.
        try { $processo.Kill() } catch { }
        throw
    }
    $processo.WaitForExit()
    if ($aoEsperar) { & $aoEsperar }
}

# Roda um programa externo e para o script se ele falhar
# (no PowerShell 5, $ErrorActionPreference nao pega codigo de saida de .exe).
# Com a tela ativa, a saida do programa vai para o log e a tela continua animada enquanto ele roda.
function Executar([string]$exe, [string[]]$argumentos, [scriptblock]$aoEsperar = $null) {
    Registrar-Log "$ $exe $($argumentos -join ' ')"
    if (-not $Tela.Ativa) {
        $global:LASTEXITCODE = 0   # evita que um codigo antigo seja lido como resultado deste comando
        # No ISE ou com a saida redirecionada, o PowerShell 5 transforma qualquer linha em stderr (ex.: barra
        # de progresso do curl, avisos do pip) em erro fatal sob 'Stop'. Quem decide o sucesso e o codigo de saida.
        $antes = $ErrorActionPreference
        $ErrorActionPreference = 'Continue'
        try { & $exe @argumentos } finally { $ErrorActionPreference = $antes }
        if ($LASTEXITCODE -ne 0) { throw "Falhou: $exe $($argumentos -join ' ') (codigo $LASTEXITCODE)" }
        return
    }

    # Start-Process com saida redirecionada nao procura comandos como "py" ou "winget" do jeito do
    # PowerShell: resolvemos o caminho completo antes.
    $caminho = $exe
    if (-not [IO.Path]::IsPathRooted($exe)) {
        $comando = Get-Command $exe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($comando) { $caminho = $comando.Source }
    }
    # $PID no nome: duas instalacoes ao mesmo tempo nao disputam o mesmo arquivo.
    $saida = Join-Path $env:TEMP "$NomeApp-$PID-saida.txt"
    $erros = Join-Path $env:TEMP "$NomeApp-$PID-erros.txt"
    $opcoes = @{ FilePath = $caminho; NoNewWindow = $true; PassThru = $true
                 RedirectStandardOutput = $saida; RedirectStandardError = $erros }
    $linha = Juntar-Argumentos $argumentos
    if ($linha) { $opcoes.ArgumentList = $linha }
    $processo = Start-Process @opcoes
    $null = $processo.Handle   # sem isso o ExitCode volta vazio no PowerShell 5
    try { Aguardar-Processo $processo $aoEsperar }
    finally {
        foreach ($arquivo in @($saida, $erros)) {
            if (Test-Path $arquivo) {
                Get-Content $arquivo -Encoding UTF8 -ErrorAction SilentlyContinue | ForEach-Object { Registrar-Log $_ }
                Remove-Item $arquivo -Force -ErrorAction SilentlyContinue
            }
        }
    }
    if ($processo.ExitCode -ne 0) { throw "Falhou: $exe (codigo $($processo.ExitCode)). Detalhes em $($Tela.Log)" }
}

# ================================================================== utilitarios
# Acrescenta ao PATH desta janela as pastas novas do sistema/usuario (ex.: Python recem-instalado),
# sem apagar o que ja estava nele.
function Atualizar-Path {
    $atuais = $env:Path -split ';' | Where-Object { $_ }
    foreach ($escopo in 'Machine', 'User') {
        $valor = [Environment]::GetEnvironmentVariable('Path', $escopo)
        if (-not $valor) { continue }
        foreach ($pasta in ([Environment]::ExpandEnvironmentVariables($valor) -split ';')) {
            if ($pasta -and ($atuais -notcontains $pasta)) { $atuais += $pasta }
        }
    }
    $env:Path = $atuais -join ';'
}

# Fecha o app se estiver aberto (o pythonw.exe da pasta de instalacao, ou o .exe de versoes antigas),
# para os arquivos poderem ser substituidos.
function Parar-App([string]$pasta = $PastaInstalacao) {
    Get-Process -ErrorAction SilentlyContinue |
        Where-Object { $_.Path -and $_.Path.StartsWith($pasta, [StringComparison]::OrdinalIgnoreCase) } |
        Stop-Process -Force -ErrorAction SilentlyContinue
    Start-Sleep -Milliseconds 500
}

# Mensagem clara quando o Windows bloqueia um programa (Smart App Control / AppLocker / WDAC).
function E-BloqueioDePolitica($erro) {
    return "$erro" -match 'pol.tica de controle de aplicativo|Application Control policy|4551'
}

# Remove a instalacao com o nome antigo. O ffmpeg ja baixado (~100 MB) e aproveitado na pasta nova.
function Remover-VersaoAntiga([switch]$AproveitarFfmpeg) {
    foreach ($atalho in $AtalhosAntigos) { Remove-Item $atalho -Force -ErrorAction SilentlyContinue }
    Remove-Item $ChaveAntiga -Recurse -Force -ErrorAction SilentlyContinue
    if (-not (Test-Path $PastaAntiga)) { return }
    Ok 'Removendo a versao antiga (Analisador YouTube)'
    Parar-App $PastaAntiga
    if ($AproveitarFfmpeg) {
        $ffmpegAntigo = Join-Path $PastaAntiga 'ffmpeg'
        $ffmpegNovo = Join-Path $PastaInstalacao 'ffmpeg'
        if ((Test-Path $ffmpegAntigo) -and -not (Test-Path $ffmpegNovo)) {
            New-Item -ItemType Directory -Path $PastaInstalacao -Force | Out-Null
            Move-Item $ffmpegAntigo $ffmpegNovo -ErrorAction SilentlyContinue
        }
    }
    Remove-Item $PastaAntiga -Recurse -Force -ErrorAction SilentlyContinue
    if (Test-Path $PastaAntiga) {
        Aviso 'Nao consegui apagar tudo da versao antiga; feche o programa e rode o instalador de novo.'
    } else {
        Ok 'Versao antiga removida'
    }
}

# ------------------------------------------------------------------ desinstalar
function Desinstalar-App {
    Etapa "Desinstalando $NomeAtalho"
    Parar-App
    foreach ($atalho in $Atalhos) { Remove-Item $atalho -Force -ErrorAction SilentlyContinue }
    Remove-Item $ChaveRegistro -Recurse -Force -ErrorAction SilentlyContinue
    Remove-Item $PastaInstalacao -Recurse -Force -ErrorAction SilentlyContinue
    Remover-VersaoAntiga
    Ok 'Removido. Seus videos, audios e transcricoes na pasta do usuario foram mantidos.'
}

function Restaurar-Preferencias {
    $script:ErrorActionPreference = $PreferenciasOriginais.Erro
    $script:ProgressPreference = $PreferenciasOriginais.Progresso
}

if ($Desinstalar) { try { Desinstalar-App } finally { Restaurar-Preferencias }; return }

# ------------------------------------------------------------------ downloads
# Baixa um arquivo. O curl.exe desiste se a conexao ficar abaixo de 10 KB/s por 60 s e repete em
# timeout/erro 5xx (outras falhas ficam para o laco de origens de quem chama). Na tela, o andamento
# (MB baixados e velocidade) e medido pelo tamanho do arquivo; $tamanho (bytes) da a porcentagem
# quando e conhecido.
# O Invoke-WebRequest e o plano B: usa outra pilha de rede/TLS (.NET), que costuma passar onde o curl
# e barrado (checagem de revogacao em rede com inspecao TLS, AppLocker). Roda sem barra de progresso
# porque, com ela, fica muito lento no PowerShell 5.
function Baixar-Arquivo([string]$url, [string]$destino, [long]$tamanho = 0) {
    if (Test-Path $CurlWindows) {
        # @(...) obrigatorio: um "if" devolvendo array de 1 item desenrola para string, e string + array
        # vira concatenacao de texto (a linha de comando do curl sairia como um argumento so).
        $progresso = @(if ($Tela.Ativa) { '--silent'; '--show-error' } else { '--progress-bar' })
        $argumentos = $progresso + @('--location', '--fail', '--retry', '3', '--retry-delay', '3',
                        '--connect-timeout', '20', '--speed-limit', '10240', '--speed-time', '60',
                        '--output', $destino)
        # O curl.exe ignora o proxy configurado no Windows (o Invoke-WebRequest usa). Em rede de empresa
        # repassamos o proxy; "--proxy-user :" autentica com o login atual do Windows (NTLM/Kerberos).
        try {
            $proxy = [Net.WebRequest]::GetSystemWebProxy().GetProxy([Uri]$url)
            if ($proxy -and $proxy.AbsoluteUri -ne ([Uri]$url).AbsoluteUri) {
                $argumentos += @('--proxy', $proxy.AbsoluteUri, '--proxy-anyauth', '--proxy-user', ':')
            }
        } catch { }   # sem proxy detectavel: conexao direta

        # Sem GetNewClosure de proposito: o bloco roda dentro de Executar e enxerga $destino, $tamanho
        # e $inicio desta funcao (escopo dinamico), alem do $Tela do script.
        $inicio = [DateTime]::Now
        $medir = {
            # O curl recria o arquivo a cada nova tentativa: ler o tamanho nao pode lancar erro.
            $item = Get-Item -LiteralPath $destino -ErrorAction SilentlyContinue
            if (-not $Tela.Atual -or -not $item) { return }
            $bytes = $item.Length
            $mb = $bytes / 1MB
            $segundos = [Math]::Max(1, ([DateTime]::Now - $inicio).TotalSeconds)
            $velocidade = '{0:N1} MB/s' -f ($mb / $segundos)
            if ($tamanho -gt 0) {
                $Tela.Fracao = [Math]::Min(0.99, $bytes / $tamanho)
                $Tela.Atual.Detalhe = '{0:N0} / {1:N0} MB  {2}' -f $mb, ($tamanho / 1MB), $velocidade
            } else {
                $Tela.Atual.Detalhe = '{0:N0} MB  {1}' -f $mb, $velocidade
            }
        }
        try { Executar $CurlWindows ($argumentos + $url) $medir; return }
        catch {
            Registrar-Log "curl falhou: $($_.Exception.Message)"
            Ok 'curl falhou; tentando outro metodo'
        }
    }
    Ok 'baixando (sem medir o progresso)...'
    Invoke-WebRequest $url -OutFile $destino -UseBasicParsing -TimeoutSec 60
}

# tar.exe (bsdtar) extrai em segundos o que o Expand-Archive do PowerShell 5 leva minutos.
function Extrair-Pacote([string]$arquivo, [string]$destino) {
    if (Test-Path $TarWindows) { Executar $TarWindows @('-xf', $arquivo, '-C', $destino); return }
    Expand-Archive $arquivo -DestinationPath $destino -Force
}

# ------------------------------------------------------------- codigo-fonte
function Obter-CodigoFonte {
    if ($PSScriptRoot -and (Test-Path (Join-Path $PSScriptRoot 'main.py'))) { return $PSScriptRoot }

    $temp = Join-Path $env:TEMP "$NomeApp-fonte"
    Remove-Item $temp -Recurse -Force -ErrorAction SilentlyContinue
    New-Item -ItemType Directory -Path $temp | Out-Null
    $zip = Join-Path $temp 'fonte.zip'
    Baixar-Arquivo "https://github.com/$Repositorio/archive/refs/heads/main.zip" $zip
    Ok 'extraindo...'
    Extrair-Pacote $zip $temp
    $pasta = Get-ChildItem $temp -Directory | Select-Object -First 1
    Registrar-Log "    Codigo em $($pasta.FullName)"
    return $pasta.FullName
}

# O app compara esse commit com o da branch main no GitHub para saber se ha versao nova.
function Obter-CommitFonte([string]$origem) {
    if (Test-Path (Join-Path $origem '.git')) {
        $sha = $null
        try { $sha = & git -C $origem rev-parse HEAD 2>$null } catch { $sha = $null }
        if ("$sha".Trim()) { return "$sha".Trim() }
    }
    try {
        $cabecalhos = @{ 'User-Agent' = $NomeApp; 'Accept' = 'application/vnd.github+json' }
        return (Invoke-RestMethod "https://api.github.com/repos/$Repositorio/commits/main" -Headers $cabecalhos -TimeoutSec 20).sha
    } catch {
        return $null
    }
}

function Gravar-VersaoInstalada([string]$origem) {
    $commit = Obter-CommitFonte $origem
    if (-not $commit) { return }
    $dados = @{
        commit        = $commit
        repositorio   = $Repositorio
        atualizado_em = (Get-Date).ToUniversalTime().ToString('o')
    }
    $dados | ConvertTo-Json | Set-Content (Join-Path $PastaInstalacao 'versao.json') -Encoding UTF8
}

# ------------------------------------------------------------------- python
# Retorna @{Exe=...; Args=@(...)} de um Python >= 3.10, ou $null.
function Encontrar-Python {
    $candidatos = @(
        @{ Exe = 'py';     Args = @('-3.12') },
        @{ Exe = 'py';     Args = @('-3') },
        @{ Exe = 'python'; Args = @() },
        @{ Exe = (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python312\python.exe'); Args = @() }
    )
    foreach ($c in $candidatos) {
        $argumentos = @($c.Args) + '--version'
        try { $versao = & $c.Exe @argumentos 2>&1 } catch { continue }
        # "python" pode ser o atalho da Microsoft Store, que nao imprime versao: o regex descarta.
        if ("$versao" -match 'Python 3\.(\d+)' -and [int]$Matches[1] -ge 10) { return $c }
    }
    return $null
}

function Instalar-Python {
    Ok "Instalando Python $VersaoPython (so para o seu usuario)"
    if (Get-Command winget -ErrorAction SilentlyContinue) {
        Ok 'Instalando pelo winget'
        # Falha do winget nao e fatal: o instalador oficial logo abaixo e o plano B.
        try {
            Executar 'winget' @('install', '-e', '--id', 'Python.Python.3.12', '--scope', 'user', '--silent',
                                '--accept-package-agreements', '--accept-source-agreements')
        } catch { Registrar-Log "winget falhou: $($_.Exception.Message)" }
    }
    Atualizar-Path
    if (Encontrar-Python) { return }

    # Sem winget (ou se ele falhou): instalador oficial, silencioso, sem precisar de admin.
    $instalador = Join-Path $env:TEMP "python-$VersaoPython-amd64.exe"
    Baixar-Arquivo "https://www.python.org/ftp/python/$VersaoPython/python-$VersaoPython-amd64.exe" $instalador
    Ok 'Rodando o instalador oficial'
    # O instalador e um programa grafico: "&" nao esperaria ele terminar. Start-Process + espera sim.
    $processo = Start-Process $instalador -PassThru -ArgumentList @(
        '/quiet', 'InstallAllUsers=0', 'PrependPath=1', 'Include_tcltk=1', 'Include_launcher=1')
    $null = $processo.Handle   # sem isso o ExitCode volta vazio no PowerShell 5
    Aguardar-Processo $processo
    if ($processo.ExitCode -ne 0) { throw "O instalador do Python falhou (codigo $($processo.ExitCode))." }
    Atualizar-Path
}

# ------------------------------------------------------------------- ffmpeg
# O tar.exe do Windows 11 vem com liblzma e le .7z (~37 MB, um terco do .zip); o do Windows 10 nao.
# Hipotese nao testada em todas as builds do Windows: se a extracao do .7z falhar, o .zip e a proxima origem.
function Tar-Le7z {
    if (-not (Test-Path $TarWindows)) { return $false }
    try { return "$(& $TarWindows --version 2>&1)" -match 'liblzma' } catch { return $false }
}

# Origens do ffmpeg, da preferida para a ultima tentativa: espelho do GitHub (.7z se der para extrair,
# depois .zip) e, por fim, o servidor do gyan.dev. Se a API do GitHub falhar, sobra so o gyan.dev.
# Cada origem e @{ Url; Tamanho } (bytes; 0 = desconhecido).
function Obter-OrigensFfmpeg {
    $origens = @()
    try {
        $cabecalhos = @{ 'User-Agent' = $NomeApp; 'Accept' = 'application/vnd.github+json' }
        $release = Invoke-RestMethod "https://api.github.com/repos/$RepositorioFfmpeg/releases/latest" `
            -Headers $cabecalhos -TimeoutSec 20
        $sufixos = @('-essentials_build.zip')
        if (Tar-Le7z) { $sufixos = @('-essentials_build.7z') + $sufixos }
        foreach ($sufixo in $sufixos) {
            $asset = $release.assets | Where-Object { $_.name.EndsWith($sufixo) } | Select-Object -First 1
            if ($asset) { $origens += @{ Url = $asset.browser_download_url; Tamanho = [long]$asset.size } }
        }
    } catch {
        Registrar-Log "Espelho do GitHub indisponivel: $($_.Exception.Message)"
    }
    return $origens + @{ Url = $UrlFfmpegReserva; Tamanho = 0 }
}

function Copiar-ExecutaveisFfmpeg([string]$origem, [string]$pastaBin) {
    New-Item -ItemType Directory -Path $pastaBin -Force | Out-Null
    foreach ($exe in @('ffmpeg.exe', 'ffprobe.exe')) {
        $achado = Get-ChildItem $origem -Recurse -Filter $exe | Select-Object -First 1
        if (-not $achado) { throw "Nao encontrei $exe dentro do pacote do ffmpeg." }
        Copy-Item $achado.FullName $pastaBin -Force
    }
    # ffplay: so para "Assistir trecho" no corte de video; se faltar, o resto do app funciona.
    $ffplay = Get-ChildItem $origem -Recurse -Filter 'ffplay.exe' | Select-Object -First 1
    if ($ffplay) { Copy-Item $ffplay.FullName $pastaBin -Force }
}

function Ffmpeg-Completo([string]$destino) {
    $pastaBin = Join-Path $destino 'ffmpeg\bin'
    # Instalacoes antigas tem ffmpeg sem ffplay: baixa de novo para trazer o player da previa do corte.
    return (Test-Path (Join-Path $pastaBin 'ffmpeg.exe')) -and (Test-Path (Join-Path $pastaBin 'ffplay.exe'))
}

# Lanca erro se nenhuma origem funcionar; quem chama decide se isso impede a instalacao.
function Instalar-Ffmpeg([string]$destino) {
    $pastaBin = Join-Path $destino 'ffmpeg\bin'
    foreach ($origem in (Obter-OrigensFfmpeg)) {
        $temp = Join-Path $env:TEMP "$NomeApp-ffmpeg"
        Remove-Item $temp -Recurse -Force -ErrorAction SilentlyContinue
        New-Item -ItemType Directory -Path $temp | Out-Null
        $arquivo = Join-Path $temp ([IO.Path]::GetFileName(([Uri]$origem.Url).AbsolutePath))
        $Tela.Fracao = $null
        try {
            Registrar-Log "    De: $($origem.Url)"
            Ok "baixando de $(([Uri]$origem.Url).Host)"
            Baixar-Arquivo $origem.Url $arquivo $origem.Tamanho
            Ok 'extraindo...'
            Extrair-Pacote $arquivo $temp
            Copiar-ExecutaveisFfmpeg $temp $pastaBin
            Registrar-Log "    ffmpeg instalado em $pastaBin"
            return
        } catch {
            Registrar-Log "    Nao deu certo por esta origem: $($_.Exception.Message)"
            Ok 'origem falhou; tentando a proxima'
        } finally {
            Remove-Item $temp -Recurse -Force -ErrorAction SilentlyContinue
        }
    }
    throw 'Nao consegui baixar o ffmpeg de nenhuma origem (verifique a internet, proxy ou antivirus).'
}

# ------------------------------------------------------------------ atalhos
function Criar-Atalhos([string]$exe, [string]$argumentos) {
    $shell = New-Object -ComObject WScript.Shell
    foreach ($caminho in $Atalhos) {
        $atalho = $shell.CreateShortcut($caminho)
        $atalho.TargetPath = $exe
        $atalho.Arguments = $argumentos
        $atalho.WorkingDirectory = $PastaInstalacao
        $atalho.Description = 'Baixar videos/audios do YouTube e transcrever audio'
        # Sem IconLocation o Windows usa o icone do pythonw.exe (a "cobrinha" do Python).
        $icone = Join-Path $PastaInstalacao 'analisador\assets\icone.ico'
        if (Test-Path $icone) { $atalho.IconLocation = "$icone,0" }
        $atalho.Save()
    }
    Registrar-Log '    Atalhos criados na Area de Trabalho e no Menu Iniciar'
}

function Registrar-Desinstalador([string]$exe) {
    # Script de desinstalacao fica dentro da pasta do app, para o "Aplicativos instalados" do Windows.
    $desinstalador = Join-Path $PastaInstalacao 'desinstalar.ps1'
    # Aspas simples escapadas ('') para caminhos com apostrofo, ex.: C:\Users\D'Avila.
    function Q([string]$s) { "'" + $s.Replace("'", "''") + "'" }
    $linhas = @(
        "`$ErrorActionPreference = 'SilentlyContinue'",
        "`$pasta = $(Q $PastaInstalacao)",
        'Get-Process | Where-Object { $_.Path -and $_.Path.StartsWith($pasta, [StringComparison]::OrdinalIgnoreCase) } | Stop-Process -Force',
        'Start-Sleep -Milliseconds 500'
    )
    $linhas += $Atalhos | ForEach-Object { "Remove-Item -LiteralPath $(Q $_) -Force" }
    $linhas += @(
        "Remove-Item -LiteralPath $(Q $ChaveRegistro) -Recurse -Force",
        'Set-Location $env:TEMP',
        "Remove-Item -LiteralPath $(Q $PastaInstalacao) -Recurse -Force"
    )
    $linhas | Set-Content -Path $desinstalador -Encoding UTF8

    New-Item -Path $ChaveRegistro -Force | Out-Null
    $valores = @{
        DisplayName     = $NomeAtalho
        DisplayIcon     = (Join-Path $PastaInstalacao 'analisador\assets\icone.ico')
        Publisher       = 'Luiz Carlos'
        InstallLocation = $PastaInstalacao
        UninstallString = "powershell.exe -NoProfile -ExecutionPolicy Bypass -File `"$desinstalador`""
    }
    foreach ($nome in $valores.Keys) {
        New-ItemProperty -Path $ChaveRegistro -Name $nome -Value $valores[$nome] -PropertyType String -Force | Out-Null
    }
    New-ItemProperty -Path $ChaveRegistro -Name NoModify -Value 1 -PropertyType DWord -Force | Out-Null
    New-ItemProperty -Path $ChaveRegistro -Name NoRepair -Value 1 -PropertyType DWord -Force | Out-Null
}

# ======================================================================= main
try {
    # Pesos = quanto da barra cada etapa ocupa; segundos = estimativa para a barra andar dentro dela.
    $fonteLocal = [bool]($PSScriptRoot -and (Test-Path (Join-Path $PSScriptRoot 'main.py')))
    $etapas = @()
    if (-not $fonteLocal) { $etapas += Nova-Etapa 'fonte' 'Baixando o codigo do GitHub' 5 20 }
    $etapas += Nova-Etapa 'python'      'Python 3.12'            10 150
    $etapas += Nova-Etapa 'programa'    'Copiando o programa'     5   5
    $etapas += Nova-Etapa 'bibliotecas' 'Bibliotecas Python'     40 180
    $etapas += Nova-Etapa 'ffmpeg'      'ffmpeg (audio e video)' 30 120
    $etapas += Nova-Etapa 'atalhos'     'Atalhos e registro'      5   3
    if ($GerarPortatil) { $etapas += Nova-Etapa 'portatil' 'Versao portatil (.exe)' 15 240 }
    Iniciar-Tela $etapas
    if (-not $Tela.Ativa) { Write-Host "Instalador do $NomeAtalho" -ForegroundColor Yellow }

    if (-not $fonteLocal) { Iniciar-Passo 'fonte' }
    $origem = Obter-CodigoFonte
    if (-not $fonteLocal) { Concluir-Passo 'ok' 'baixado' }

    Iniciar-Passo 'python'
    $python = Encontrar-Python
    if ($python) {
        Concluir-Passo 'ok' 'ja instalado'
    } else {
        Instalar-Python
        $python = Encontrar-Python
        if (-not $python) { throw 'Nao foi possivel instalar o Python. Instale manualmente em https://www.python.org e rode de novo.' }
        Concluir-Passo 'ok' 'instalado'
    }
    Registrar-Log "    Usando: $($python.Exe) $($python.Args -join ' ')"

    Iniciar-Passo 'programa'
    Parar-App
    if (Test-Path $PastaInstalacao) {
        # Reinstalacao: mantem o ffmpeg (~100 MB) e o ambiente Python ja criados; o resto e substituido
        # (inclusive o .exe e a pasta _internal de versoes antigas).
        Get-ChildItem $PastaInstalacao -Force | Where-Object { $_.Name -notin @('ffmpeg', '.venv') } |
            Remove-Item -Recurse -Force
    } else {
        New-Item -ItemType Directory -Path $PastaInstalacao | Out-Null
    }
    foreach ($item in @('analisador', 'main.py', 'requirements.txt')) {
        Copy-Item (Join-Path $origem $item) $PastaInstalacao -Recurse -Force
    }
    Get-ChildItem $PastaInstalacao -Recurse -Directory -Filter '__pycache__' | Remove-Item -Recurse -Force
    Gravar-VersaoInstalada $origem
    Concluir-Passo 'ok' 'pronto'

    Iniciar-Passo 'bibliotecas'
    $venv = Join-Path $PastaInstalacao '.venv'
    $venvPython = Join-Path $venv 'Scripts\python.exe'
    $venvPythonw = Join-Path $venv 'Scripts\pythonw.exe'
    if (-not (Test-Path $venvPythonw)) {
        Ok 'Criando ambiente isolado'
        Remove-Item $venv -Recurse -Force -ErrorAction SilentlyContinue
        Executar $python.Exe (@($python.Args) + @('-m', 'venv', $venv))
    }
    Ok 'Atualizando o pip'
    Executar $venvPython @('-m', 'pip', 'install', '--upgrade', 'pip', '--quiet', '--disable-pip-version-check')
    Ok 'Baixando bibliotecas'
    # --upgrade: reinstalar tambem atualiza a pytubefix, que precisa acompanhar as mudancas do YouTube.
    Executar $venvPython @('-m', 'pip', 'install', '--upgrade', '-r', (Join-Path $PastaInstalacao 'requirements.txt'),
                           '--quiet', '--disable-pip-version-check')
    Concluir-Passo 'ok' 'instaladas'

    # Sem ffmpeg o app abre e baixa videos/PDFs; so converter audio/video fica indisponivel.
    # Por isso a falha vira aviso: rodar o instalador de novo tenta baixar so o que falta.
    Iniciar-Passo 'ffmpeg'
    # So agora, com o app novo funcionando, a versao antiga sai: se algo falhar antes, ela continua usavel.
    Remover-VersaoAntiga -AproveitarFfmpeg
    $ffmpegFaltando = $false
    if (Ffmpeg-Completo $PastaInstalacao) {
        Concluir-Passo 'ok' 'ja instalado'
    } else {
        try {
            Instalar-Ffmpeg $PastaInstalacao
            Concluir-Passo 'ok' 'instalado'
        } catch {
            Aviso "$($_.Exception.Message) Rode o instalador de novo mais tarde."
            # Instalacao antiga com ffmpeg.exe mas sem ffplay.exe: o ffmpeg continua la e funcionando.
            $ffmpegFaltando = -not (Test-Path (Join-Path $PastaInstalacao 'ffmpeg\bin\ffmpeg.exe'))
            if ($ffmpegFaltando) { Concluir-Passo 'pulado' 'falhou (o resto continua)' }
            else { Concluir-Passo 'ok' 'mantido o anterior' }
        }
    }

    Iniciar-Passo 'atalhos'
    $mainPy = Join-Path $PastaInstalacao 'main.py'
    Criar-Atalhos $venvPythonw "`"$mainPy`""
    Registrar-Desinstalador $venvPythonw
    Concluir-Passo 'ok' 'Area de Trabalho e Menu'

    $zipFinal = $null
    if ($GerarPortatil) {
        Iniciar-Passo 'portatil'
        if ($ffmpegFaltando) { throw 'A versao portatil precisa do ffmpeg, que nao foi baixado. Rode de novo.' }
        Ok 'Instalando o PyInstaller'
        Executar $venvPython @('-m', 'pip', 'install', 'pyinstaller', '--quiet', '--disable-pip-version-check')
        Ok 'Gerando o .exe'
        Push-Location $origem
        try { Executar $venvPython @('-m', 'PyInstaller', 'main.spec', '--noconfirm', '--clean', '--log-level', 'WARN') }
        finally { Pop-Location }
        $pastaGerada = Join-Path $origem "dist\$NomeApp"
        Copy-Item (Join-Path $PastaInstalacao 'ffmpeg') $pastaGerada -Recurse -Force
        $versaoJson = Join-Path $PastaInstalacao 'versao.json'
        if (Test-Path $versaoJson) { Copy-Item $versaoJson $pastaGerada -Force }
        Ok 'Compactando'
        $zipFinal = Join-Path $origem "dist\$NomeApp-windows.zip"
        Compress-Archive -Path (Join-Path $pastaGerada '*') -DestinationPath $zipFinal -Force
        Concluir-Passo 'ok' 'gerado'
    }

    # Final: o canivete abre por completo com as ferramentas para fora.
    $Tela.Atual = $null
    $Tela.Final = $true
    Sair-Tela

    Write-Host "`n  Pronto! Abra pelo atalho '$NomeAtalho' na Area de Trabalho." -ForegroundColor Green
    Write-Host "  Instalado em: $PastaInstalacao"
    foreach ($texto in $Tela.Avisos) { Write-Host "  AVISO: $texto" -ForegroundColor Yellow }
    if ($ffmpegFaltando) {
        Write-Host '  Sem o ffmpeg, transcrever e converter audio/video ficam indisponiveis.' -ForegroundColor Yellow
    }
    if ($zipFinal) {
        Write-Host "  Versao portatil: $zipFinal"
        Write-Host '  Atencao: o .exe nao e assinado; computadores com Controle Inteligente de Aplicativos podem bloquea-lo.' -ForegroundColor Yellow
    }
    try {
        Start-Process $venvPythonw -ArgumentList "`"$mainPy`"" -WorkingDirectory $PastaInstalacao
    }
    catch {
        # A instalacao terminou; so a abertura automatica falhou. Nao tratar como erro de instalacao.
        Write-Host "`nNao consegui abrir o programa automaticamente: $($_.Exception.Message)" -ForegroundColor Yellow
        if (E-BloqueioDePolitica $_) {
            Write-Host 'O Windows bloqueou o programa por uma politica de seguranca. Veja "Problemas comuns" no README.' -ForegroundColor Yellow
        }
    }
}
catch {
    if ($Tela.Atual -and $Tela.Atual.Estado -eq 'andando') { $Tela.Atual.Estado = 'erro' }
    $estavaNaTela = $Tela.Ativa
    Sair-Tela
    Registrar-Log "ERRO: $($_.Exception.Message)"
    Write-Host "`nERRO: $($_.Exception.Message)" -ForegroundColor Red
    if (E-BloqueioDePolitica $_) {
        Write-Host 'O Windows bloqueou um programa por uma politica de seguranca (Controle Inteligente de Aplicativos ou regra da empresa). Veja "Problemas comuns" no README.' -ForegroundColor Red
    } else {
        Write-Host 'Se o problema continuar, envie esta mensagem e o arquivo de log para o desenvolvedor.' -ForegroundColor Red
    }
    if ($estavaNaTela -and (Test-Path $Tela.Log)) {
        Write-Host "`nUltimas linhas do log ($($Tela.Log)):" -ForegroundColor DarkGray
        Get-Content $Tela.Log -Tail 15 | ForEach-Object { Write-Host "  $_" -ForegroundColor DarkGray }
    }
    if ($PSScriptRoot) { exit 1 }   # via "irm | iex" nao fecha o terminal do usuario
}
finally {
    Sair-Tela   # Ctrl+C no meio: devolve o cursor e a janela ao normal
    Restaurar-Preferencias
}
