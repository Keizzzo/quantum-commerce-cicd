"""Testes de DADOS da configuração GitOps (etapa 3): gitops/<ambiente>/agents.yaml é válido?

Um YAML quebrado, um provedor digitado errado ou uma chave de API colada no arquivo seriam
publicados no próximo deploy. Estes testes barram isso no PR, antes do build.
"""

import pytest
import yaml

import configuracao

AMBIENTES = list(configuracao.PASTAS_POR_AMBIENTE)


def ler(ambiente: str) -> dict:
    arquivo = configuracao.caminho(ambiente)
    assert arquivo is not None, f"falta gitops/{configuracao.PASTAS_POR_AMBIENTE[ambiente]}/agents.yaml"
    return yaml.safe_load(arquivo.read_text(encoding="utf-8"))


@pytest.mark.parametrize("ambiente", AMBIENTES)
def test_configuracao_do_ambiente_e_valida(ambiente):
    erros = configuracao.validar(ler(ambiente), ambiente)
    assert not erros, "\n".join(erros)


def test_ambientes_tem_os_mesmos_campos():
    """Staging e produção diferem em VALORES, nunca em estrutura: senão a promoção vira adivinhação."""

    def campos(dado, prefixo=""):
        if not isinstance(dado, dict):
            return {prefixo}
        return set().union(*(campos(v, f"{prefixo}{k}.") for k, v in dado.items()))

    staging, producao = (campos(ler(a)) for a in AMBIENTES)
    assert staging == producao, f"só em staging: {staging - producao}; só em produção: {producao - staging}"


def test_validacao_pega_os_erros_comuns():
    config = ler("staging")
    config["ambiente"] = "producao"
    config["agente"]["provedor"] = "gpt"
    config["agente"]["geracao"]["temperatura"] = 1.5
    config["flags"]["kill_switch"] = "sim"
    config["agente"]["api_key"] = "sk-123"
    config["agente"]["github_token"] = "ghp-123"
    erros = " | ".join(configuracao.validar(config, "staging"))
    esperados = ["ambiente declarado", "provedor inválido", "temperatura", "kill_switch", "agente.api_key"]
    for trecho in [*esperados, "agente.github_token"]:
        assert trecho in erros
    assert "max_tokens_resposta" not in erros  # "tokens" de tamanho de resposta não é segredo
