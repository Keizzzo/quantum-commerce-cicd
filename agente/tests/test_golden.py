"""Testes de DADOS (etapa 3 da esteira): o golden dataset e os critérios do gate estão íntegros?

Por que existem: o agent gate só é confiável se a "prova" for confiável. Um CSV com categoria
digitada errada, um documento que não existe ou um trecho que não está na política faria o gate
reprovar (ou aprovar) pelo motivo errado. Estes testes rodam ANTES do eval, em segundos, sem LLM.
"""

import csv
import re
import unicodedata
from collections import Counter
from pathlib import Path

import pytest
import yaml

import atendimento

PASTA = Path(__file__).parent.parent
GOLDEN = PASTA / "golden" / "chamados.csv"
COLUNAS = ["chamado", "categoria", "documento", "trecho"]
MINIMO_POR_CATEGORIA = 5  # com menos casos, cada erro pesa demais e o gate vira loteria


def linhas() -> list[dict]:
    with GOLDEN.open(encoding="utf-8", newline="") as arquivo:
        return list(csv.DictReader(arquivo))


def normalizar(texto: str) -> str:
    texto = unicodedata.normalize("NFKD", texto.lower())
    return re.sub(r"\s+", " ", "".join(c for c in texto if not unicodedata.combining(c))).strip()


def test_golden_tem_exatamente_as_colunas_esperadas():
    with GOLDEN.open(encoding="utf-8", newline="") as arquivo:
        assert next(csv.reader(arquivo)) == COLUNAS


@pytest.mark.parametrize("coluna", COLUNAS)
def test_nenhum_campo_vazio(coluna):
    vazios = [i + 2 for i, linha in enumerate(linhas()) if not (linha[coluna] or "").strip()]
    assert not vazios, f"coluna {coluna!r} vazia nas linhas {vazios}"


def test_categorias_sao_as_6_oficiais():
    invalidas = {linha["categoria"] for linha in linhas()} - set(atendimento.CATEGORIAS)
    assert not invalidas, f"categorias fora da lista oficial: {invalidas}"


def test_todas_as_categorias_tem_casos_suficientes():
    contagem = Counter(linha["categoria"] for linha in linhas())
    faltando = {c: contagem[c] for c in atendimento.CATEGORIAS if contagem[c] < MINIMO_POR_CATEGORIA}
    assert not faltando, f"categorias com menos de {MINIMO_POR_CATEGORIA} casos: {faltando}"


def test_documentos_de_referencia_existem():
    inexistentes = {linha["documento"] for linha in linhas()} - set(atendimento.politicas())
    assert not inexistentes, f"documentos citados que não existem em politicas/: {inexistentes}"


def test_trecho_anotado_esta_mesmo_na_politica():
    """A resposta certa precisa existir no documento — senão o agente nunca conseguiria acertar."""
    ausentes = [
        (linha["documento"], linha["trecho"])
        for linha in linhas()
        if normalizar(linha["trecho"]) not in normalizar(atendimento.politicas()[linha["documento"]])
    ]
    assert not ausentes, f"trechos que não aparecem na política: {ausentes}"


def test_sem_chamados_duplicados():
    repetidos = [c for c, n in Counter(normalizar(linha["chamado"]) for linha in linhas()).items() if n > 1]
    assert not repetidos, f"chamados duplicados: {repetidos}"


def test_limites_do_gate_sao_coerentes():
    limites = yaml.safe_load((PASTA / "limites.yaml").read_text(encoding="utf-8"))
    assert set(limites["piso"]) == {"roteamento", "recuperacao", "resposta"}
    assert all(0 <= piso <= 1 for piso in limites["piso"].values())
    assert 0 <= limites["tolerancia_ruido"] < 1
    especificos = limites.get("piso_por_categoria") or {}
    assert set(especificos) <= set(atendimento.CATEGORIAS), "piso_por_categoria com categoria que não existe"
    for camadas in especificos.values():
        assert set(camadas) <= {"roteamento", "recuperacao", "resposta"}
        assert all(0 <= piso <= 1 for piso in camadas.values())
