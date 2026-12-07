"""Orquestração local da preparação audiovisual."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
import json

from .erros import CodigoErro, ErroTransporte
from .modelos import EtapaPreparacao, EstadoPreparacao, ResultadoPreparacao
from .politica import PoliticaRetentativa
from .transportes import (
    RegistradorOpcional,
    Relogio,
    RelogioSistema,
    TransporteBox,
    TransporteKodi,
)


@dataclass(frozen=True)
class ResultadoEtapa:
    """Resultado interno de uma etapa; não é exposto ao caller."""

    codigo_erro: CodigoErro | None
    tentativas: int
    valor: object | None = None


class ControladorAudiovisual:
    """Confirma o estado atual da box e a prontidão do Kodi sem navegação cega."""

    def __init__(
        self,
        transporte_box: TransporteBox,
        transporte_kodi: TransporteKodi,
        *,
        politica: PoliticaRetentativa | None = None,
        relogio: Relogio | None = None,
        registrar: RegistradorOpcional | None = None,
    ) -> None:
        self._transporte_box = transporte_box
        self._transporte_kodi = transporte_kodi
        self._politica = politica or PoliticaRetentativa()
        self._relogio = relogio or RelogioSistema()
        self._registrar = registrar

    def preparar_reproducao(self) -> ResultadoPreparacao:
        """Retorna prontidão do Kodi, ou uma falha estável e sanitizada."""

        inicio = self._relogio.monotonic()
        historico = [EstadoPreparacao.DESCONHECIDO]
        tentativas: dict[EtapaPreparacao, int] = {}
        inicio_prontidao_kodi: float | None = None

        etapa = EtapaPreparacao.PRONTIDAO_BOX
        resultado = self._executar_etapa(
            etapa,
            self._transporte_box.verificar_prontidao,
        )
        tentativas[etapa] = resultado.tentativas
        if resultado.codigo_erro is not None:
            if resultado.codigo_erro in {
                CodigoErro.CONEXAO_RECUSADA,
                CodigoErro.TEMPO_ESGOTADO,
            }:
                historico.append(EstadoPreparacao.BOX_OFFLINE)
            return self._falha(
                inicio,
                etapa,
                resultado.codigo_erro,
                tentativas,
                historico,
            )

        historico.append(EstadoPreparacao.BOX_PRONTA)

        etapa = EtapaPreparacao.CONFIRMACAO_KODI
        resultado = self._executar_etapa(
            etapa,
            self._transporte_box.obter_atividade_atual,
        )
        tentativas[etapa] = resultado.tentativas
        if resultado.codigo_erro is not None:
            return self._falha(
                inicio,
                etapa,
                resultado.codigo_erro,
                tentativas,
                historico,
            )

        atividade = resultado.valor if isinstance(resultado.valor, str) else None
        if atividade != getattr(self._transporte_box, "kodi_app_id", None):
            if atividade == "com.google.android.tvlauncher":
                historico.append(EstadoPreparacao.LAUNCHER_ANDROID)
                codigo = CodigoErro.CONFIRMACAO_MANUAL_NECESSARIA
            else:
                historico.append(EstadoPreparacao.DESCONHECIDO)
                codigo = CodigoErro.ESTADO_TELA_DESCONHECIDO
            return self._falha(
                inicio,
                etapa,
                codigo,
                tentativas,
                historico,
            )

        historico.append(EstadoPreparacao.KODI_EM_PRIMEIRO_PLANO)
        historico.append(EstadoPreparacao.KODI_INICIALIZANDO)
        inicio_prontidao_kodi = self._relogio.monotonic()
        etapa = EtapaPreparacao.PRONTIDAO_KODI
        resultado = self._executar_etapa(
            etapa,
            self._transporte_kodi.aguardar_prontidao,
            permitir_repeticao=False,
            timeout_operacao_segundos=self._politica.timeout_prontidao_kodi_segundos,
            intervalo_sondagem_segundos=self._politica.intervalo_sondagem_kodi_segundos,
        )
        tentativas[etapa] = resultado.tentativas
        if resultado.codigo_erro is not None:
            return self._falha(
                inicio,
                etapa,
                resultado.codigo_erro,
                tentativas,
                historico,
                tempo_prontidao_kodi_ms=self._tempo_desde(
                    inicio_prontidao_kodi
                ),
            )

        historico.append(EstadoPreparacao.KODI_PRONTO)
        retorno = ResultadoPreparacao(
            sucesso=True,
            estado=EstadoPreparacao.KODI_PRONTO,
            etapa=etapa,
            codigo_erro=None,
            tentativas_por_etapa=tentativas,
            duracao_ms=self._duracao_ms(inicio),
            tempo_prontidao_kodi_ms=self._tempo_desde(inicio_prontidao_kodi),
            historico_estados=tuple(historico),
        )
        self._registrar_evento(retorno)
        return retorno

    def _executar_etapa(
        self,
        etapa: EtapaPreparacao,
        operacao: Callable[..., object],
        *,
        permitir_repeticao: bool = True,
        timeout_operacao_segundos: float | None = None,
        intervalo_sondagem_segundos: float | None = None,
    ) -> ResultadoEtapa:
        inicio = self._relogio.monotonic()
        limite = (
            self._politica.timeout_operacao_segundos
            if timeout_operacao_segundos is None
            else timeout_operacao_segundos
        )
        prazo = inicio + limite
        ultimo_codigo: CodigoErro | None = None

        for numero_tentativa in range(1, self._politica.max_tentativas + 1):
            restante = prazo - self._relogio.monotonic()
            if restante <= 0:
                ultimo_codigo = CodigoErro.TEMPO_ESGOTADO
                break

            try:
                parametros: dict[str, object] = {
                    "timeout_conexao_segundos": self._politica.timeout_conexao_segundos,
                    "timeout_operacao_segundos": min(limite, restante),
                }
                if intervalo_sondagem_segundos is not None:
                    parametros["intervalo_sondagem_segundos"] = intervalo_sondagem_segundos
                valor = operacao(**parametros)
                return ResultadoEtapa(None, numero_tentativa, valor=valor)
            except Exception as excecao:  # noqa: BLE001 - fronteira de transporte
                ultimo_codigo = self._normalizar_codigo(excecao)

            if not permitir_repeticao or not self._pode_repetir(ultimo_codigo):
                break
            if numero_tentativa == self._politica.max_tentativas:
                break

            atraso = self._politica.atraso_apos_falha(numero_tentativa)
            if self._relogio.monotonic() + atraso >= prazo:
                ultimo_codigo = CodigoErro.TEMPO_ESGOTADO
                break
            self._relogio.dormir(atraso)

        return ResultadoEtapa(ultimo_codigo or CodigoErro.ERRO_TRANSPORTE, numero_tentativa)

    def _falha(
        self,
        inicio: float,
        etapa: EtapaPreparacao,
        codigo_erro: CodigoErro,
        tentativas: dict[EtapaPreparacao, int],
        historico: list[EstadoPreparacao],
        tempo_prontidao_kodi_ms: int | None = None,
    ) -> ResultadoPreparacao:
        historico.append(EstadoPreparacao.ERRO)
        retorno = ResultadoPreparacao(
            sucesso=False,
            estado=EstadoPreparacao.ERRO,
            etapa=etapa,
            codigo_erro=codigo_erro,
            tentativas_por_etapa=tentativas,
            duracao_ms=self._duracao_ms(inicio),
            tempo_prontidao_kodi_ms=tempo_prontidao_kodi_ms,
            historico_estados=tuple(historico),
        )
        self._registrar_evento(retorno)
        return retorno

    def _registrar_evento(self, resultado: ResultadoPreparacao) -> None:
        if self._registrar is None:
            return
        evento: Mapping[str, object] = {
            "evento": "preparacao_audiovisual_concluida",
            "alvo": "controlador_audiovisual",
            "resultado": resultado.para_dict_sanitizado(),
        }
        try:
            self._registrar(evento)
        except Exception:  # noqa: BLE001 - observabilidade não pode alterar o fluxo
            pass

    def _duracao_ms(self, inicio: float) -> int:
        return max(0, round((self._relogio.monotonic() - inicio) * 1000))

    def _tempo_desde(self, inicio: float | None) -> int | None:
        if inicio is None:
            return None
        return self._duracao_ms(inicio)

    @staticmethod
    def _pode_repetir(codigo_erro: CodigoErro) -> bool:
        return codigo_erro in {
            CodigoErro.CONEXAO_RECUSADA,
            CodigoErro.TEMPO_ESGOTADO,
            CodigoErro.APLICATIVO_NAO_CONFIRMADO,
        }

    @staticmethod
    def _normalizar_codigo(excecao: Exception) -> CodigoErro:
        if isinstance(excecao, ErroTransporte):
            return excecao.codigo
        if isinstance(excecao, TimeoutError):
            return CodigoErro.TEMPO_ESGOTADO
        if isinstance(excecao, ConnectionRefusedError):
            return CodigoErro.CONEXAO_RECUSADA
        if isinstance(excecao, PermissionError):
            return CodigoErro.AUTENTICACAO_FALHOU
        if isinstance(excecao, json.JSONDecodeError):
            return CodigoErro.RESPOSTA_INVALIDA
        return CodigoErro.ERRO_TRANSPORTE
