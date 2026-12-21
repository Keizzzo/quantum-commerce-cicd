"""Contrato oficial do agente (enunciado do capstone): atender(texto, categoria) -> {"resposta", "categoria"}.

É a "porta de entrada" do agente para a esteira e para o front. Aqui fica o que não depende de LLM:
- sanitizar o texto que vem do cliente (HTML, emojis, caracteres de controle, tamanho);
- validar a categoria (uma das 6 oficiais, ou vazia para o roteador decidir);
- garantir o formato do dicionário devolvido.

A inteligência (roteador → RAG → especialista) continua em atendimento.py. Para plugar outro
agente (ex.: o multiagente LangGraph da disciplina de Agents), basta trocar a chamada abaixo.
"""

import html
import re
import unicodedata

import atendimento

TAMANHO_MAXIMO = 2000  # chamado maior que isso é cortado: limita custo e prompt injection por volume


def sanitizar(texto: str | None) -> str:
    """Limpa o texto do cliente antes de ele chegar ao LLM."""
    if not texto:
        return ""
    texto = re.sub(r"<[^>]*>", " ", texto)  # remove tags HTML (e-mails chegam com HTML)
    texto = html.unescape(texto)  # &amp; → &, &nbsp; → espaço
    texto = "".join(
        c
        for c in texto
        # "So" = símbolos como emojis; "C*" = caracteres de controle e invisíveis.
        # Quebra de linha e tab ficam (viram espaço logo abaixo), senão as palavras grudariam.
        if c in "\n\t" or (unicodedata.category(c) != "So" and not unicodedata.category(c).startswith("C"))
    )
    texto = re.sub(r"\s+", " ", texto).strip()
    return texto[:TAMANHO_MAXIMO]


def validar_categoria(categoria: str | None) -> str | None:
    """Categoria vazia → None (o roteador decide). Categoria fora das 6 oficiais → erro."""
    if categoria is None or not categoria.strip():
        return None
    categoria = categoria.strip().lower()
    if categoria not in atendimento.CATEGORIAS:
        raise ValueError(f"categoria inválida: {categoria!r}. Válidas: {', '.join(atendimento.CATEGORIAS)}")
    return categoria


def atender(
    texto: str, categoria: str | None = None, mostrar_politica: bool = False, versoes: dict | None = None
) -> dict:
    """Contrato oficial. Retorna {"resposta": str, "categoria": str}.

    Com mostrar_politica (feature flag do GitOps), acrescenta "documento": a política consultada.
    versoes escolhe o prompt de cada sub-agente (usado pelo canary); padrão: as versões estáveis.
    """
    limpo = sanitizar(texto)
    if not limpo:
        raise ValueError("o texto do chamado está vazio")
    resultado = atendimento.atender(limpo, validar_categoria(categoria), versoes)
    contrato = {"resposta": resultado["resposta"], "categoria": resultado["categoria"]}
    if mostrar_politica:
        contrato["documento"] = resultado["documento"]
    return contrato
