"""Utilitários rápidos: QR Code, estatísticas de texto, remoção de quebras de linha e senhas seguras."""

import os
import re
import secrets
import string
from dataclasses import dataclass

# Limite em bytes UTF-8 (letra acentuada ocupa 2): o QR versão 40 com correção M comporta 2331 bytes,
# e acima de ~2000 ele já fica denso demais para a câmera do celular ler.
TAMANHO_MAXIMO_QR = 2000

MINUSCULAS = string.ascii_lowercase
MAIUSCULAS = string.ascii_uppercase
NUMEROS = string.digits
SIMBOLOS = "!@#$%&*()-_=+[]{};:,.?/"

TAMANHO_MINIMO_SENHA = 4
TAMANHO_MAXIMO_SENHA = 128


class ErroUtilitario(Exception):
    """Entrada inválida num utilitário; ``str(erro)`` é a mensagem para o usuário."""


def gerar_qrcode(texto, destino, tamanho_modulo=10, borda=4):
    """Gera um PNG com o QR Code do texto ou link.

    Args:
        texto (str): link ou texto a codificar.
        destino (str): arquivo PNG a ser criado (a pasta é criada se não existir).
        tamanho_modulo (int): pixels de cada "quadradinho" do código.
        borda (int): margem branca em módulos (4 é o mínimo da norma para leitura confiável).

    Returns:
        str: o caminho do PNG criado.

    Raises:
        ErroUtilitario: texto vazio ou longo demais.
    """
    import qrcode  # import tardio: só quem gera QR Code precisa
    from qrcode.constants import ERROR_CORRECT_M

    conteudo = (texto or "").strip()
    if not conteudo:
        raise ErroUtilitario("Digite um link ou texto para gerar o QR Code.")
    if len(conteudo.encode("utf-8")) > TAMANHO_MAXIMO_QR:
        raise ErroUtilitario("Texto longo demais para um QR Code (no máximo ~2000 letras sem acento).")
    codigo = qrcode.QRCode(error_correction=ERROR_CORRECT_M, box_size=tamanho_modulo, border=borda)
    codigo.add_data(conteudo)
    try:
        codigo.make(fit=True)
    except ValueError as erro:  # "Invalid version": não coube nem na maior versão do QR Code
        raise ErroUtilitario("Texto longo demais para um QR Code.") from erro
    os.makedirs(os.path.dirname(os.path.abspath(destino)), exist_ok=True)
    codigo.make_image(fill_color="black", back_color="white").save(destino)
    return destino


def nome_arquivo_qrcode(texto, agora):
    """Nome legível para o PNG do QR Code, a partir do começo do texto.

    Args:
        texto (str): conteúdo do QR Code.
        agora (datetime): data/hora usada no nome.

    Returns:
        str: ex.: "QR exemplo.com_2026-12-02_10-30-00.png".
    """
    base = re.sub(r"^https?://(www\.)?", "", (texto or "").strip(), flags=re.IGNORECASE)
    base = re.sub(r'[\\/:*?"<>|\s]+', "_", base).strip("._")[:40] or "qrcode"
    return f"QR {base}_{agora:%Y-%m-%d_%H-%M-%S}.png"


@dataclass(frozen=True)
class EstatisticasTexto:
    """Contagens de um texto.

    Attributes:
        caracteres (int): todos os caracteres, inclusive espaços e quebras de linha.
        caracteres_sem_espacos (int): sem espaços, tabs e quebras de linha.
        palavras (int): sequências separadas por espaço.
        linhas (int): linhas (0 para texto vazio).
        paragrafos (int): blocos separados por linha em branco.
    """

    caracteres: int
    caracteres_sem_espacos: int
    palavras: int
    linhas: int
    paragrafos: int


def contar_texto(texto):
    """Conta caracteres, palavras, linhas e parágrafos.

    Args:
        texto (str): texto qualquer.

    Returns:
        EstatisticasTexto: as contagens.
    """
    texto = texto or ""
    return EstatisticasTexto(
        caracteres=len(texto),
        caracteres_sem_espacos=len(re.sub(r"\s", "", texto)),
        palavras=len(texto.split()),
        linhas=len(texto.splitlines()),
        paragrafos=len([p for p in re.split(r"\n\s*\n", texto) if p.strip()]),
    )


def remover_quebras_de_linha(texto, manter_paragrafos=True):
    """Junta linhas quebradas (ex.: texto copiado de PDF) numa linha só.

    Args:
        texto (str): texto com quebras de linha.
        manter_paragrafos (bool): True mantém a separação entre parágrafos (linha em branco).

    Returns:
        str: texto sem quebras dentro dos parágrafos, com espaços repetidos reduzidos a um.
    """
    texto = (texto or "").replace("\r\n", "\n").replace("\r", "\n")
    blocos = re.split(r"\n\s*\n", texto) if manter_paragrafos else [texto]
    # Palavra hifenizada no fim da linha ("compu-\ntador") volta a ser uma palavra só.
    juntos = [re.sub(r"\s+", " ", re.sub(r"(\w)-\n(\w)", r"\1\2", b)).strip() for b in blocos]
    return "\n\n".join(b for b in juntos if b)


def gerar_senha(tamanho=16, minusculas=True, maiusculas=True, numeros=True, simbolos=True, aleatorio=None):
    """Gera uma senha forte com o gerador criptográfico do sistema (``secrets``).

    Garante ao menos um caractere de cada grupo escolhido.

    Args:
        tamanho (int): quantidade de caracteres (4 a 128).
        minusculas (bool): incluir a-z.
        maiusculas (bool): incluir A-Z.
        numeros (bool): incluir 0-9.
        simbolos (bool): incluir símbolos.
        aleatorio (secrets.SystemRandom | None): injetável para testes.

    Returns:
        str: a senha.

    Raises:
        ErroUtilitario: nenhum grupo escolhido ou tamanho fora da faixa.
    """
    grupos = [g for g, usar in ((MINUSCULAS, minusculas), (MAIUSCULAS, maiusculas),
                                (NUMEROS, numeros), (SIMBOLOS, simbolos)) if usar]
    if not grupos:
        raise ErroUtilitario("Escolha pelo menos um tipo de caractere.")
    if not isinstance(tamanho, int) or not TAMANHO_MINIMO_SENHA <= tamanho <= TAMANHO_MAXIMO_SENHA:
        raise ErroUtilitario(f"O tamanho deve ficar entre {TAMANHO_MINIMO_SENHA} e {TAMANHO_MAXIMO_SENHA}.")
    if tamanho < len(grupos):
        raise ErroUtilitario("A senha é curta demais para ter todos os tipos de caractere escolhidos.")
    sorteio = aleatorio or secrets.SystemRandom()
    todos = "".join(grupos)
    caracteres = [sorteio.choice(g) for g in grupos]
    caracteres += [sorteio.choice(todos) for _ in range(tamanho - len(grupos))]
    sorteio.shuffle(caracteres)
    return "".join(caracteres)
