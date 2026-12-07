"""Navegação determinística e sem reprodução para pesquisa no Brazuca Play."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum
import re
from typing import Any

from .erros import CodigoErro, ErroTransporte
from .transportes import Relogio, RelogioSistema, TransporteKodi


ADDON_ID = "plugin.video.BrazucaPlay.Matrix"
ADDON_ROOT = f"plugin://{ADDON_ID}/"
WINDOW_BUSY = 10138
WINDOW_KEYBOARD = 10103


class EstadoBrazuca(str, Enum):
    DESCONHECIDO = "unknown"
    KODI_PRONTO = "kodi_ready"
    BRAZUCA_ABERTO = "brazuca_open"
    MENU_IDENTIFICADO = "brazuca_menu_identified"
    PESQUISA_ABERTA = "search_open"
    RESULTADOS_DISPONIVEIS = "results_available"
    ERRO = "error"


@dataclass(frozen=True)
class ResultadoBrazuca:
    """Resultado sem URL completa, credencial, exceção ou corpo bruto."""

    sucesso: bool
    estado: EstadoBrazuca
    codigo_erro: CodigoErro | None = None
    historico: tuple[EstadoBrazuca, ...] = ()
    itens_identificados: tuple[str, ...] = ()
    titulo: str | None = None
    duracao_ms: int = 0

    def para_dict_sanitizado(self) -> dict[str, Any]:
        return {
            "sucesso": self.sucesso,
            "estado": self.estado.value,
            "codigo_erro": self.codigo_erro.value if self.codigo_erro else None,
            "historico": [estado.value for estado in self.historico],
            "itens_identificados": list(self.itens_identificados),
            "titulo_presente": self.titulo is not None,
            "duracao_ms": self.duracao_ms,
        }


class ControladorBrazuca:
    """Usa diretórios retornados pelo Kodi e nunca seleciona conteúdo de mídia."""

    def __init__(
        self,
        transporte: TransporteKodi,
        *,
        relogio: Relogio | None = None,
        timeout_operacao_segundos: float = 30.0,
        intervalo_sondagem_segundos: float = 0.5,
    ) -> None:
        if timeout_operacao_segundos <= 0:
            raise ValueError("timeout_operacao_segundos deve ser maior que zero")
        if not 0 < intervalo_sondagem_segundos <= timeout_operacao_segundos:
            raise ValueError("intervalo_sondagem_segundos inválido")
        self._transporte = transporte
        self._relogio = relogio or RelogioSistema()
        self._timeout = timeout_operacao_segundos
        self._intervalo = intervalo_sondagem_segundos

    def pesquisar(self, titulo: str) -> ResultadoBrazuca:
        inicio = self._relogio.monotonic()
        historico = [EstadoBrazuca.DESCONHECIDO]
        titulo_limpo = self._validar_titulo(titulo)
        if titulo_limpo is None:
            return self._falha(
                inicio,
                EstadoBrazuca.DESCONHECIDO,
                CodigoErro.TITULO_INVALIDO,
                historico,
                titulo=None,
            )

        try:
            self._transporte.ping(
                timeout_conexao_segundos=self._timeout,
                timeout_operacao_segundos=self._timeout,
            )
            historico.append(EstadoBrazuca.KODI_PRONTO)
            players = self._players_ativos()
            if players:
                return self._falha(
                    inicio,
                    EstadoBrazuca.KODI_PRONTO,
                    CodigoErro.REPRODUCAO_ATIVA,
                    historico,
                    titulo_limpo,
                )

            janela = self._rpc(
                "GUI.GetProperties",
                {"properties": ["currentwindow", "currentcontrol"]},
            )
            janela_id = self._janela_id(janela)
            if janela_id == WINDOW_KEYBOARD:
                return self._enviar_titulo(
                    inicio, historico, titulo_limpo
                )

            if self._controle_e_pesquisa(janela):
                self._rpc("Input.Select")
                self._aguardar_teclado()
                return self._enviar_titulo(
                    inicio, historico, titulo_limpo
                )

            raiz = self._enumerar_raiz()
            itens_raiz = self._arquivos(raiz)
            historico.append(EstadoBrazuca.BRAZUCA_ABERTO)
            labels_raiz = tuple(self._rotulo(item) for item in itens_raiz if self._rotulo(item))
            historico.append(EstadoBrazuca.MENU_IDENTIFICADO)
            filmes = self._encontrar(itens_raiz, "FILMES")
            if filmes is None:
                return self._falha(
                    inicio,
                    EstadoBrazuca.MENU_IDENTIFICADO,
                    CodigoErro.MENU_NAO_IDENTIFICADO,
                    historico,
                    titulo_limpo,
                    labels_raiz,
                )

            menu_filmes = self._arquivos(
                self._rpc(
                    "Files.GetDirectory",
                    {"directory": filmes["file"], "media": "video"},
                )
            )
            pesquisa = self._encontrar(menu_filmes, "PESQU")
            if pesquisa is None:
                return self._falha(
                    inicio,
                    EstadoBrazuca.MENU_IDENTIFICADO,
                    CodigoErro.PESQUISA_NAO_ABERTA,
                    historico,
                    titulo_limpo,
                    labels_raiz,
                )

            return self._falha(
                inicio,
                EstadoBrazuca.MENU_IDENTIFICADO,
                CodigoErro.PESQUISA_NAO_ABERTA,
                historico,
                titulo_limpo,
                labels_raiz,
            )
        except ErroTransporte as excecao:
            return self._falha(
                inicio,
                historico[-1],
                excecao.codigo,
                historico,
                titulo_limpo,
            )
        except (KeyError, TypeError, ValueError):
            return self._falha(
                inicio,
                historico[-1],
                CodigoErro.RESPOSTA_INVALIDA,
                historico,
                titulo_limpo,
            )

    def _enumerar_raiz(self) -> Any:
        self._transporte.chamar_jsonrpc(
            "Addons.ExecuteAddon",
            {"addonid": ADDON_ID, "params": "", "wait": False},
            timeout_conexao_segundos=self._timeout,
            timeout_operacao_segundos=self._timeout,
        )
        return self._rpc(
            "Files.GetDirectory", {"directory": ADDON_ROOT, "media": "video"}
        )

    @staticmethod
    def _controle_e_pesquisa(janela: Any) -> bool:
        if not isinstance(janela, Mapping):
            return False
        controle = janela.get("currentcontrol")
        if not isinstance(controle, Mapping):
            return False
        rotulo = ControladorBrazuca._rotulo(controle)
        return "pesqu" in rotulo.casefold()

    def _aguardar_teclado(self) -> None:
        prazo = self._relogio.monotonic() + self._timeout
        while True:
            restante = prazo - self._relogio.monotonic()
            if restante <= 0:
                raise ErroTransporte(CodigoErro.PESQUISA_NAO_ABERTA)
            janela = self._rpc("GUI.GetProperties", {"properties": ["currentwindow"]})
            janela_id = self._janela_id(janela)
            if janela_id == WINDOW_KEYBOARD:
                return
            if janela_id != WINDOW_BUSY:
                raise ErroTransporte(CodigoErro.PESQUISA_NAO_ABERTA)
            self._relogio.dormir(min(self._intervalo, restante))

    def _enviar_titulo(
        self,
        inicio: float,
        historico: list[EstadoBrazuca],
        titulo: str,
    ) -> ResultadoBrazuca:
        historico.append(EstadoBrazuca.PESQUISA_ABERTA)
        self._rpc("Input.SendText", {"text": titulo, "done": True})
        janela = self._rpc("GUI.GetProperties", {"properties": ["currentwindow"]})
        if self._janela_id(janela) != WINDOW_KEYBOARD:
            return self._falha(
                inicio,
                EstadoBrazuca.PESQUISA_ABERTA,
                CodigoErro.RESULTADOS_NAO_CONFIRMADOS,
                historico,
                titulo,
            )
        self._rpc("Input.Select")
        janela = self._aguardar_fim_da_pesquisa()
        players = self._players_ativos()
        if players:
            return self._falha(
                inicio,
                EstadoBrazuca.PESQUISA_ABERTA,
                CodigoErro.REPRODUCAO_ATIVA,
                historico,
                titulo,
            )
        controle = janela.get("currentcontrol", {}) if isinstance(janela, dict) else {}
        texto_controle = str(controle.get("label", "")) if isinstance(controle, dict) else ""
        if titulo.casefold() in texto_controle.casefold():
            historico.append(EstadoBrazuca.RESULTADOS_DISPONIVEIS)
            return ResultadoBrazuca(
                sucesso=True,
                estado=EstadoBrazuca.RESULTADOS_DISPONIVEIS,
                historico=tuple(historico),
                titulo=titulo,
                duracao_ms=self._duracao_ms(inicio),
            )
        return self._falha(
            inicio,
            EstadoBrazuca.PESQUISA_ABERTA,
            CodigoErro.RESULTADOS_NAO_CONFIRMADOS,
            historico,
            titulo,
        )

    def _aguardar_fim_da_pesquisa(self) -> Any:
        prazo = self._relogio.monotonic() + self._timeout
        while True:
            restante = prazo - self._relogio.monotonic()
            if restante <= 0:
                raise ErroTransporte(CodigoErro.RESULTADOS_NAO_CONFIRMADOS)
            janela = self._rpc(
                "GUI.GetProperties",
                {"properties": ["currentwindow", "currentcontrol"]},
            )
            janela_id = self._janela_id(janela)
            if janela_id not in {WINDOW_KEYBOARD, WINDOW_BUSY}:
                return janela
            self._relogio.dormir(min(self._intervalo, restante))

    def _rpc(self, metodo: str, parametros: Mapping[str, Any] | None = None) -> Any:
        return self._transporte.chamar_jsonrpc(
            metodo,
            parametros,
            timeout_conexao_segundos=self._timeout,
            timeout_operacao_segundos=self._timeout,
        )

    def _players_ativos(self) -> list[Mapping[str, Any]]:
        resultado = self._rpc("Player.GetActivePlayers")
        if not isinstance(resultado, list) or any(not isinstance(item, Mapping) for item in resultado):
            raise ErroTransporte(CodigoErro.RESPOSTA_INVALIDA)
        return resultado

    @staticmethod
    def _validar_uri_menu(caminho: Any) -> str:
        prefixo = f"plugin://{ADDON_ID}"
        if not isinstance(caminho, str) or not caminho.startswith(prefixo):
            raise ErroTransporte(CodigoErro.RESPOSTA_INVALIDA)
        restante = caminho[len(prefixo) :]
        if not restante.startswith("/?") or len(restante) <= 2:
            raise ErroTransporte(CodigoErro.RESPOSTA_INVALIDA)
        return caminho

    @staticmethod
    def _arquivos(resultado: Any) -> list[dict[str, Any]]:
        if not isinstance(resultado, dict) or not isinstance(resultado.get("files"), list):
            raise ErroTransporte(CodigoErro.RESPOSTA_INVALIDA)
        return [item for item in resultado["files"] if isinstance(item, dict)]

    @staticmethod
    def _rotulo(item: Mapping[str, Any]) -> str:
        return re.sub(r"\[[^\]]+\]", "", str(item.get("label", ""))).strip()

    @staticmethod
    def _encontrar(itens: list[dict[str, Any]], texto: str) -> dict[str, Any] | None:
        termo = texto.casefold()
        return next(
            (item for item in itens if termo in ControladorBrazuca._rotulo(item).casefold()),
            None,
        )

    @staticmethod
    def _janela_id(resultado: Any) -> int | None:
        janela = resultado.get("currentwindow", {}) if isinstance(resultado, dict) else {}
        valor = janela.get("id") if isinstance(janela, dict) else None
        return int(valor) if isinstance(valor, (int, float)) else None

    @staticmethod
    def _validar_titulo(titulo: str) -> str | None:
        if not isinstance(titulo, str):
            return None
        valor = " ".join(titulo.split())
        if not valor or len(valor) > 120 or any(ord(char) < 32 for char in valor):
            return None
        return valor

    def _falha(
        self,
        inicio: float,
        estado: EstadoBrazuca,
        codigo: CodigoErro,
        historico: list[EstadoBrazuca],
        titulo: str | None,
        itens: tuple[str, ...] = (),
    ) -> ResultadoBrazuca:
        historico.append(EstadoBrazuca.ERRO)
        return ResultadoBrazuca(
            sucesso=False,
            estado=estado,
            codigo_erro=codigo,
            historico=tuple(historico),
            itens_identificados=itens,
            titulo=titulo,
            duracao_ms=self._duracao_ms(inicio),
        )

    def _duracao_ms(self, inicio: float) -> int:
        return max(0, round((self._relogio.monotonic() - inicio) * 1000))
