"""Erros internos estáveis para transportes audiovisuais."""

from enum import Enum


class CodigoErro(str, Enum):
    """Códigos que podem ser expostos sem revelar detalhes do transporte."""

    AUTENTICACAO_FALHOU = "auth_failed"
    CONEXAO_RECUSADA = "connection_refused"
    TEMPO_ESGOTADO = "timeout"
    NAO_SUPORTADO = "unsupported"
    RESPOSTA_INVALIDA = "invalid_response"
    ERRO_TRANSPORTE = "transport_error"
    ESTADO_TELA_DESCONHECIDO = "display_state_unknown"
    CONFIRMACAO_MANUAL_NECESSARIA = "manual_confirmation_required"
    APLICATIVO_NAO_CONFIRMADO = "app_not_confirmed"
    REPRODUCAO_ATIVA = "active_playback"
    MENU_NAO_IDENTIFICADO = "menu_not_identified"
    PESQUISA_NAO_ABERTA = "search_not_open"
    RESULTADOS_NAO_CONFIRMADOS = "results_not_confirmed"
    TITULO_INVALIDO = "invalid_title"
    CONCORRENCIA_EM_ANDAMENTO = "concurrency_in_progress"
    EFEITO_INDETERMINADO = "indeterminate_effect"
    CONFLITO_IDEMPOTENCIA = "idempotency_conflict"


class ErroTransporte(Exception):
    """Falha de um transporte; a mensagem nunca é copiada para o resultado."""

    def __init__(self, codigo: CodigoErro, detalhe_interno: str | None = None):
        super().__init__(detalhe_interno or codigo.value)
        self.codigo = codigo
