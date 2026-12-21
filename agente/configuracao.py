"""Configuração GitOps do agente: lê gitops/<ambiente>/agents.yaml e aplica antes de o agente subir.

    AMBIENTE=staging   → gitops/staging/agents.yaml
    AMBIENTE=producao  → gitops/prod/agents.yaml
    sem AMBIENTE       → nada é aplicado (uso local, testes e evals seguem as variáveis de ambiente)

O arquivo do Git VENCE as variáveis de ambiente para tudo que ele define (provedor, modelo,
decodificação, versões de prompt...): é isso que impede alguém de mudar produção pelo portal do
Azure sem PR. Segredos (LLM_API_KEY etc.) nunca vêm do arquivo — só das variáveis de ambiente.

Na esteira (etapa 5), `python agente/configuracao.py --exportar-eval staging >> $GITHUB_ENV` faz o
eval usar as versões de prompt e a decodificação declaradas em staging (a versão candidata).
"""

import hashlib
import os
import sys
from pathlib import Path

import yaml

PASTA = Path(__file__).parent
PASTAS_POR_AMBIENTE = {"staging": "staging", "producao": "prod"}
PROVEDORES = {"simulado", "openai", "bedrock"}
SUBAGENTES = ("roteador", "especialista")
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


def _prompt_existe(nome: str, versao) -> bool:
    return isinstance(versao, str) and (PASTA / "prompts" / f"{nome}-{versao}.txt").exists()


def _categoria_existe(categoria) -> bool:
    return isinstance(categoria, str) and (PASTA / "politicas" / f"{categoria}.md").exists()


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
    if not str(agente.get("modelo", "")).strip():
        erros.append("agente.modelo ausente")
    decodificacao = agente.get("decodificacao") or {}
    for campo, minimo, maximo in (("temperatura", 0, 1), ("top_p", 0.01, 1)):
        valor = decodificacao.get(campo)
        if not isinstance(valor, int | float) or not minimo <= valor <= maximo:
            erros.append(f"{campo} deve estar entre {minimo} e {maximo}: {valor!r}")
    tokens = decodificacao.get("max_tokens_resposta")
    if not isinstance(tokens, int) or not 20 <= tokens <= 1000:
        erros.append(f"max_tokens_resposta deve estar entre 20 e 1000: {tokens!r}")
    subagentes = agente.get("subagentes") or {}
    for nome in SUBAGENTES:
        if not _prompt_existe(nome, subagentes.get(nome)):
            erros.append(f"subagentes.{nome}: prompt {nome}-{subagentes.get(nome)}.txt não existe")

    flags = config.get("flags") or {}
    for flag in ("kill_switch", "mostrar_politica"):
        if not isinstance(flags.get(flag), bool):
            erros.append(f"flags.{flag} deve ser true ou false")

    erros += _validar_canary((config.get("rollout") or {}).get("canary"), ambiente)
    erros += [f"possível segredo no arquivo: {c}" for c in _chaves(config) if _parece_segredo(c)]
    return erros


def _validar_canary(canary, ambiente: str) -> list[str]:
    if not isinstance(canary, dict):
        return ["rollout.canary ausente"]
    erros = []
    if not isinstance(canary.get("ativo"), bool):
        erros.append("rollout.canary.ativo deve ser true ou false")
    percentual = canary.get("percentual")
    if not isinstance(percentual, int) or not 0 <= percentual <= 100:
        erros.append(f"rollout.canary.percentual deve ser um inteiro de 0 a 100: {percentual!r}")
    versoes = canary.get("subagentes")
    if not isinstance(versoes, dict):
        erros.append("rollout.canary.subagentes deve ser um mapa (ex.: {roteador: v2})")
        versoes = {}
    for nome, versao in versoes.items():
        if nome not in SUBAGENTES or not _prompt_existe(nome, versao):
            erros.append(f"rollout.canary.subagentes.{nome}: prompt {nome}-{versao}.txt não existe")
    sombra = canary.get("categorias_shadow")
    if not isinstance(sombra, list) or not all(_categoria_existe(c) for c in sombra):
        erros.append(f"rollout.canary.categorias_shadow com categoria inexistente: {sombra!r}")
    if canary.get("ativo") is True:
        if ambiente == "staging":
            erros.append("canary não se usa em staging: lá a versão nova já roda a 100%")
        if not versoes:
            erros.append("canary ativo sem nenhuma versão nova em rollout.canary.subagentes")
        if isinstance(percentual, int) and not 1 <= percentual <= 99:
            erros.append("canary ativo precisa de percentual entre 1 e 99 (100% = promover a estável)")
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


def _variaveis(config: dict, com_modelo: bool) -> dict[str, str]:
    agente = config["agente"]
    decodificacao = agente["decodificacao"]
    variaveis = {f"PROMPT_{nome.upper()}": agente["subagentes"][nome] for nome in SUBAGENTES}
    variaveis |= {
        "LLM_TEMPERATURA": str(decodificacao["temperatura"]),
        "LLM_TOP_P": str(decodificacao["top_p"]),
        "LLM_MAX_TOKENS_RESPOSTA": str(decodificacao["max_tokens_resposta"]),
    }
    if com_modelo:
        variaveis |= {"LLM_PROVEDOR": agente["provedor"], "LLM_MODELO": agente["modelo"]}
    return variaveis


def aplicar(ambiente: str | None = None) -> dict:
    """Exporta a configuração para as variáveis que llm.py e atendimento.py leem ao serem importados.

    Precisa ser chamada ANTES de importar o agente (ver app.py).
    """
    config = carregar(ambiente if ambiente is not None else os.environ.get("AMBIENTE"))
    if config:
        os.environ.update(_variaveis(config, com_modelo=True))
    return config


def flag(config: dict, nome: str) -> bool:
    return bool((config.get("flags") or {}).get(nome, False))


def canary(config: dict) -> dict | None:
    """O bloco do canary, se estiver ativo; senão None."""
    bloco = (config.get("rollout") or {}).get("canary") or {}
    return bloco if bloco.get("ativo") else None


def no_canary(cliente_id: str | None, percentual: int) -> bool:
    """Sorteio ESTÁVEL: o mesmo cliente cai sempre do mesmo lado (session stickiness).

    O hash do id vira um número de 0 a 99; quem fica abaixo do percentual recebe a versão nova.
    Sem id não há como manter a pessoa no mesmo lado, então ela fica na versão estável.
    """
    if not cliente_id:
        return False
    balde = int(hashlib.sha256(cliente_id.encode()).hexdigest(), 16) % 100
    return balde < percentual


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] != "--exportar-eval":
        sys.exit("uso: python agente/configuracao.py --exportar-eval <ambiente>")
    # Só versões de prompt e decodificação: o provedor/modelo do eval é o da esteira (Ollama), não o do site
    for chave, valor in _variaveis(carregar(sys.argv[2]), com_modelo=False).items():
        print(f"{chave}={valor}")
