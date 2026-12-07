"""Contrato local unificado para controle audiovisual seguro."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import Enum
import json
from threading import Lock
from typing import Any

from .brazuca import ControladorBrazuca
from .controlador import ControladorAudiovisual
from .erros import CodigoErro, ErroTransporte
from .ponte_kodi import PonteJarvisKodi
from .transportes import TransporteBox, TransporteKodi


class OperacaoAudiovisual(str, Enum):
    OBSERVAR = "observar"
    PREPARAR_KODI = "preparar_kodi"
    ABRIR_APLICATIVO = "abrir_aplicativo"
    ABRIR_KODI = "abrir_kodi"
    ABRIR_BRAZUCA = "abrir_brazuca"
    ABRIR_PESQUISA = "abrir_pesquisa"
    PESQUISAR_TITULO = "pesquisar_titulo"
    PESQUISAR_TITULO_BRIDGE = "pesquisar_titulo_bridge"
    CONSULTAR_RESULTADOS = "consultar_resultados"
    CONSULTAR_PLAYER = "consultar_player"
    CONSULTAR_VOLUME = "consultar_volume"
    NAVEGAR = "navegar"
    VOLTAR = "voltar"
    IR_PARA_INICIO = "ir_para_inicio"
    PAUSAR = "pausar"
    CONTINUAR = "continuar"
    PARAR = "parar"
    REPRODUZIR = "reproduzir"
    ENERGIA = "energia"


class EstadoBox(str, Enum):
    DESCONHECIDA = "box_unknown"
    INDISPONIVEL = "box_unavailable"
    DISPONIVEL = "box_available"


class EstadoKodi(str, Enum):
    DESCONHECIDO = "kodi_unknown"
    FORA_DE_PRIMEIRO_PLANO = "kodi_not_foreground"
    INICIALIZANDO = "kodi_starting"
    PRONTO = "kodi_ready"
    ERRO = "kodi_error"


class EstadoConteudo(str, Enum):
    DESCONHECIDO = "content_unknown"
    FECHADO = "content_closed"
    MENU_ABERTO = "menu_open"
    PESQUISA_ABERTA = "search_open"
    RESULTADOS_DISPONIVEIS = "results_available"
    REPRODUCAO_ATIVA = "active_playback"


class EstadoTela(str, Enum):
    DESCONHECIDA = "screen_unknown"
    NAO_CONTROLAVEL = "screen_not_controllable"


@dataclass(frozen=True)
class EstadoAudiovisual:
    box: EstadoBox
    kodi: EstadoKodi
    conteudo: EstadoConteudo
    tela: EstadoTela = EstadoTela.NAO_CONTROLAVEL
    janela_id: int | None = None
    atividade: str | None = None
    players_ativos: int | None = None


@dataclass(frozen=True)
class PedidoAudiovisual:
    operacao: OperacaoAudiovisual
    chave_idempotencia: str
    titulo: str | None = None
    parametros: Mapping[str, Any] = field(default_factory=dict)
    permitir_interrupcao: bool = False
    permitir_reproducao: bool = False
    permitir_energia: bool = False


@dataclass(frozen=True)
class ResultadoAudiovisual:
    sucesso: bool
    estado: str
    codigo_erro: CodigoErro | None = None
    dados: Mapping[str, Any] = field(default_factory=dict)
    repetivel: bool = False

    def para_dict_sanitizado(self) -> dict[str, Any]:
        return {
            "sucesso": self.sucesso,
            "estado": self.estado,
            "codigo_erro": self.codigo_erro.value if self.codigo_erro else None,
            "dados": dict(self.dados),
            "repetivel": self.repetivel,
        }


class ControladorUnificado:
    """Fachada local sem endpoint público e sem fallback silencioso."""

    _COMANDOS_NAVEGACAO = {
        "cima": "Input.Up",
        "baixo": "Input.Down",
        "esquerda": "Input.Left",
        "direita": "Input.Right",
        "selecionar": "Input.Select",
    }

    def __init__(
        self,
        transporte_box: TransporteBox,
        transporte_kodi: TransporteKodi,
        *,
        ponte_jarvis: PonteJarvisKodi | None = None,
        controlador_brazuca: ControladorBrazuca | None = None,
        controlador_preparacao: ControladorAudiovisual | None = None,
        timeout_conexao_segundos: float = 3.0,
        timeout_operacao_segundos: float = 10.0,
    ) -> None:
        self._box = transporte_box
        self._kodi = transporte_kodi
        self._ponte_jarvis = ponte_jarvis
        self._brazuca = controlador_brazuca or ControladorBrazuca(transporte_kodi)
        self._preparacao = controlador_preparacao or ControladorAudiovisual(
            transporte_box, transporte_kodi
        )
        self._timeout_conexao = timeout_conexao_segundos
        self._timeout_operacao = timeout_operacao_segundos
        self._bloqueio = Lock()
        self._idempotencias: dict[str, tuple[str, ResultadoAudiovisual]] = {}

    def observar(self) -> ResultadoAudiovisual:
        """Consulta disponibilidade, foreground, player e janela sem mutação."""

        try:
            self._box.verificar_prontidao(
                timeout_conexao_segundos=self._timeout_conexao,
                timeout_operacao_segundos=self._timeout_operacao,
            )
            atividade = self._box.obter_atividade_atual(
                timeout_conexao_segundos=self._timeout_conexao,
                timeout_operacao_segundos=self._timeout_operacao,
            )
        except Exception as excecao:  # noqa: BLE001 - fronteira do transporte
            return self._falha_observacao(self._normalizar_erro(excecao))

        if atividade != getattr(self._box, "kodi_app_id", None):
            codigo = (
                CodigoErro.CONFIRMACAO_MANUAL_NECESSARIA
                if atividade == "com.google.android.tvlauncher"
                else CodigoErro.ESTADO_TELA_DESCONHECIDO
            )
            return ResultadoAudiovisual(
                False,
                "launcher_android" if codigo == CodigoErro.CONFIRMACAO_MANUAL_NECESSARIA else "estado_desconhecido",
                codigo,
                {"box": EstadoBox.DISPONIVEL.value, "atividade_presente": True},
            )

        try:
            self._kodi.ping(
                timeout_conexao_segundos=self._timeout_conexao,
                timeout_operacao_segundos=self._timeout_operacao,
            )
            players = self._rpc("Player.GetActivePlayers")
            if not isinstance(players, list):
                raise ErroTransporte(CodigoErro.RESPOSTA_INVALIDA)
            gui = self._rpc("GUI.GetProperties", {"properties": ["currentwindow"]})
            janela = gui.get("currentwindow", {}) if isinstance(gui, dict) else {}
            janela_id = janela.get("id") if isinstance(janela, dict) else None
            return ResultadoAudiovisual(
                True,
                "kodi_pronto",
                dados={
                    "box": EstadoBox.DISPONIVEL.value,
                    "atividade": atividade,
                    "janela_id": janela_id,
                    "players_ativos": len(players),
                    "conteudo": (
                        EstadoConteudo.REPRODUCAO_ATIVA.value
                        if players
                        else EstadoConteudo.MENU_ABERTO.value
                    ),
                    "tela": EstadoTela.NAO_CONTROLAVEL.value,
                },
            )
        except Exception as excecao:  # noqa: BLE001 - fronteira do transporte
            erro = self._normalizar_erro(excecao)
            return ResultadoAudiovisual(
                False,
                "kodi_inicializando"
                if erro in {CodigoErro.CONEXAO_RECUSADA, CodigoErro.TEMPO_ESGOTADO}
                else "kodi_erro",
                erro,
                {"box": EstadoBox.DISPONIVEL.value, "atividade": atividade},
                repetivel=erro in {CodigoErro.CONEXAO_RECUSADA, CodigoErro.TEMPO_ESGOTADO},
            )

    def executar(self, pedido: PedidoAudiovisual) -> ResultadoAudiovisual:
        """Executa uma intenção com idempotência e lock para ações mutáveis."""

        chave = pedido.chave_idempotencia.strip()
        if not chave:
            return self._resultado_erro(CodigoErro.RESPOSTA_INVALIDA)
        assinatura = json.dumps(
            {
                "operacao": pedido.operacao.value,
                "titulo": pedido.titulo,
                "parametros": dict(pedido.parametros),
                "permitir_interrupcao": pedido.permitir_interrupcao,
                "permitir_reproducao": pedido.permitir_reproducao,
                "permitir_energia": pedido.permitir_energia,
            },
            ensure_ascii=False,
            sort_keys=True,
        )
        anterior = self._idempotencias.get(chave)
        if anterior:
            if anterior[0] != assinatura:
                return self._resultado_erro(CodigoErro.CONFLITO_IDEMPOTENCIA)
            return anterior[1]

        somente_leitura = pedido.operacao in {
            OperacaoAudiovisual.OBSERVAR,
            OperacaoAudiovisual.CONSULTAR_PLAYER,
            OperacaoAudiovisual.CONSULTAR_VOLUME,
        }
        if not somente_leitura and not self._bloqueio.acquire(blocking=False):
            return self._resultado_erro(CodigoErro.CONCORRENCIA_EM_ANDAMENTO)
        try:
            resultado = self._executar_sem_repetir(pedido)
            self._idempotencias[chave] = (assinatura, resultado)
            return resultado
        finally:
            if not somente_leitura:
                self._bloqueio.release()

    def _executar_sem_repetir(self, pedido: PedidoAudiovisual) -> ResultadoAudiovisual:
        if pedido.operacao == OperacaoAudiovisual.OBSERVAR:
            return self.observar()
        if pedido.operacao == OperacaoAudiovisual.PREPARAR_KODI:
            resultado = self._preparacao.preparar_reproducao()
            return ResultadoAudiovisual(
                resultado.sucesso,
                resultado.estado.value,
                resultado.codigo_erro,
                {"historico": [estado.value for estado in resultado.historico_estados]},
            )
        if pedido.operacao == OperacaoAudiovisual.PESQUISAR_TITULO:
            if not pedido.titulo:
                return self._resultado_erro(CodigoErro.TITULO_INVALIDO)
            resultado = self._brazuca.pesquisar(pedido.titulo)
            return ResultadoAudiovisual(
                resultado.sucesso,
                resultado.estado.value,
                resultado.codigo_erro,
                resultado.para_dict_sanitizado(),
            )
        if pedido.operacao == OperacaoAudiovisual.PESQUISAR_TITULO_BRIDGE:
            return self._pesquisar_titulo_bridge(pedido)
        if pedido.operacao == OperacaoAudiovisual.CONSULTAR_PLAYER:
            return self._consultar_player()
        if pedido.operacao == OperacaoAudiovisual.CONSULTAR_VOLUME:
            return self._consultar_volume()
        if pedido.operacao in {
            OperacaoAudiovisual.VOLTAR,
            OperacaoAudiovisual.IR_PARA_INICIO,
            OperacaoAudiovisual.NAVEGAR,
        }:
            return self._executar_navegacao(pedido)
        if pedido.operacao in {
            OperacaoAudiovisual.ABRIR_APLICATIVO,
            OperacaoAudiovisual.ABRIR_KODI,
            OperacaoAudiovisual.ENERGIA,
        }:
            return self._resultado_erro(CodigoErro.CONFIRMACAO_MANUAL_NECESSARIA)
        return self._resultado_erro(CodigoErro.NAO_SUPORTADO)

    def _pesquisar_titulo_bridge(self, pedido: PedidoAudiovisual) -> ResultadoAudiovisual:
        if self._ponte_jarvis is None or not pedido.titulo:
            return self._resultado_erro(CodigoErro.TITULO_INVALIDO)
        player = self._consultar_player()
        if not player.sucesso:
            return player
        if player.dados.get("players_ativos", 0):
            return self._resultado_erro(CodigoErro.REPRODUCAO_ATIVA)
        try:
            retorno = self._ponte_jarvis.solicitar_pesquisa(
                pedido.titulo,
                timeout_conexao_segundos=self._timeout_conexao,
                timeout_operacao_segundos=self._timeout_operacao,
            )
            if retorno not in {None, "OK"}:
                raise ErroTransporte(CodigoErro.RESPOSTA_INVALIDA)
            depois = self._consultar_player()
            if not depois.sucesso:
                return depois
            if depois.dados.get("players_ativos", 0):
                return self._resultado_erro(CodigoErro.REPRODUCAO_ATIVA)
            return ResultadoAudiovisual(
                True,
                "pesquisa_enviada",
                dados={"mecanismo": "jarvis_bridge", "players_ativos": 0},
            )
        except Exception as excecao:  # noqa: BLE001 - fronteira do transporte
            return self._resultado_erro(self._normalizar_erro(excecao))

    def _consultar_player(self) -> ResultadoAudiovisual:
        try:
            players = self._rpc("Player.GetActivePlayers")
            if not isinstance(players, list):
                raise ErroTransporte(CodigoErro.RESPOSTA_INVALIDA)
            return ResultadoAudiovisual(
                True,
                EstadoConteudo.REPRODUCAO_ATIVA.value if players else EstadoConteudo.FECHADO.value,
                dados={
                    "players_ativos": len(players),
                    "tipos": [item.get("type") for item in players if isinstance(item, dict)],
                },
            )
        except Exception as excecao:  # noqa: BLE001 - fronteira do transporte
            return self._resultado_erro(self._normalizar_erro(excecao))

    def _consultar_volume(self) -> ResultadoAudiovisual:
        try:
            propriedades = self._rpc(
                "Application.GetProperties", {"properties": ["volume", "muted"]}
            )
            if not isinstance(propriedades, dict):
                raise ErroTransporte(CodigoErro.RESPOSTA_INVALIDA)
            return ResultadoAudiovisual(
                True,
                "volume_consultado",
                dados={
                    "volume": propriedades.get("volume"),
                    "mudo": propriedades.get("muted"),
                },
            )
        except Exception as excecao:  # noqa: BLE001 - fronteira do transporte
            return self._resultado_erro(self._normalizar_erro(excecao))

    def _executar_navegacao(self, pedido: PedidoAudiovisual) -> ResultadoAudiovisual:
        if not pedido.permitir_interrupcao:
            return self._resultado_erro(CodigoErro.CONFIRMACAO_MANUAL_NECESSARIA)
        estado = self.observar()
        if not estado.sucesso:
            return estado
        player = self._consultar_player()
        if player.dados.get("players_ativos", 0):
            return self._resultado_erro(CodigoErro.REPRODUCAO_ATIVA)
        if pedido.operacao == OperacaoAudiovisual.VOLTAR:
            metodo = "Input.Back"
        elif pedido.operacao == OperacaoAudiovisual.IR_PARA_INICIO:
            metodo = "Input.Home"
        else:
            comando = str(pedido.parametros.get("comando", ""))
            metodo = self._COMANDOS_NAVEGACAO.get(comando, "")
        if not metodo:
            return self._resultado_erro(CodigoErro.NAO_SUPORTADO)
        try:
            retorno = self._rpc(metodo)
            if retorno not in {None, "OK"}:
                raise ErroTransporte(CodigoErro.RESPOSTA_INVALIDA)
            return ResultadoAudiovisual(
                True, "comando_executado", dados={"metodo": metodo}
            )
        except Exception as excecao:  # noqa: BLE001 - efeito externo incerto
            erro = self._normalizar_erro(excecao)
            if erro in {CodigoErro.TEMPO_ESGOTADO, CodigoErro.CONEXAO_RECUSADA}:
                erro = CodigoErro.EFEITO_INDETERMINADO
            return self._resultado_erro(erro)

    def _rpc(self, metodo: str, parametros: Mapping[str, Any] | None = None) -> Any:
        return self._kodi.chamar_jsonrpc(
            metodo,
            parametros,
            timeout_conexao_segundos=self._timeout_conexao,
            timeout_operacao_segundos=self._timeout_operacao,
        )

    @staticmethod
    def _resultado_erro(codigo: CodigoErro) -> ResultadoAudiovisual:
        return ResultadoAudiovisual(
            False,
            "erro",
            codigo,
            repetivel=codigo
            in {CodigoErro.CONEXAO_RECUSADA, CodigoErro.TEMPO_ESGOTADO},
        )

    @staticmethod
    def _falha_observacao(codigo: CodigoErro) -> ResultadoAudiovisual:
        estado = (
            EstadoBox.INDISPONIVEL.value
            if codigo in {CodigoErro.CONEXAO_RECUSADA, CodigoErro.TEMPO_ESGOTADO}
            else "estado_desconhecido"
        )
        return ResultadoAudiovisual(
            False,
            estado,
            codigo,
            repetivel=codigo
            in {CodigoErro.CONEXAO_RECUSADA, CodigoErro.TEMPO_ESGOTADO},
        )

    @staticmethod
    def _normalizar_erro(excecao: Exception) -> CodigoErro:
        if isinstance(excecao, ErroTransporte):
            return excecao.codigo
        if isinstance(excecao, TimeoutError):
            return CodigoErro.TEMPO_ESGOTADO
        if isinstance(excecao, ConnectionRefusedError):
            return CodigoErro.CONEXAO_RECUSADA
        return CodigoErro.ERRO_TRANSPORTE
