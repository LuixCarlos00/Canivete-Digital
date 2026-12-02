"""Resumo de textos (ex.: transcrições), sem interface gráfica.

Dois modos:

* **Local**: resumo extrativo (escolhe as frases mais representativas do próprio texto).
  Funciona sem internet e sem chave; não reescreve nada, só seleciona.
* **Claude**: envia o texto para a API da Anthropic com a chave do próprio usuário e recebe um
  resumo escrito. Precisa do pacote opcional ``anthropic`` e de internet.
"""

import os
import re
import threading
import unicodedata
from collections import Counter

MODO_LOCAL = "local"
MODO_CLAUDE = "claude"

MODOS_RESUMO = {
    MODO_LOCAL: "Local (sem internet, escolhe as frases principais)",
    MODO_CLAUDE: "Claude (IA, usa a sua chave de API)",
}

MODELO_CLAUDE = "claude-opus-5-5"
VARIAVEL_CHAVE = "ANTHROPIC_API_KEY"
# Sem limite, o padrão da biblioteca (10 min x novas tentativas) deixaria a tela travada muito tempo.
TIMEOUT_CLAUDE_S = 120

# Palavras muito comuns em português: não dizem nada sobre o assunto do texto.
_PALAVRAS_VAZIAS = frozenset("""
a o as os um uma uns umas de do da dos das em no na nos nas por pelo pela pelos pelas para pra
com sem sob sobre entre ate apos e ou mas que se como quando onde porque pois entao tambem ja
nao sim muito muita muitos muitas mais menos bem so isso isto aquilo esse essa esses essas este
esta estes estas aquele aquela eu tu ele ela nos vos eles elas voce voces me te lhe nos meu minha
seu sua seus suas nosso nossa ao aos a as foi era ser estar esta estao sao tem ter ha vai vou
la aqui ai assim tipo ne ta ok entao agora coisa coisas gente fazer faz fez pode podem
""".split())

_REGEX_FRASES = re.compile(r"(?<=[.!?…])\s+")
_REGEX_PALAVRAS = re.compile(r"[a-zà-ú0-9]+", re.IGNORECASE)


class ResumoCancelado(Exception):
    """O usuário cancelou o resumo."""


class ErroResumo(Exception):
    """Problema ao resumir; ``str(erro)`` é a mensagem para o usuário."""


def _sem_acento(texto):
    return "".join(c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn")


def dividir_frases(texto):
    """Quebra o texto em frases (por pontuação final; sem pontuação, em blocos de ~25 palavras).

    Legendas automáticas do YouTube vêm sem pontuação: sem os blocos, o texto inteiro seria
    uma frase só e o resumo seria o próprio texto.

    Args:
        texto (str): texto completo.

    Returns:
        list[str]: frases, na ordem original, sem vazios.
    """
    frases = [f.strip() for f in _REGEX_FRASES.split((texto or "").strip()) if f.strip()]
    resultado = []
    for frase in frases:
        palavras = frase.split()
        if len(palavras) <= 60:
            resultado.append(frase)
            continue
        resultado += [" ".join(palavras[i:i + 25]) for i in range(0, len(palavras), 25)]
    return resultado


def _palavras_relevantes(frase):
    return [p for p in (_sem_acento(w.lower()) for w in _REGEX_PALAVRAS.findall(frase))
            if p not in _PALAVRAS_VAZIAS and len(p) > 2]


def resumir_local(texto, max_frases=5):
    """Resumo extrativo: as frases com as palavras mais frequentes do texto, na ordem original.

    Args:
        texto (str): texto a resumir.
        max_frases (int): quantidade máxima de frases no resumo (>= 1).

    Returns:
        str: as frases escolhidas, separadas por espaço; o próprio texto se ele já for curto.

    Raises:
        ErroResumo: texto vazio ou ``max_frases`` menor que 1.
    """
    if max_frases < 1:
        raise ErroResumo("O resumo precisa ter pelo menos 1 frase.")
    frases = dividir_frases(texto)
    if not frases:
        raise ErroResumo("Não há texto para resumir.")
    if len(frases) <= max_frases:
        return " ".join(frases)
    frequencia = Counter(p for f in frases for p in _palavras_relevantes(f))
    maior = max(frequencia.values(), default=1)

    def nota(indice):
        palavras = _palavras_relevantes(frases[indice])
        # Média (não soma): senão frases longas sempre ganhariam.
        return sum(frequencia[p] / maior for p in palavras) / len(palavras) if palavras else 0.0

    escolhidas = sorted(sorted(range(len(frases)), key=nota, reverse=True)[:max_frases])
    return " ".join(frases[i] for i in escolhidas)


def chave_do_ambiente():
    """Chave de API da Anthropic configurada no sistema (variável ``ANTHROPIC_API_KEY``), se houver.

    Returns:
        str: a chave, ou "" se não houver.
    """
    return os.environ.get(VARIAVEL_CHAVE, "").strip()


_INSTRUCOES = (
    "Você resume transcrições de vídeos e áudios em português do Brasil. "
    "Escreva um resumo fiel ao texto, sem inventar informações: primeiro um parágrafo curto com a ideia "
    "geral, depois de 3 a 7 tópicos com os pontos principais. A transcrição pode vir sem pontuação ou "
    "com erros de reconhecimento de voz; interprete pelo contexto."
)


def _criar_cliente(chave):
    try:
        import anthropic
    except ImportError as erro:
        raise ErroResumo("O resumo com Claude precisa do pacote anthropic. "
                         "Instale com: pip install anthropic") from erro
    return anthropic.Anthropic(api_key=chave, timeout=TIMEOUT_CLAUDE_S, max_retries=1)


def _traduzir_erro_api(erro):
    """Mensagem clara para os erros da API (sem expor a chave)."""
    import anthropic

    if isinstance(erro, anthropic.AuthenticationError):
        return "A chave de API foi recusada. Confira se ela está correta."
    if isinstance(erro, anthropic.PermissionDeniedError):
        return "Esta chave de API não tem permissão para usar o modelo."
    if isinstance(erro, anthropic.RateLimitError):
        return "Limite de uso da API atingido. Espere um pouco e tente de novo."
    if isinstance(erro, anthropic.APITimeoutError):
        return "A API da Anthropic demorou demais para responder. Tente de novo."
    if isinstance(erro, anthropic.APIConnectionError):
        return "Sem conexão com a API da Anthropic. Verifique a internet."
    if isinstance(erro, anthropic.APIStatusError):
        return f"A API da Anthropic respondeu com erro ({erro.status_code}). Tente de novo mais tarde."
    # Mensagem fixa: o texto cru de um erro de rede poderia, em tese, conter cabeçalhos com a chave.
    return "Falha ao falar com a API da Anthropic. Tente de novo mais tarde."


def resumir_com_claude(texto, chave, modelo=MODELO_CLAUDE, criar_cliente=_criar_cliente):
    """Pede um resumo escrito ao Claude, usando a chave de API do usuário.

    Usa o fallback do lado do servidor: se o modelo principal recusar o pedido, a própria API
    tenta outro modelo na mesma chamada.

    Args:
        texto (str): texto a resumir.
        chave (str): chave de API da Anthropic do usuário.
        modelo (str): modelo do Claude.
        criar_cliente (Callable[[str], anthropic.Anthropic]): injetável para testes.

    Returns:
        str: o resumo.

    Raises:
        ErroResumo: texto vazio, sem chave, pacote ausente, recusa ou erro da API.
    """
    if not (texto or "").strip():
        raise ErroResumo("Não há texto para resumir.")
    if not (chave or "").strip():
        raise ErroResumo("Informe a sua chave de API da Anthropic.")
    cliente = criar_cliente(chave.strip())
    try:
        import anthropic

        erros_api = (anthropic.APIError,)
    except ImportError:  # cliente falso nos testes
        erros_api = ()
    try:
        resposta = cliente.beta.messages.create(
            model=modelo,
            max_tokens=16000,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            system=_INSTRUCOES,
            messages=[{"role": "user", "content": f"Resuma esta transcrição:\n\n{texto}"}],
        )
    except erros_api as erro:
        raise ErroResumo(_traduzir_erro_api(erro)) from erro
    if resposta.stop_reason == "refusal":
        raise ErroResumo("O Claude não aceitou resumir este texto.")
    resumo = "".join(bloco.text for bloco in resposta.content if bloco.type == "text").strip()
    if not resumo:
        raise ErroResumo("O Claude não devolveu nenhum texto.")
    return resumo


class Resumidor:
    """Roda o resumo numa tarefa cancelável (mesma interface das outras tarefas da tela).

    A chamada à API não pode ser interrompida no meio; cancelar descarta o resultado assim que ela volta.
    """

    def __init__(self, modo=MODO_LOCAL, chave="", resumir_local_=resumir_local, resumir_claude=resumir_com_claude):
        """
        Args:
            modo (str): ``MODO_LOCAL`` ou ``MODO_CLAUDE``.
            chave (str): chave de API (só no modo Claude).
            resumir_local_ (Callable[[str], str]): injetável para testes.
            resumir_claude (Callable[[str, str], str]): injetável para testes.
        """
        if modo not in MODOS_RESUMO:
            raise ValueError(f"Modo de resumo desconhecido: {modo}")
        self.modo = modo
        self._chave = chave
        self._local = resumir_local_
        self._claude = resumir_claude
        self._cancelar = threading.Event()

    def cancelar(self):
        """Descarta o resultado do resumo em andamento."""
        self._cancelar.set()

    def resumir(self, texto):
        """Resume o texto pelo modo escolhido.

        Args:
            texto (str): texto a resumir.

        Returns:
            str: o resumo.

        Raises:
            ErroResumo: problema ao resumir.
            ResumoCancelado: o usuário cancelou.
        """
        if self._cancelar.is_set():
            raise ResumoCancelado()
        resumo = self._local(texto) if self.modo == MODO_LOCAL else self._claude(texto, self._chave)
        if self._cancelar.is_set():
            raise ResumoCancelado()
        return resumo
