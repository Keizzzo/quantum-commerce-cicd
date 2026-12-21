"""Testes unitários do contrato oficial atender(texto, categoria) — sem rede (provedor simulado).

Plano gerado com o Prompt 1 do plano de testes (ver docs/prompts-plano-de-testes.md):
(1) sanitização de HTML, emojis e caracteres especiais; (2) entradas nulas/vazias;
(3) categorias válidas e inválidas; (4) formato do dicionário devolvido.
"""

import pytest

import atender
import atendimento
import llm


@pytest.fixture(autouse=True)
def sem_rede(monkeypatch):
    monkeypatch.setattr(llm, "PROVEDOR", "simulado")


# (1) sanitização --------------------------------------------------------------


def test_remove_tags_html():
    assert atender.sanitizar("<p>Meu pedido <b>atrasou</b></p>") == "Meu pedido atrasou"


def test_converte_entidades_html():
    assert atender.sanitizar("Frete&nbsp;grátis &amp; rápido") == "Frete grátis & rápido"


def test_remove_emojis():
    assert atender.sanitizar("Cadê meu pedido?? 😡📦") == "Cadê meu pedido??"


def test_remove_caracteres_de_controle_e_invisiveis():
    assert atender.sanitizar("pedido\x00 atrasado​") == "pedido atrasado"


def test_quebra_de_linha_vira_espaco():
    assert atender.sanitizar("linha um\nlinha dois\t fim") == "linha um linha dois fim"


def test_mantem_acentos_e_simbolos_de_dinheiro():
    texto = "Paguei R$ 30,00 e não chegou — é golpe?"
    assert atender.sanitizar(texto) == texto


def test_corta_texto_muito_longo():
    assert len(atender.sanitizar("a" * 10_000)) == atender.TAMANHO_MAXIMO


# (2) entradas nulas / vazias -----------------------------------------------------


@pytest.mark.parametrize("texto", [None, "", "   ", "<br/>", "😡😡"])
def test_texto_vazio_depois_de_limpar_e_rejeitado(texto):
    with pytest.raises(ValueError, match="vazio"):
        atender.atender(texto, "entrega")


# (3) categorias ------------------------------------------------------------------


@pytest.mark.parametrize("categoria", atendimento.CATEGORIAS)
def test_categoria_valida_pula_o_roteador(monkeypatch, categoria):
    monkeypatch.setattr(atendimento, "classificar", lambda _: pytest.fail("não deveria chamar o roteador"))
    assert atender.atender("preciso de ajuda com meu pedido", categoria)["categoria"] == categoria


def test_categoria_e_normalizada():
    assert atender.validar_categoria("  ENTREGA ") == "entrega"


@pytest.mark.parametrize("categoria", [None, "", "  "])
def test_sem_categoria_o_roteador_decide(categoria):
    assert atender.atender("Abri a caixa e estava vazia", categoria)["categoria"] == "fraude_vendedor"


@pytest.mark.parametrize("categoria", ["xyz", "indefinida", "Entrega Rápida"])
def test_categoria_invalida_e_rejeitada(categoria):
    with pytest.raises(ValueError, match="categoria inválida"):
        atender.atender("meu pedido atrasou", categoria)


# (4) contrato do dicionário ------------------------------------------------------


def test_devolve_exatamente_resposta_e_categoria():
    resultado = atender.atender("meu pedido está atrasado", "entrega")
    assert set(resultado) == {"resposta", "categoria"}
    assert isinstance(resultado["resposta"], str) and resultado["resposta"]
    assert isinstance(resultado["categoria"], str)


def test_o_llm_recebe_o_texto_ja_limpo(monkeypatch):
    recebidos = []
    original = atendimento.atender
    monkeypatch.setattr(atendimento, "atender", lambda t, c, v=None: recebidos.append(t) or original(t, c, v))
    atender.atender("<p>meu pedido 📦 atrasou</p>", "entrega")
    assert recebidos == ["meu pedido atrasou"]
