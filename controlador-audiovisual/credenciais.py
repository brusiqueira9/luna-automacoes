"""Carregamento controlado de credenciais do HomeLab.

O arquivo `.env` é lido somente pelo chamador autorizado. O token do Home
Assistant pode vir de uma variável de ambiente ou de um arquivo protegido pelo
DPAPI do usuário atual; nenhum segredo é incluído em exceções ou logs.
"""

from __future__ import annotations

import base64
import ctypes
from ctypes import wintypes
from dataclasses import dataclass
import os
from pathlib import Path


class CredencialAusente(RuntimeError):
    """Indica que uma credencial obrigatória não foi disponibilizada."""


@dataclass(frozen=True)
class CredenciaisAudiovisuais:
    """Credenciais já carregadas em memória para os adaptadores."""

    home_assistant_host: str
    home_assistant_token: str
    kodi_endpoint: str
    kodi_usuario: str
    kodi_senha: str


class _BlobWindows(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_byte))]


def _proteger_dpapi(valor: str) -> bytes:
    if os.name != "nt":
        raise OSError("DPAPI exige Windows")
    entrada = valor.encode("utf-8")
    memoria = ctypes.create_string_buffer(entrada)
    bloco_entrada = _BlobWindows(len(entrada), ctypes.cast(memoria, ctypes.POINTER(ctypes.c_byte)))
    bloco_saida = _BlobWindows()
    crypt32 = ctypes.windll.crypt32
    if not crypt32.CryptProtectData(ctypes.byref(bloco_entrada), None, None, None, None, 0, ctypes.byref(bloco_saida)):
        raise ctypes.WinError()
    try:
        return ctypes.string_at(bloco_saida.pbData, bloco_saida.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(bloco_saida.pbData)


def _desproteger_dpapi(valor: bytes) -> str:
    if os.name != "nt":
        raise OSError("DPAPI exige Windows")
    memoria = ctypes.create_string_buffer(valor)
    bloco_entrada = _BlobWindows(len(valor), ctypes.cast(memoria, ctypes.POINTER(ctypes.c_byte)))
    bloco_saida = _BlobWindows()
    crypt32 = ctypes.windll.crypt32
    if not crypt32.CryptUnprotectData(ctypes.byref(bloco_entrada), None, None, None, None, 0, ctypes.byref(bloco_saida)):
        raise ctypes.WinError()
    try:
        return ctypes.string_at(bloco_saida.pbData, bloco_saida.cbData).decode("utf-8")
    finally:
        ctypes.windll.kernel32.LocalFree(bloco_saida.pbData)


def salvar_token_home_assistant(token: str, caminho: Path) -> None:
    """Salva um token no arquivo DPAPI do usuário atual, fora do repositório."""

    if not token:
        raise ValueError("token vazio")
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_bytes(base64.b64encode(_proteger_dpapi(token)) + b"\n")


def ler_token_home_assistant(caminho: Path) -> str:
    """Lê um token DPAPI que só pode ser aberto pelo usuário atual."""

    try:
        protegido = base64.b64decode(caminho.read_bytes().strip(), validate=True)
        token = _desproteger_dpapi(protegido)
    except (OSError, ValueError, UnicodeDecodeError) as excecao:
        raise CredencialAusente("token Home Assistant indisponível") from excecao
    if not token:
        raise CredencialAusente("token Home Assistant vazio")
    return token


def ler_env(caminho: Path) -> dict[str, str]:
    """Lê pares simples `NOME=VALOR` sem divulgar os valores."""

    valores: dict[str, str] = {}
    for linha in caminho.read_text(encoding="utf-8").splitlines():
        linha = linha.strip()
        if not linha or linha.startswith("#") or "=" not in linha:
            continue
        nome, valor = linha.split("=", 1)
        valor = valor.strip()
        if len(valor) >= 2 and valor[0] == valor[-1] and valor[0] in "'\"":
            valor = valor[1:-1]
        valores[nome.strip()] = valor
    return valores


def carregar_credenciais(caminho_env: Path, *, caminho_token: Path | None = None) -> CredenciaisAudiovisuais:
    """Carrega somente as credenciais necessárias pelos adaptadores."""

    valores = ler_env(caminho_env)
    obrigatorios = ["HOME_ASSISTANT_LOCAL_HOST", "KODI_HOST", "KODI_USER", "KODI_PASSWORD"]
    ausentes = [nome for nome in obrigatorios if not valores.get(nome)]
    if ausentes:
        raise CredencialAusente("variáveis obrigatórias ausentes: " + ", ".join(ausentes))
    token = os.environ.get("HOME_ASSISTANT_ACCESS_TOKEN")
    if not token:
        caminho_token = caminho_token or Path(os.environ.get("LOCALAPPDATA", Path.home())) / "luna-automacoes" / "home-assistant-token.dpapi"
        token = ler_token_home_assistant(caminho_token)
    endpoint = valores["KODI_HOST"].rstrip("/")
    if not endpoint.endswith("/jsonrpc"):
        endpoint += "/jsonrpc"
    return CredenciaisAudiovisuais(
        home_assistant_host=valores["HOME_ASSISTANT_LOCAL_HOST"].rstrip("/"),
        home_assistant_token=token,
        kodi_endpoint=endpoint,
        kodi_usuario=valores["KODI_USER"],
        kodi_senha=valores["KODI_PASSWORD"],
    )
