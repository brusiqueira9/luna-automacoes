"""Adaptadores HTTP seguros para Home Assistant e Kodi.

Os segredos são recebidos pelo caller em memória. Este módulo não lê `.env`,
não grava tokens e não inclui credenciais em URLs, exceções ou logs.
"""

from __future__ import annotations

import base64
import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

from .erros import CodigoErro, ErroTransporte
from .transportes import Relogio, RelogioSistema, TransporteBox, TransporteKodi


Requestor = Callable[[Request, float], tuple[int, bytes]]


def _requestor_urllib(request: Request, timeout: float) -> tuple[int, bytes]:
    """Executa uma requisição sem registrar headers ou corpo."""

    try:
        with urlopen(request, timeout=timeout) as response:  # noqa: S310 - URL configurada pelo caller
            return int(response.status), response.read()
    except HTTPError as exc:
        raise ErroTransporte(
            _codigo_http(exc.code), f"HTTP {exc.code}"
        ) from exc
    except TimeoutError as exc:
        raise ErroTransporte(CodigoErro.TEMPO_ESGOTADO) from exc
    except URLError as exc:
        motivo = exc.reason
        if isinstance(motivo, ConnectionRefusedError):
            raise ErroTransporte(CodigoErro.CONEXAO_RECUSADA) from exc
        raise ErroTransporte(CodigoErro.ERRO_TRANSPORTE) from exc
    except ConnectionRefusedError as exc:
        raise ErroTransporte(CodigoErro.CONEXAO_RECUSADA) from exc


def _codigo_http(status: int) -> CodigoErro:
    if status in (401, 403):
        return CodigoErro.AUTENTICACAO_FALHOU
    if status in (408, 504):
        return CodigoErro.TEMPO_ESGOTADO
    if status == 404:
        return CodigoErro.NAO_SUPORTADO
    return CodigoErro.RESPOSTA_INVALIDA


def _json_response(status: int, body: bytes) -> Any:
    if status < 200 or status >= 300:
        raise ErroTransporte(_codigo_http(status), f"HTTP {status}")
    if not body:
        return None
    try:
        return json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ErroTransporte(CodigoErro.RESPOSTA_INVALIDA) from exc


@dataclass(frozen=True)
class ClienteHomeAssistant:
    """Cliente mínimo, sem persistência, para estados e serviços HA."""

    base_url: str
    access_token: str
    requestor: Requestor = _requestor_urllib

    def get_json(self, path: str, *, timeout: float) -> Any:
        request = Request(
            self._url(path),
            headers={"Authorization": f"Bearer {self.access_token}"},
            method="GET",
        )
        status, body = self.requestor(request, timeout)
        return _json_response(status, body)

    def post_json(
        self, path: str, payload: Mapping[str, Any], *, timeout: float
    ) -> Any:
        request = Request(
            self._url(path),
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.access_token}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        status, body = self.requestor(request, timeout)
        return _json_response(status, body)

    def _url(self, path: str) -> str:
        return self.base_url.rstrip("/") + "/" + path.lstrip("/")


@dataclass(frozen=True)
class TransporteAndroidTvRemote(TransporteBox):
    """Usa a entidade Android TV Remote já existente no Home Assistant."""

    cliente: ClienteHomeAssistant
    entity_id: str
    kodi_app_id: str
    media_player_entity_id: str | None = None

    def verificar_prontidao(
        self,
        *,
        timeout_conexao_segundos: float,
        timeout_operacao_segundos: float,
    ) -> None:
        estado = self.cliente.get_json(
            f"api/states/{quote(self.entity_id, safe='')}",
            timeout=timeout_conexao_segundos,
        )
        if not isinstance(estado, dict) or estado.get("state") in {"unknown", "unavailable"}:
            raise ErroTransporte(CodigoErro.CONEXAO_RECUSADA)

    def abrir_ou_focar_kodi(
        self,
        *,
        timeout_conexao_segundos: float,
        timeout_operacao_segundos: float,
    ) -> None:
        self.cliente.post_json(
            "api/services/remote/turn_on",
            {"entity_id": self.entity_id, "activity": self.kodi_app_id},
            timeout=timeout_operacao_segundos,
        )

    def obter_atividade_atual(
        self,
        *,
        timeout_conexao_segundos: float,
        timeout_operacao_segundos: float,
    ) -> str:
        estado = self.cliente.get_json(
            f"api/states/{quote(self.entity_id, safe='')}",
            timeout=timeout_conexao_segundos,
        )
        if not isinstance(estado, dict) or estado.get("state") in {"unknown", "unavailable"}:
            raise ErroTransporte(CodigoErro.CONEXAO_RECUSADA)
        atividade = (estado.get("attributes") or {}).get("current_activity")
        if not isinstance(atividade, str) or not atividade:
            raise ErroTransporte(CodigoErro.ESTADO_TELA_DESCONHECIDO)
        return atividade

    def abrir_kodi_por_media_player(
        self,
        *,
        timeout_conexao_segundos: float,
        timeout_operacao_segundos: float,
    ) -> None:
        """Envia uma abertura explícita por media_player, sem fallback automático."""

        if not self.media_player_entity_id:
            raise ErroTransporte(CodigoErro.NAO_SUPORTADO)
        self.cliente.post_json(
            "api/services/media_player/play_media",
            {
                "entity_id": self.media_player_entity_id,
                "media_content_type": "app",
                "media_content_id": self.kodi_app_id,
            },
            timeout=timeout_operacao_segundos,
        )

    def verificar_kodi_em_primeiro_plano(
        self,
        *,
        timeout_conexao_segundos: float,
        timeout_operacao_segundos: float,
    ) -> None:
        """Confirma o app atual no atributo reportado pelo Android TV Remote."""

        atividade = self.obter_atividade_atual(
            timeout_conexao_segundos=timeout_conexao_segundos,
            timeout_operacao_segundos=timeout_operacao_segundos,
        )
        if atividade != self.kodi_app_id:
            raise ErroTransporte(CodigoErro.APLICATIVO_NAO_CONFIRMADO)


@dataclass(frozen=True)
class TransporteKodiJsonRpc(TransporteKodi):
    """Confirma Kodi por JSON-RPC sem guardar credencial fora do objeto."""

    endpoint: str
    username: str
    password: str
    requestor: Requestor = _requestor_urllib
    relogio: Relogio = RelogioSistema()
    intervalo_sondagem_segundos: float = 1.0

    def ping(
        self,
        *,
        timeout_conexao_segundos: float,
        timeout_operacao_segundos: float,
    ) -> None:
        resultado = self.chamar_jsonrpc(
            "JSONRPC.Ping",
            timeout_conexao_segundos=timeout_conexao_segundos,
            timeout_operacao_segundos=timeout_operacao_segundos,
        )
        if resultado != "pong":
            raise ErroTransporte(CodigoErro.RESPOSTA_INVALIDA)

    def chamar_jsonrpc(
        self,
        metodo: str,
        parametros: Mapping[str, Any] | None = None,
        *,
        timeout_conexao_segundos: float,
        timeout_operacao_segundos: float,
    ) -> Any:
        credencial = base64.b64encode(
            f"{self.username}:{self.password}".encode("utf-8")
        ).decode("ascii")
        payload: dict[str, Any] = {
            "jsonrpc": "2.0",
            "method": metodo,
            "id": 1,
        }
        if parametros is not None:
            payload["params"] = dict(parametros)
        request = Request(
            self.endpoint,
            data=json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8"),
            headers={
                "Authorization": f"Basic {credencial}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        status, body = self.requestor(request, timeout_operacao_segundos)
        resposta = _json_response(status, body)
        if not isinstance(resposta, dict):
            raise ErroTransporte(CodigoErro.RESPOSTA_INVALIDA)
        erro = resposta.get("error")
        if isinstance(erro, dict):
            codigo = erro.get("code")
            if codigo == -32601:
                raise ErroTransporte(CodigoErro.NAO_SUPORTADO)
            raise ErroTransporte(CodigoErro.RESPOSTA_INVALIDA)
        return resposta.get("result")

    def aguardar_prontidao(
        self,
        *,
        timeout_conexao_segundos: float,
        timeout_operacao_segundos: float,
        intervalo_sondagem_segundos: float | None = None,
    ) -> None:
        """Sonda HTTP e confirma JSON-RPC sem repetir comandos de abertura."""

        inicio = self.relogio.monotonic()
        prazo = inicio + timeout_operacao_segundos
        intervalo = (
            self.intervalo_sondagem_segundos
            if intervalo_sondagem_segundos is None
            else intervalo_sondagem_segundos
        )
        if intervalo <= 0:
            raise ValueError("intervalo_sondagem_segundos deve ser maior que zero")
        while True:
            restante = prazo - self.relogio.monotonic()
            if restante <= 0:
                raise ErroTransporte(CodigoErro.TEMPO_ESGOTADO)

            try:
                self._sondar_http(
                    timeout=min(timeout_conexao_segundos, restante)
                )
                self.ping(
                    timeout_conexao_segundos=min(timeout_conexao_segundos, restante),
                    timeout_operacao_segundos=min(timeout_operacao_segundos, restante),
                )
                return None
            except ErroTransporte as excecao:
                if excecao.codigo in {
                    CodigoErro.AUTENTICACAO_FALHOU,
                    CodigoErro.NAO_SUPORTADO,
                    CodigoErro.RESPOSTA_INVALIDA,
                }:
                    raise

            restante = prazo - self.relogio.monotonic()
            if restante <= 0:
                raise ErroTransporte(CodigoErro.TEMPO_ESGOTADO)
            self.relogio.dormir(min(intervalo, restante))

    def _sondar_http(self, *, timeout: float) -> None:
        """Confirma que o servidor HTTP respondeu, mesmo que exija autenticação."""

        request = Request(
            self.endpoint,
            headers={"Accept": "application/json"},
            method="GET",
        )
        try:
            self.requestor(request, timeout)
        except ErroTransporte as excecao:
            # 401/403, 404 e resposta HTTP inválida provam que o servidor respondeu;
            # o Ping autenticado abaixo é a fonte de verdade para a prontidão.
            if excecao.codigo in {
                CodigoErro.AUTENTICACAO_FALHOU,
                CodigoErro.NAO_SUPORTADO,
                CodigoErro.RESPOSTA_INVALIDA,
            }:
                return
            raise
