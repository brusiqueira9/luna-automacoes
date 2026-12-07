"""Política configurável de timeout, tentativas e backoff."""

from dataclasses import dataclass


@dataclass(frozen=True)
class PoliticaRetentativa:
    """Limites por etapa; os defaults vêm da especificação audiovisual."""

    max_tentativas: int = 3
    timeout_conexao_segundos: float = 3.0
    timeout_operacao_segundos: float = 10.0
    timeout_prontidao_kodi_segundos: float = 90.0
    intervalo_sondagem_kodi_segundos: float = 1.0
    atrasos_segundos: tuple[float, ...] = (1.0, 2.0, 4.0)

    def __post_init__(self) -> None:
        if self.max_tentativas < 1:
            raise ValueError("max_tentativas deve ser maior que zero")
        if self.timeout_conexao_segundos <= 0:
            raise ValueError("timeout_conexao_segundos deve ser maior que zero")
        if self.timeout_operacao_segundos <= 0:
            raise ValueError("timeout_operacao_segundos deve ser maior que zero")
        if not 0 < self.timeout_prontidao_kodi_segundos <= 90:
            raise ValueError(
                "timeout_prontidao_kodi_segundos deve estar entre zero e 90"
            )
        if not 0 < self.intervalo_sondagem_kodi_segundos <= self.timeout_prontidao_kodi_segundos:
            raise ValueError(
                "intervalo_sondagem_kodi_segundos deve ser positivo e menor que o timeout"
            )
        if any(atraso < 0 for atraso in self.atrasos_segundos):
            raise ValueError("atrasos_segundos não pode conter valores negativos")

    def atraso_apos_falha(self, numero_tentativa: int) -> float:
        """Seleciona um atraso limitado para a tentativa seguinte."""

        if not self.atrasos_segundos:
            return 0.0
        indice = min(numero_tentativa - 1, len(self.atrasos_segundos) - 1)
        return self.atrasos_segundos[indice]
