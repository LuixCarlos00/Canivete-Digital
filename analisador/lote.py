"""Execução genérica em lote: um arquivo por vez, falha de um não para os outros, cancelamento para tudo.

Usado pelas ferramentas de imagem e de mídia. Cada arquivo é processado numa pasta
temporária e só vai para a pasta do usuário quando está completo (mesma regra do
``ConversorEmLote``), então cancelar nunca deixa arquivo pela metade.
"""

import os
import threading
from dataclasses import dataclass, field

from .downloader import mover_sem_sobrescrever, pasta_temporaria
from .ferramentas_pdf import ConversaoCancelada
from .utils import mensagem_de_erro_amigavel

_PREFIXO_TEMPORARIO = "analisador-lote-"  # começa com "analisador-": limpar_sobras_temporarias acha


@dataclass
class ItemProcessado:
    """Resultado de um arquivo processado com sucesso.

    Attributes:
        origem (str): arquivo de entrada.
        saida (str): arquivo gerado (vazio quando não valeu a pena gerar).
        detalhe (str): informação extra (ex.: tamanho antes → depois).
        aviso (str): algo que o usuário precisa saber, mesmo com sucesso.
    """

    origem: str
    saida: str
    detalhe: str = ""
    aviso: str = ""
    origens: tuple = field(init=False)

    def __post_init__(self):
        # Mesmo formato do ItemConvertido, para a tela tratar os dois do mesmo jeito.
        self.origens = (self.origem,)

    @property
    def saidas(self):
        """list[str]: arquivos gerados (lista, como no ``ItemConvertido``)."""
        return [self.saida] if self.saida else []


class ProcessadorEmLote:
    """Aplica uma função a cada arquivo da lista, com progresso e cancelamento.

    A função recebe ``(origem, pasta_temporaria, ao_progredir, verificar_cancelamento)`` e devolve
    ``(caminho_gerado | None, detalhe, aviso)``. O arquivo gerado é movido para ``pasta_saida``.
    """

    def __init__(self, pasta_saida):
        """
        Args:
            pasta_saida (str): pasta onde os resultados são salvos.
        """
        self.pasta_saida = pasta_saida
        self._cancelar = threading.Event()

    def cancelar(self):
        """Interrompe o lote no próximo ponto de verificação."""
        self._cancelar.set()

    def verificar(self):
        """Levanta ``ConversaoCancelada`` se o usuário pediu para cancelar."""
        if self._cancelar.is_set():
            raise ConversaoCancelada()

    def processar(self, arquivos, funcao, ao_progredir=None, ao_iniciar_item=None):
        """Processa todos os arquivos.

        Args:
            arquivos (list[str]): arquivos de entrada.
            funcao (Callable): ver docstring da classe.
            ao_progredir (Callable[[float], None] | None): progresso do item atual (0-100).
            ao_iniciar_item (Callable[[int, int, str], None] | None): (índice, total, arquivo).

        Returns:
            tuple[list[ItemProcessado], list[tuple[str, str]]]: (sucessos, falhas como (arquivo, mensagem)).

        Raises:
            ConversaoCancelada: o usuário cancelou; ``concluidos`` traz o que já foi salvo.
        """
        sucessos, falhas = [], []
        try:
            for indice, caminho in enumerate(arquivos, start=1):
                self.verificar()
                if ao_iniciar_item:
                    ao_iniciar_item(indice, len(arquivos), caminho)
                try:
                    sucessos.append(self._processar_um(caminho, funcao, ao_progredir))
                except ConversaoCancelada:
                    raise
                except Exception as erro:  # noqa: BLE001 - um arquivo ruim não deve parar o lote
                    if self._cancelar.is_set():
                        raise ConversaoCancelada() from erro
                    falhas.append((caminho, mensagem_de_erro_amigavel(erro)))
        except ConversaoCancelada as cancelamento:
            raise ConversaoCancelada(sucessos) from cancelamento
        return sucessos, falhas

    def _processar_um(self, caminho, funcao, ao_progredir):
        if not os.path.isfile(caminho):
            raise FileNotFoundError(f"Arquivo não encontrado: {os.path.basename(caminho)}")
        with pasta_temporaria(_PREFIXO_TEMPORARIO) as temp:
            gerado, detalhe, aviso = funcao(caminho, temp, ao_progredir, self.verificar)
            self.verificar()
            final = mover_sem_sobrescrever(gerado, self.pasta_saida, os.path.basename(gerado)) if gerado else ""
        return ItemProcessado(caminho, final, detalhe=detalhe, aviso=aviso)
