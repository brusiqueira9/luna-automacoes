"""Contratos injetáveis para integrações futuras, sem comportamento de rede."""

from collections.abc import Callable, Mapping
from typing import Any, Protocol


class TransporteBox(Protocol):
    """Contrato para Android TV Remote ou outro adaptador aprovado."""

    def verificar_prontidao(
        self,
        *,
        timeout_conexao_segundos: float,
        timeout_operacao_segundos: float,
    ) -> None:
        """Confirma disponibilidade sem enviar comando de energia."""

    def abrir_ou_focar_kodi(
        self,
        *,
        timeout_conexao_segundos: float,
        timeout_operacao_segundos: float,
    ) -> None:
        """Abre ou foca Kodi por um transporte autorizado pelo caller."""

    def obter_atividade_atual(
        self,
        *,
        timeout_conexao_segundos: float,
        timeout_operacao_segundos: float,
    ) -> str:
        """Lê a atividade Android sem enviar comando de navegação."""

    def verificar_kodi_em_primeiro_plano(
        self,
        *,
        timeout_conexao_segundos: float,
        timeout_operacao_segundos: float,
    ) -> None:
        """Confirma que o app Kodi está reportado como foreground."""


class TransporteKodi(Protocol):
    """Contrato para o JSON-RPC do Kodi."""

    def ping(
        self,
        *,
        timeout_conexao_segundos: float,
        timeout_operacao_segundos: float,
    ) -> None:
        """Confirma conectividade e resposta mínima do Kodi."""

    def aguardar_prontidao(
        self,
        *,
        timeout_conexao_segundos: float,
        timeout_operacao_segundos: float,
        intervalo_sondagem_segundos: float = 1.0,
    ) -> None:
        """Aguarda HTTP e JSON-RPC autenticado."""

    def chamar_jsonrpc(
        self,
        metodo: str,
        parametros: Mapping[str, Any] | None = None,
        *,
        timeout_conexao_segundos: float,
        timeout_operacao_segundos: float,
    ) -> Any:
        """Executa um método JSON-RPC já validado pelo caller."""


class Relogio(Protocol):
    """Relógio injetável para evitar espera real nos testes."""

    def monotonic(self) -> float:
        """Retorna tempo monotônico em segundos."""

    def dormir(self, segundos: float) -> None:
        """Aguarda o backoff configurado."""


class RegistradorEventos(Protocol):
    """Callback de eventos já sanitizados."""

    def __call__(self, evento: Mapping[str, object]) -> None:
        """Registra um evento sem receber exceção ou credencial."""


class RelogioSistema:
    """Implementação local usada apenas quando nenhum relógio é injetado."""

    @staticmethod
    def monotonic() -> float:
        import time

        return time.monotonic()

    @staticmethod
    def dormir(segundos: float) -> None:
        import time

        time.sleep(segundos)


RegistradorOpcional = Callable[[Mapping[str, object]], None]
