"""Controlador local e testável para preparar reprodução audiovisual."""

from .controlador import ControladorAudiovisual
from .brazuca import ControladorBrazuca, EstadoBrazuca, ResultadoBrazuca
from .adaptadores_http import (
    ClienteHomeAssistant,
    TransporteAndroidTvRemote,
    TransporteKodiJsonRpc,
)
from .erros import CodigoErro, ErroTransporte
from .credenciais import CredencialAusente, CredenciaisAudiovisuais, carregar_credenciais
from .modelos import EtapaPreparacao, EstadoPreparacao, ResultadoPreparacao
from .politica import PoliticaRetentativa
from .ponte_kodi import PonteJarvisKodi
from .unificado import (
    ControladorUnificado,
    EstadoAudiovisual,
    EstadoBox,
    EstadoConteudo,
    EstadoKodi,
    EstadoTela,
    OperacaoAudiovisual,
    PedidoAudiovisual,
    ResultadoAudiovisual,
)

__all__ = [
    "CodigoErro",
    "ControladorBrazuca",
    "ClienteHomeAssistant",
    "ControladorAudiovisual",
    "ErroTransporte",
    "CredencialAusente",
    "CredenciaisAudiovisuais",
    "carregar_credenciais",
    "EtapaPreparacao",
    "EstadoPreparacao",
    "EstadoBrazuca",
    "PoliticaRetentativa",
    "PonteJarvisKodi",
    "ResultadoPreparacao",
    "ResultadoBrazuca",
    "TransporteAndroidTvRemote",
    "TransporteKodiJsonRpc",
    "ControladorUnificado",
    "EstadoAudiovisual",
    "EstadoBox",
    "EstadoConteudo",
    "EstadoKodi",
    "EstadoTela",
    "OperacaoAudiovisual",
    "PedidoAudiovisual",
    "ResultadoAudiovisual",
]
