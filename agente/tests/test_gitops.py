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
    """Staging e produção diferem em VALORES, nunca em estrutura: senão a promoção vira adivinhação.

    rollout.canary.subagentes é um mapa cujo conteúdo É o valor (vazio em staging, {especialista: v2}
    num canary em produção), então conta como um campo só.
    """
    mapas_de_valor = {"rollout.canary.subagentes."}

    def campos(dado, prefixo=""):
        if not isinstance(dado, dict) or prefixo in mapas_de_valor:
            return {prefixo}
        return set().union(*(campos(v, f"{prefixo}{k}.") for k, v in dado.items()))

    staging, producao = (campos(ler(a)) for a in AMBIENTES)
    assert staging == producao, f"só em staging: {staging - producao}; só em produção: {producao - staging}"


def test_validacao_pega_os_erros_comuns():
    config = ler("staging")
    config["ambiente"] = "producao"
    config["agente"]["provedor"] = "gpt"
    config["agente"]["decodificacao"]["temperatura"] = 1.5
    config["agente"]["decodificacao"]["top_p"] = 0
    config["agente"]["subagentes"]["roteador"] = "v99"
    config["flags"]["kill_switch"] = "sim"
    config["agente"]["api_key"] = "sk-123"
    config["agente"]["github_token"] = "ghp-123"
    erros = " | ".join(configuracao.validar(config, "staging"))
    esperados = [
        "ambiente declarado",
        "provedor inválido",
        "temperatura",
        "top_p",
        "roteador-v99.txt",
        "kill_switch",
        "agente.api_key",
    ]
    for trecho in [*esperados, "agente.github_token"]:
        assert trecho in erros
    assert "max_tokens_resposta" not in erros  # "tokens" de tamanho de resposta não é segredo


def test_producao_so_faz_canary_do_que_ja_esta_em_staging():
    """Regra de promoção: a versão nova de produção tem de ser a que staging já roda (e o gate já avaliou)."""
    staging = ler("staging")["agente"]["subagentes"]
    canary = ler("producao")["rollout"]["canary"]
    for nome, versao in canary["subagentes"].items():
        assert versao == staging[nome], f"canary de {nome} em {versao}, mas staging roda {staging[nome]}"


@pytest.mark.parametrize(
    "mudanca, erro",
    [
        ({"ativo": True, "percentual": 5, "subagentes": {}}, "sem nenhuma versão nova"),
        ({"ativo": True, "percentual": 100, "subagentes": {"roteador": "v1"}}, "entre 1 e 99"),
        ({"ativo": False, "percentual": 150}, "inteiro de 0 a 100"),
        ({"subagentes": {"roteador": "v99"}}, "roteador-v99.txt"),
        ({"categorias_shadow": ["categoria_que_nao_existe"]}, "categoria inexistente"),
    ],
    ids=str,
)
def test_validacao_do_canary(mudanca, erro):
    config = ler("producao")
    config["rollout"]["canary"].update(mudanca)
    assert any(erro in e for e in configuracao.validar(config, "producao"))


def test_canary_nao_se_usa_em_staging():
    config = ler("staging")
    config["rollout"]["canary"].update({"ativo": True, "percentual": 5, "subagentes": {"roteador": "v1"}})
    assert any("não se usa em staging" in e for e in configuracao.validar(config, "staging"))
