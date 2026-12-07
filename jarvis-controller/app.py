"""API interna mínima para pesquisa segura via Jarvis Bridge.

O módulo não executa reprodução, comandos arbitrários ou navegação Kodi.
"""

from __future__ import annotations

import hmac
import json
import logging
import os
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from time import monotonic, sleep
from typing import Any, Callable, Mapping

from controlador_audiovisual import (
    CodigoErro,
    ControladorUnificado,
    OperacaoAudiovisual,
    PedidoAudiovisual,
    ResultadoAudiovisual,
    PonteJarvisKodi,
    TransporteKodiJsonRpc,
)


MAX_BODY_BYTES = 4096
MAX_TITLE_LENGTH = 120
RESULT_WINDOW_ID = 12000
DEFAULT_RESULT_TIMEOUT_SECONDS = 45.0
DEFAULT_RESULT_INTERVAL_SECONDS = 1.0
LOGGER = logging.getLogger("jarvis_controller")


class RequisicaoInvalida(ValueError):
    """Payload externo que não atende ao contrato seguro."""


def _normalizar_texto(valor: object, *, campo: str, limite: int) -> str:
    if not isinstance(valor, str):
        raise RequisicaoInvalida(f"{campo} invalido")
    if any(ord(caractere) < 32 or ord(caractere) == 127 for caractere in valor):
        raise RequisicaoInvalida(f"{campo} invalido")
    texto = " ".join(valor.split())
    if not texto or len(texto) > limite:
        raise RequisicaoInvalida(f"{campo} invalido")
    return texto


def validar_requisicao(payload: object) -> tuple[str, str]:
    """Valida somente título e chave de idempotência, sem registrar valores."""

    if not isinstance(payload, dict):
        raise RequisicaoInvalida("payload invalido")
    titulo = _normalizar_texto(payload.get("filme"), campo="filme", limite=MAX_TITLE_LENGTH)
    idempotencia = _normalizar_texto(
        payload.get("idempotencia"), campo="idempotencia", limite=128
    )
    return titulo, idempotencia


class BridgeControllerService:
    """Adapta o contrato HTTP ao ControladorUnificado e à Bridge."""

    def __init__(
        self,
        controlador: ControladorUnificado,
        transporte_kodi: Any,
        *,
        relogio: Callable[[], float] = monotonic,
        dormir: Callable[[float], None] = sleep,
        timeout_resultados_segundos: float = DEFAULT_RESULT_TIMEOUT_SECONDS,
        intervalo_resultados_segundos: float = DEFAULT_RESULT_INTERVAL_SECONDS,
    ) -> None:
        self._controlador = controlador
        self._kodi = transporte_kodi
        self._relogio = relogio
        self._dormir = dormir
        self._timeout_resultados = timeout_resultados_segundos
        self._intervalo_resultados = intervalo_resultados_segundos

    def pesquisar(self, titulo: str, idempotencia: str) -> ResultadoAudiovisual:
        pedido = PedidoAudiovisual(
            OperacaoAudiovisual.PESQUISAR_TITULO_BRIDGE,
            idempotencia,
            titulo=titulo,
        )
        resultado = self._controlador.executar(pedido)
        if not resultado.sucesso:
            return resultado

        prazo = self._relogio() + self._timeout_resultados
        while self._relogio() < prazo:
            try:
                players = self._kodi.chamar_jsonrpc(
                    "Player.GetActivePlayers",
                    timeout_conexao_segundos=3.0,
                    timeout_operacao_segundos=5.0,
                )
                if not isinstance(players, list):
                    return self._erro(CodigoErro.RESPOSTA_INVALIDA)
                if players:
                    return self._erro(CodigoErro.REPRODUCAO_ATIVA)
                gui = self._kodi.chamar_jsonrpc(
                    "GUI.GetProperties",
                    {"properties": ["currentwindow"]},
                    timeout_conexao_segundos=3.0,
                    timeout_operacao_segundos=5.0,
                )
                janela = gui.get("currentwindow", {}) if isinstance(gui, dict) else {}
                janela_id = janela.get("id") if isinstance(janela, dict) else None
                if janela_id == RESULT_WINDOW_ID:
                    return ResultadoAudiovisual(
                        True,
                        "resultados_disponiveis",
                        dados={"janela_id": RESULT_WINDOW_ID, "players_ativos": 0},
                    )
            except Exception:  # noqa: BLE001 - fronteira sanitizada do serviço
                LOGGER.warning("falha_sondagem_resultados")
                return self._erro(CodigoErro.ERRO_TRANSPORTE)
            self._dormir(min(self._intervalo_resultados, max(0.0, prazo - self._relogio())))
        return self._erro(CodigoErro.RESULTADOS_NAO_CONFIRMADOS)

    @staticmethod
    def _erro(codigo: CodigoErro) -> ResultadoAudiovisual:
        return ResultadoAudiovisual(False, "erro", codigo, repetivel=False)


def resultado_json(resultado: ResultadoAudiovisual) -> dict[str, Any]:
    """Serializa somente o contrato sanitizado."""

    return resultado.para_dict_sanitizado()


class RequestHandler(BaseHTTPRequestHandler):
    """Handler HTTP com allowlist de rotas e autenticação por cabeçalho."""

    server: "ControllerHTTPServer"

    def do_GET(self) -> None:  # noqa: N802 - contrato BaseHTTPRequestHandler
        if self.path != "/healthz":
            self._responder(HTTPStatus.NOT_FOUND, {"erro": "not_found"})
            return
        self._responder(HTTPStatus.OK, {"status": "ok", "servico": "jarvis-controller"})

    def do_POST(self) -> None:  # noqa: N802 - contrato BaseHTTPRequestHandler
        if self.path != "/v1/search":
            self._responder(HTTPStatus.NOT_FOUND, {"erro": "not_found"})
            return
        recebido = self.headers.get("X-Jarvis-Controller-Key", "")
        if not hmac.compare_digest(recebido, self.server.chave):
            self._responder(HTTPStatus.UNAUTHORIZED, {"erro": "unauthorized"})
            return
        tamanho_texto = self.headers.get("Content-Length", "")
        try:
            tamanho = int(tamanho_texto)
        except ValueError:
            tamanho = -1
        if tamanho < 0 or tamanho > MAX_BODY_BYTES:
            self._responder(HTTPStatus.BAD_REQUEST, {"erro": "payload_invalido"})
            return
        try:
            payload = json.loads(self.rfile.read(tamanho).decode("utf-8"))
            titulo, idempotencia = validar_requisicao(payload)
            resultado = self.server.servico.pesquisar(titulo, idempotencia)
        except (UnicodeDecodeError, json.JSONDecodeError, RequisicaoInvalida):
            self._responder(HTTPStatus.BAD_REQUEST, {"erro": "payload_invalido"})
            return
        self._responder(
            HTTPStatus.OK if resultado.sucesso else HTTPStatus.CONFLICT,
            resultado_json(resultado),
        )

    def _responder(self, status: HTTPStatus, payload: Mapping[str, Any]) -> None:
        corpo = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)

    def log_message(self, formato: str, *args: object) -> None:
        LOGGER.info("http_request status=%s path=%s", args[1] if len(args) > 1 else "?", self.path)


class ControllerHTTPServer(ThreadingHTTPServer):
    """Estado injetado no servidor, sem credencial em log ou resposta."""

    def __init__(self, endereco: tuple[str, int], chave: str, servico: BridgeControllerService):
        super().__init__(endereco, RequestHandler)
        self.chave = chave
        self.servico = servico


def criar_servidor_por_ambiente() -> ControllerHTTPServer:
    chave = os.environ.get("JARVIS_CONTROLLER_KEY", "")
    if not chave:
        raise RuntimeError("JARVIS_CONTROLLER_KEY ausente")
    endpoint = os.environ["KODI_HOST"].rstrip("/")
    if not endpoint.endswith("/jsonrpc"):
        endpoint += "/jsonrpc"
    transporte = TransporteKodiJsonRpc(
        endpoint,
        os.environ["KODI_USER"],
        os.environ["KODI_PASSWORD"],
    )
    ponte = PonteJarvisKodi(transporte)
    controlador = ControladorUnificado(
        None,
        transporte,
        ponte_jarvis=ponte,
        timeout_conexao_segundos=3.0,
        timeout_operacao_segundos=15.0,
    )
    servico = BridgeControllerService(transporte_kodi=transporte, controlador=controlador)
    porta = int(os.environ.get("JARVIS_CONTROLLER_PORT", "8765"))
    return ControllerHTTPServer(("0.0.0.0", porta), chave, servico)


def main() -> None:
    logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"), format="%(message)s")
    servidor = criar_servidor_por_ambiente()
    LOGGER.info("jarvis_controller_ready")
    try:
        servidor.serve_forever()
    finally:
        servidor.server_close()


if __name__ == "__main__":
    main()
