"""Versão de avaliação: o programa pode ser aberto N vezes e, ao fechar no último uso, remove a si mesmo.

Só existe quando o instalador recebe um número de usos (ex.: ``--usos 3``): ele grava
``avaliacao.json`` na pasta do app. Sem esse arquivo (instalação normal ou rodando pelo código) o
programa é a versão completa e nada aqui tem efeito.

O que é removido no fim: a pasta do app, os atalhos e o registro de "Aplicativos instalados" (o mesmo
que a desinstalação normal faz). Os arquivos que a pessoa gerou (Downloads/Canivete Digital) ficam.
Tudo é avisado na tela: contador no rodapé e aviso ao abrir o último uso.

Limite conhecido: é uma trava simples, no próprio computador; quem reinstalar pelo comando normal
recebe a versão completa.
"""

import json
import os
import subprocess
import sys
from dataclasses import dataclass

ARQUIVO = "avaliacao.json"
DESINSTALADOR_WINDOWS = "desinstalar.ps1"
DESINSTALADOR_UNIX = "desinstalar.sh"


@dataclass(frozen=True)
class EstadoAvaliacao:
    """Situação da versão de avaliação.

    Attributes:
        total (int): quantas vezes o programa pode ser aberto.
        usados (int): quantas vezes já foi aberto (contando o uso atual).
    """

    total: int
    usados: int

    @property
    def restantes(self):
        """int: usos que ainda sobram depois do atual."""
        return max(0, self.total - self.usados)

    @property
    def ultimo_uso(self):
        """bool: este é o último uso (ao fechar, o programa se remove)."""
        return self.usados >= self.total

    @property
    def esgotada(self):
        """bool: abriu depois de acabar (ex.: o último uso terminou sem conseguir se remover)."""
        return self.usados > self.total

    @property
    def texto(self):
        """str: frase curta para o rodapé (ex.: "Versão de avaliação: uso 2 de 3")."""
        return f"Versão de avaliação: uso {min(self.usados, self.total)} de {self.total}"


def caminho(pasta_app):
    """Caminho do arquivo de avaliação dentro da pasta do app."""
    return os.path.join(pasta_app, ARQUIVO)


def ler(pasta_app):
    """Lê o estado da avaliação.

    Args:
        pasta_app (str): pasta onde o app está instalado.

    Returns:
        EstadoAvaliacao | None: None = versão completa (não há arquivo de avaliação).
            Arquivo ilegível ou adulterado conta como avaliação já encerrada.
    """
    arquivo = caminho(pasta_app)
    if not os.path.exists(arquivo):
        return None
    try:
        with open(arquivo, encoding="utf-8") as f:
            dados = json.load(f)
        total, usados = int(dados["total"]), int(dados["usados"])
        if total < 1 or usados < 0:
            raise ValueError("valores inválidos")
        return EstadoAvaliacao(total, usados)
    except (OSError, ValueError, KeyError, TypeError):
        return EstadoAvaliacao(1, 2)  # na dúvida, encerrada: editar o arquivo não libera o programa


def gravar(pasta_app, estado):
    """Grava o estado de forma segura (arquivo temporário + troca), para não corromper se o PC desligar.

    Args:
        pasta_app (str): pasta do app.
        estado (EstadoAvaliacao): estado a gravar.
    """
    arquivo = caminho(pasta_app)
    temporario = f"{arquivo}.tmp"
    with open(temporario, "w", encoding="utf-8") as f:
        json.dump({"total": estado.total, "usados": estado.usados}, f)
    os.replace(temporario, arquivo)


def registrar_uso(pasta_app, contar=True):
    """Chamado ao abrir o programa: conta mais um uso (se houver avaliação).

    Args:
        pasta_app (str): pasta do app.
        contar (bool): False quando o programa só foi reaberto depois de uma atualização.

    Returns:
        EstadoAvaliacao | None: estado já com este uso contado; None na versão completa.
    """
    estado = ler(pasta_app)
    if estado is None or not contar:
        return estado
    estado = EstadoAvaliacao(estado.total, estado.usados + 1)
    try:
        gravar(pasta_app, estado)
    except OSError:
        pass  # sem permissão de escrita: o uso ainda conta nesta sessão
    return estado


def comando_remocao(pasta_app, pid, sistema=None):
    """Comando que espera este processo terminar e roda o desinstalador do app.

    Args:
        pasta_app (str): pasta do app.
        pid (int): processo a esperar (o próprio programa).
        sistema (str | None): ``"nt"`` ou ``"posix"`` (padrão: o atual); injetável para testes.

    Returns:
        list[str] | None: o comando, ou None se o desinstalador não existir (ex.: rodando pelo código).
    """
    sistema = sistema or os.name
    if sistema == "nt":
        script = os.path.join(pasta_app, DESINSTALADOR_WINDOWS)
        if not os.path.exists(script):
            return None
        seguro = script.replace("'", "''")
        return ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden", "-Command",
                f"Wait-Process -Id {int(pid)} -ErrorAction SilentlyContinue; & '{seguro}'"]
    script = os.path.join(pasta_app, DESINSTALADOR_UNIX)
    if not os.path.exists(script):
        return None
    # "$0" = o script, passado como argumento (evita problemas com espaços/aspas no caminho).
    return ["bash", "-c", f'while kill -0 {int(pid)} 2>/dev/null; do sleep 0.5; done; bash "$0"', script]


def agendar_remocao(pasta_app, pid=None, executar=None):
    """Dispara a remoção do programa para logo depois que ele fechar (processo separado e independente).

    Args:
        pasta_app (str): pasta do app.
        pid (int | None): processo a esperar (padrão: o atual).
        executar (Callable | None): ``subprocess.Popen`` (injetável para testes).

    Returns:
        bool: True se a remoção foi agendada.
    """
    comando = comando_remocao(pasta_app, pid or os.getpid())
    if comando is None:
        return False
    opcoes = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL,
              "close_fds": True, "cwd": os.path.expanduser("~")}  # cwd fora da pasta que vai ser apagada
    if os.name == "nt":
        opcoes["creationflags"] = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        opcoes["start_new_session"] = True  # continua vivo depois que o programa fechar
    try:
        (executar or subprocess.Popen)(comando, **opcoes)
    except OSError:
        return False
    return True


def foi_reinicio(argumentos=None):
    """True quando o programa foi reaberto pela atualização (não conta como uso).

    Args:
        argumentos (list[str] | None): linha de comando (padrão: ``sys.argv``).
    """
    return "--reinicio" in (argumentos if argumentos is not None else sys.argv)
