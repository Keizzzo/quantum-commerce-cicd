"""Configuração GitOps do agente: lê gitops/<ambiente>/agents.yaml e aplica antes de o agente subir.

    AMBIENTE=staging   → gitops/staging/agents.yaml
    AMBIENTE=producao  → gitops/prod/agents.yaml
    sem AMBIENTE       → nada é aplicado (uso local, testes e evals seguem as variáveis de ambiente)

O arquivo do Git VENCE as variáveis de ambiente para tudo que ele define (provedor, modelo,
temperatura...): é isso que impede alguém de mudar produção pelo portal do Azure sem PR.
Segredos (LLM_API_KEY etc.) nunca vêm do arquivo — continuam só nas variáveis de ambiente.
"""

import os
from pathlib import Path

import yaml

PASTA = Path(__file__).parent
PASTAS_POR_AMBIENTE = {"staging": "staging", "producao": "prod"}
PROVEDORES = {"simulado", "openai", "bedrock"}
_PALAVRAS_DE_SEGREDO = ("key", "chave", "senha", "password", "secret", "segredo", "credencia")


def caminho(ambiente: str) -> Path | None:
    """No pacote do Azure a pasta gitops/ fica ao lado do app; no repositório, um nível acima."""
    pasta = PASTAS_POR_AMBIENTE.get(ambiente)
    if pasta is None:
        return None
    for base in (PASTA, PASTA.parent):
        arquivo = base / "gitops" / pasta / "agents.yaml"
        if arquivo.exists():
            return arquivo
    return None


def validar(config: dict, ambiente: str) -> list[str]:
    """Erros de um agents.yaml (lista vazia = válido). Usado pelo app e pelos testes de dados."""
    erros = []
    if config.get("ambiente") != ambiente:
        erros.append(f"ambiente declarado {config.get('ambiente')!r} ≠ pasta do ambiente {ambiente!r}")
    if not str(config.get("versao_config", "")).strip():
        erros.append("versao_config ausente")
    agente = config.get("agente") or {}
    if agente.get("provedor") not in PROVEDORES:
        erros.append(f"provedor inválido: {agente.get('provedor')!r} (válidos: {sorted(PROVEDORES)})")
    for campo in ("prompt_versao", "modelo"):
        if not str(agente.get(campo, "")).strip():
            erros.append(f"agente.{campo} ausente")
    geracao = agente.get("geracao") or {}
    temperatura = geracao.get("temperatura")
    if not isinstance(temperatura, int | float) or not 0 <= temperatura <= 1:
        erros.append(f"temperatura deve estar entre 0 e 1: {temperatura!r}")
    tokens = geracao.get("max_tokens_resposta")
    if not isinstance(tokens, int) or not 20 <= tokens <= 1000:
        erros.append(f"max_tokens_resposta deve estar entre 20 e 1000: {tokens!r}")
    flags = config.get("flags") or {}
    for flag in ("kill_switch", "mostrar_politica"):
        if not isinstance(flags.get(flag), bool):
            erros.append(f"flags.{flag} deve ser true ou false")
    erros += [f"possível segredo no arquivo: {c}" for c in _chaves(config) if _parece_segredo(c)]
    return erros


def _parece_segredo(chave: str) -> bool:
    """Olha só o último nome da chave ("agente.api_key" → "api_key"); "max_tokens" não é segredo."""
    nome = chave.rsplit(".", 1)[-1]
    return any(p in nome for p in _PALAVRAS_DE_SEGREDO) or nome == "token" or nome.endswith("_token")


def _chaves(dado, prefixo: str = "") -> list[str]:
    if not isinstance(dado, dict):
        return []
    chaves = []
    for chave, valor in dado.items():
        nome = f"{prefixo}{chave}".lower()
        chaves += [nome, *_chaves(valor, nome + ".")]
    return chaves


def carregar(ambiente: str | None) -> dict:
    """Lê e valida a configuração do ambiente. Arquivo inválido derruba a subida (falha cedo)."""
    arquivo = caminho(ambiente or "")
    if arquivo is None:
        return {}
    config = yaml.safe_load(arquivo.read_text(encoding="utf-8")) or {}
    if erros := validar(config, ambiente):
        raise ValueError(f"{arquivo} inválido: " + "; ".join(erros))
    return config


def aplicar(ambiente: str | None = None) -> dict:
    """Exporta a configuração para as variáveis que llm.py e atendimento.py leem ao serem importados.

    Precisa ser chamada ANTES de importar o agente (ver app.py).
    """
    config = carregar(ambiente if ambiente is not None else os.environ.get("AMBIENTE"))
    if config:
        agente = config["agente"]
        os.environ["LLM_PROVEDOR"] = agente["provedor"]
        os.environ["LLM_MODELO"] = agente["modelo"]
        os.environ["PROMPT_VERSAO"] = agente["prompt_versao"]
        os.environ["LLM_TEMPERATURA"] = str(agente["geracao"]["temperatura"])
        os.environ["LLM_MAX_TOKENS_RESPOSTA"] = str(agente["geracao"]["max_tokens_resposta"])
    return config


def flag(config: dict, nome: str) -> bool:
    return bool((config.get("flags") or {}).get(nome, False))
