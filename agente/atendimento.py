"""Agente de atendimento da Quantum Commerce (versão mínima para os laboratórios).

Roteador (LLM) → recuperação (RAG por palavras sobre politicas/) → especialista (LLM).

É um substituto simples do multiagente LangGraph/CrewAI construído nas outras
disciplinas do MBA: o que importa aqui é a ESTEIRA que testa o agente, não o
agente em si. Para plugar o agente do seu grupo, mantenha a função atender()
devolvendo o mesmo dicionário.
"""

import json
import os
import re
import unicodedata
from functools import cache
from pathlib import Path

import llm

PASTA = Path(__file__).parent
CATEGORIAS = [
    "entrega",
    "divergente_defeito",
    "fraude_vendedor",
    "falsificado",
    "artigo_proibido",
    "devolucao_ressarcimento",
]
SUBAGENTES = ["roteador", "especialista"]
# Versão do prompt de cada sub-agente e tamanho máximo da resposta. No Azure vêm de
# gitops/<ambiente>/agents.yaml; na esteira (evals), das versões declaradas em staging.
VERSOES_PADRAO = {nome: os.environ.get(f"PROMPT_{nome.upper()}", "v1") for nome in SUBAGENTES}
MAX_TOKENS_RESPOSTA = int(os.environ.get("LLM_MAX_TOKENS_RESPOSTA", "160"))


def descrever(versoes: dict[str, str]) -> str:
    """Ex.: {"roteador": "v1", "especialista": "v2"} → "roteador-v1+especialista-v2"."""
    return "+".join(f"{nome}-{versoes[nome]}" for nome in SUBAGENTES)


PROMPT_VERSAO = descrever(VERSOES_PADRAO)
_STOPWORDS = set(
    "a o e de da do das dos em no na nos nas um uma para por com que se eu me meu minha ja ou".split()
)


def normalizar(texto: str) -> set[str]:
    texto = "".join(c for c in unicodedata.normalize("NFKD", texto.lower()) if not unicodedata.combining(c))
    return {p for p in re.findall(r"[a-z0-9]+", texto) if len(p) > 2 and p not in _STOPWORDS}


@cache
def politicas() -> dict[str, str]:
    return {a.name: a.read_text(encoding="utf-8") for a in sorted((PASTA / "politicas").glob("*.md"))}


def recuperar(chamado: str, categoria: str) -> dict:
    """RAG mínimo: o documento de política com mais palavras em comum com o chamado.

    O documento da categoria escolhida pelo roteador ganha bônus — é o
    sub-agente especialista consultando primeiro a sua própria política.
    Troque por embeddings + base vetorial quando a base crescer.
    """
    palavras = normalizar(chamado)

    def pontos(documento: str) -> float:
        bonus = 3 if documento == f"{categoria}.md" else 0
        return len(palavras & normalizar(politicas()[documento])) + bonus

    melhor = max(politicas(), key=pontos)
    return {"documento": melhor, "texto": politicas()[melhor]}


@cache
def prompt(nome: str, versao: str | None = None) -> str:
    """Lê o template prompts/<nome>-<versao>.txt. Com PROMPT_FONTE=mlflow, vem do Prompt Registry (Aula 5)."""
    if os.environ.get("PROMPT_FONTE") == "mlflow":
        import mlflow

        alias = os.environ.get("PROMPT_ALIAS", "producao")
        return mlflow.genai.load_prompt(f"prompts:/quantum-{nome}@{alias}").template
    versao = versao or VERSOES_PADRAO[nome]
    return (PASTA / "prompts" / f"{nome}-{versao}.txt").read_text(encoding="utf-8")


def preencher(template: str, **variaveis: str) -> str:
    for chave, valor in variaveis.items():
        template = template.replace("{{" + chave + "}}", valor)
    return template


def classificar(chamado: str, versao: str | None = None) -> str:
    saida = llm.completar(preencher(prompt("roteador", versao), chamado=chamado), max_tokens=30)
    achado = re.search(r'"categoria"\s*:\s*"([a-z_]+)"', saida)
    categoria = achado.group(1) if achado else ""
    return categoria if categoria in CATEGORIAS else "indefinida"


def atender(chamado: str, categoria: str | None = None, versoes: dict[str, str] | None = None) -> dict:
    """Sem categoria, o roteador decide; com categoria (vinda do classificador), ele é pulado.

    versoes escolhe o prompt de cada sub-agente nesta chamada (o canary usa isso); padrão: VERSOES_PADRAO.
    """
    versoes = {**VERSOES_PADRAO, **(versoes or {})}
    categoria = categoria or classificar(chamado, versoes["roteador"])
    trecho = recuperar(chamado, categoria)
    resposta = llm.completar(
        preencher(
            prompt("especialista", versoes["especialista"]),
            categoria=categoria,
            documento=trecho["documento"],
            contexto=trecho["texto"],
            chamado=chamado,
        ),
        max_tokens=MAX_TOKENS_RESPOSTA,
    )
    return {
        "categoria": categoria,
        "documento": trecho["documento"],
        "resposta": resposta.strip(),
        "prompt_versao": descrever(versoes),
        "modelo": f"{llm.PROVEDOR}:{llm.MODELO}",
    }


if __name__ == "__main__":
    import sys

    chamado = " ".join(sys.argv[1:]) or "Meu pedido está atrasado"
    print(json.dumps(atender(chamado), ensure_ascii=False, indent=2))
