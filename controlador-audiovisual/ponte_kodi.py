"""Cliente mínimo para solicitar o bridge Jarvis por JSON-RPC do Kodi."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any
from urllib.parse import urlencode

from .transportes import TransporteKodi


ID_ADDON_PONTE_JARVIS = "script.jarvis.bridge"


def _validar_titulo(titulo: object) -> str:
    if not isinstance(titulo, str):
        raise ValueError("título inválido")
    valor = " ".join(titulo.split())
    if not valor or len(valor) > 120 or any(ord(caractere) < 32 for caractere in valor):
        raise ValueError("título inválido")
    return valor


class PonteJarvisKodi:
    """Invoca somente a operação de pesquisa do addon próprio."""

    def __init__(self, transporte: TransporteKodi) -> None:
        self._transporte = transporte

    def solicitar_pesquisa(
        self,
        titulo: str,
        *,
        timeout_conexao_segundos: float,
        timeout_operacao_segundos: float,
    ) -> Any:
        titulo_validado = _validar_titulo(titulo)
        parametros: Mapping[str, Any] = {
            "addonid": ID_ADDON_PONTE_JARVIS,
            "params": "?" + urlencode({"operation": "search", "title": titulo_validado}),
            "wait": False,
        }
        return self._transporte.chamar_jsonrpc(
            "Addons.ExecuteAddon",
            parametros,
            timeout_conexao_segundos=timeout_conexao_segundos,
            timeout_operacao_segundos=timeout_operacao_segundos,
        )
