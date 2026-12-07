"""Modelos de estado e resultado do controlador audiovisual."""

from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from .erros import CodigoErro


class EstadoPreparacao(str, Enum):
    """Estados observáveis da preparação, com valores estáveis de integração."""

    DESCONHECIDO = "unknown"
    BOX_OFFLINE = "box_offline"
    BOX_PRONTA = "box_ready"
    LAUNCHER_ANDROID = "android_launcher"
    KODI_EM_PRIMEIRO_PLANO = "kodi_foreground"
    KODI_INICIALIZANDO = "kodi_starting"
    KODI_PRONTO = "kodi_ready"
    BRAZUCA_ABERTO = "brazuca_open"
    MENU_BRAZUCA_IDENTIFICADO = "brazuca_menu_identified"
    PESQUISA_ABERTA = "search_open"
    RESULTADOS_DISPONIVEIS = "results_available"
    ERRO = "error"


class EtapaPreparacao(str, Enum):
    """Etapas locais da preparação."""

    PRONTIDAO_BOX = "box_readiness"
    ABERTURA_KODI = "kodi_open"
    CONFIRMACAO_KODI = "kodi_confirmation"
    PRONTIDAO_KODI = "kodi_readiness"


@dataclass(frozen=True)
class ResultadoPreparacao:
    """Resultado sem exceção, segredo ou mensagem produzida pelo transporte."""

    sucesso: bool
    estado: EstadoPreparacao
    etapa: EtapaPreparacao
    codigo_erro: CodigoErro | None
    tentativas_por_etapa: dict[EtapaPreparacao, int] = field(default_factory=dict)
    duracao_ms: int = 0
    tempo_prontidao_kodi_ms: int | None = None
    historico_estados: tuple[EstadoPreparacao, ...] = ()

    @property
    def tentativas(self) -> int:
        """Retorna o total de chamadas de transporte feitas nesta preparação."""

        return sum(self.tentativas_por_etapa.values())

    def para_dict_sanitizado(self) -> dict[str, Any]:
        """Serializa somente campos permitidos para logs e callers externos."""

        return {
            "sucesso": self.sucesso,
            "estado": self.estado.value,
            "etapa": self.etapa.value,
            "codigo_erro": self.codigo_erro.value if self.codigo_erro else None,
            "tentativas": self.tentativas,
            "tentativas_por_etapa": {
                etapa.value: tentativas
                for etapa, tentativas in self.tentativas_por_etapa.items()
            },
            "duracao_ms": self.duracao_ms,
            "tempo_prontidao_kodi_ms": self.tempo_prontidao_kodi_ms,
            "historico_estados": [estado.value for estado in self.historico_estados],
        }
