"""Conversão de documentos do Office (Word, Excel, PowerPoint) para PDF, com o LibreOffice.

O LibreOffice é gratuito e precisa estar instalado (é ele que abre e imprime o documento em PDF).
Cada conversão usa um perfil temporário próprio: assim ela funciona mesmo com o LibreOffice do
usuário aberto, e não mexe nas configurações dele.
"""

import glob
import os
import shutil
import subprocess
import tempfile
import threading
import time

from .ferramentas_pdf import ErroDocumento

EXTENSOES_OFFICE = ("*.docx", "*.doc", "*.odt", "*.rtf", "*.txt",
                    "*.xlsx", "*.xls", "*.ods", "*.csv",
                    "*.pptx", "*.ppt", "*.odp")
TIMEOUT_CONVERSAO_S = 180
URL_LIBREOFFICE = "https://www.libreoffice.org/download/download/"

_CAMINHOS_WINDOWS = (
    r"C:\Program Files\LibreOffice\program\soffice.exe",
    r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
)
_CAMINHO_MAC = "/Applications/LibreOffice.app/Contents/MacOS/soffice"


def _nada(*_args):
    """Callback vazio."""


def encontrar_libreoffice(procurar=shutil.which, existe=os.path.exists):
    """Acha o programa do LibreOffice (``soffice``).

    Args:
        procurar (Callable[[str], str | None]): busca no PATH; injetável para testes.
        existe (Callable[[str], bool]): confere caminhos fixos; injetável para testes.

    Returns:
        str | None: caminho do ``soffice``, ou None se não estiver instalado.
    """
    for nome in ("soffice", "libreoffice"):
        achado = procurar(nome)
        if achado:
            return achado
    return next((c for c in _CAMINHOS_WINDOWS + (_CAMINHO_MAC,) if existe(c)), None)


def _url_do_perfil(pasta):
    caminho = os.path.abspath(pasta).replace("\\", "/")
    return "file:///" + caminho.lstrip("/")


def converter_para_pdf(caminho, pasta_saida, ao_progredir=None, verificar_cancelamento=None,
                       soffice=None, criar_processo=None):
    """Converte um documento do Office para PDF com o LibreOffice.

    Args:
        caminho (str): documento (DOCX, XLSX, PPTX, ODT, RTF...).
        pasta_saida (str): pasta onde o PDF será criado (com o mesmo nome do documento).
        ao_progredir (Callable[[float], None] | None): recebe o percentual (só 0 e 100: o LibreOffice
            não informa o andamento).
        verificar_cancelamento (Callable[[], None] | None): levanta ``ConversaoCancelada``.
        soffice (str | None): caminho do LibreOffice (padrão: ``encontrar_libreoffice()``).
        criar_processo (Callable[..., subprocess.Popen] | None): injetável para testes.

    Returns:
        str: caminho do PDF criado.

    Raises:
        ErroDocumento: LibreOffice ausente, arquivo inexistente, falha ou demora excessiva.
        ConversaoCancelada: o usuário cancelou (o LibreOffice é encerrado).
    """
    progredir = ao_progredir or _nada
    verificar = verificar_cancelamento or _nada
    nome = os.path.basename(caminho)
    if not os.path.isfile(caminho):
        raise ErroDocumento(f"Arquivo não encontrado: {nome}")
    soffice = soffice or encontrar_libreoffice()
    if not soffice:
        raise ErroDocumento("Para converter documentos do Office é preciso o LibreOffice (gratuito). "
                            f"Instale em {URL_LIBREOFFICE} e tente de novo.")
    verificar()
    progredir(0)
    os.makedirs(pasta_saida, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="analisador-office-", ignore_cleanup_errors=True) as perfil:
        comando = [soffice, f"-env:UserInstallation={_url_do_perfil(perfil)}", "--headless", "--norestore",
                   "--convert-to", "pdf", "--outdir", pasta_saida, caminho]
        processo = (criar_processo or subprocess.Popen)(
            comando, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            encoding="utf-8", errors="replace")
        saida = _esperar(processo, verificar)
    esperado = os.path.join(pasta_saida, os.path.splitext(nome)[0] + ".pdf")
    if processo.returncode != 0 or not os.path.exists(esperado):
        # Alguns nomes viram outra coisa (ex.: acentos em sistemas antigos): procura o PDF gerado.
        gerados = glob.glob(os.path.join(pasta_saida, "*.pdf"))
        if processo.returncode == 0 and len(gerados) == 1:
            esperado = gerados[0]
        else:
            raise ErroDocumento(f"{nome}: o LibreOffice não conseguiu converter este arquivo. "
                                f"{(saida or '').strip()[-200:]}".strip())
    progredir(100)
    return esperado


def _esperar(processo, verificar):
    """Espera o LibreOffice terminar, conferindo o Cancelar e o tempo limite; devolve a saída dele."""
    saida = []
    leitor = threading.Thread(target=lambda: saida.append(processo.stdout.read() if processo.stdout else ""),
                              daemon=True)
    leitor.start()  # lê a saída numa thread: um PIPE cheio travaria o LibreOffice
    limite = time.monotonic() + TIMEOUT_CONVERSAO_S
    try:
        while processo.poll() is None:
            verificar()
            if time.monotonic() > limite:
                raise ErroDocumento("O LibreOffice demorou demais para converter este arquivo.")
            time.sleep(0.2)
    except BaseException:
        processo.kill()
        processo.wait()
        raise
    leitor.join(timeout=2)
    return "".join(saida)
