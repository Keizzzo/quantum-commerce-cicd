"""Testes da API que vai para o Azure Web Apps (sem rede: provedor simulado)."""

import os

import pytest
from fastapi.testclient import TestClient

import app
import configuracao
import llm

cliente = TestClient(app.app)


@pytest.fixture(autouse=True)
def sem_rede(monkeypatch):
    monkeypatch.setattr(llm, "PROVEDOR", "simulado")


def test_front_e_servido_na_raiz():
    resposta = cliente.get("/")
    assert resposta.status_code == 200
    assert "Atendimento Quantum Commerce" in resposta.text


def test_saude_informa_ambiente_e_commit(monkeypatch):
    monkeypatch.setenv("AMBIENTE", "staging")
    monkeypatch.setenv("COMMIT", "abc1234")
    dados = cliente.get("/saude").json()
    assert dados["status"] == "ok"
    assert dados["ambiente"] == "staging"
    assert dados["commit"] == "abc1234"


def test_commit_vem_do_versao_json_no_pacote(monkeypatch, tmp_path):
    monkeypatch.delenv("COMMIT", raising=False)
    (tmp_path / "versao.json").write_text('{"commit": "def5678"}')
    monkeypatch.setattr(app, "PASTA", tmp_path)
    assert app.commit() == "def5678"


def test_chamado_sem_categoria_o_roteador_decide():
    resposta = cliente.post("/chamado", json={"texto": "meu pedido está atrasado"})
    assert resposta.status_code == 200
    assert resposta.json()["categoria"] == "entrega"
    assert resposta.json()["resposta"]


def test_chamado_com_categoria():
    resposta = cliente.post("/chamado", json={"texto": "preciso de ajuda", "categoria": "falsificado"})
    assert resposta.json()["categoria"] == "falsificado"


@pytest.mark.parametrize(
    "corpo", [{"texto": ""}, {"texto": "<p></p>"}, {"texto": "oi", "categoria": "xyz"}], ids=str
)
def test_entrada_invalida_e_erro_422_e_nao_500(corpo):
    assert cliente.post("/chamado", json=corpo).status_code == 422


# --- GitOps: configuração do ambiente e feature flags -------------------------------------------


def com_flags(**flags) -> dict:
    return {"versao_config": "teste.1", "flags": {"kill_switch": False, "mostrar_politica": False, **flags}}


def test_kill_switch_manda_para_humano_sem_chamar_o_llm(monkeypatch):
    monkeypatch.setattr(app, "CONFIG", com_flags(kill_switch=True))

    def nao_pode_chamar(*args, **kwargs):
        raise AssertionError("com o kill switch ligado o LLM não pode ser chamado")

    monkeypatch.setattr(llm, "completar", nao_pode_chamar)
    dados = cliente.post("/chamado", json={"texto": "meu pedido está atrasado"}).json()
    assert dados["modo"] == "humano"
    assert dados["resposta"] == app.MENSAGEM_HUMANO
    assert dados["config_versao"] == "teste.1"


def test_kill_switch_continua_validando_a_entrada(monkeypatch):
    monkeypatch.setattr(app, "CONFIG", com_flags(kill_switch=True))
    assert cliente.post("/chamado", json={"texto": ""}).status_code == 422
    assert cliente.post("/chamado", json={"texto": "oi", "categoria": "xyz"}).status_code == 422


def test_mostrar_politica_acrescenta_o_documento(monkeypatch):
    texto = {"texto": "meu pedido está atrasado"}
    assert "documento" not in cliente.post("/chamado", json=texto).json()
    monkeypatch.setattr(app, "CONFIG", com_flags(mostrar_politica=True))
    dados = cliente.post("/chamado", json=texto).json()
    assert dados["documento"] == "entrega.md"
    assert dados["modo"] == "agente"


def test_saude_mostra_versao_da_config_e_flags(monkeypatch):
    monkeypatch.setattr(app, "CONFIG", com_flags())
    dados = cliente.get("/saude").json()
    assert dados["config_versao"] == "teste.1"
    assert dados["flags"] == {"kill_switch": False, "mostrar_politica": False}


@pytest.mark.parametrize("ambiente", ["staging", "producao"])
def test_aplicar_exporta_a_config_do_ambiente(monkeypatch, ambiente):
    variaveis = (
        "LLM_PROVEDOR",
        "LLM_MODELO",
        "PROMPT_ROTEADOR",
        "PROMPT_ESPECIALISTA",
        "LLM_TEMPERATURA",
        "LLM_TOP_P",
        "LLM_MAX_TOKENS_RESPOSTA",
    )
    for variavel in variaveis:
        monkeypatch.setenv(variavel, "valor-do-portal")  # monkeypatch restaura depois do teste
    config = configuracao.aplicar(ambiente)
    assert config["ambiente"] == ambiente
    assert os.environ["LLM_PROVEDOR"] == config["agente"]["provedor"]  # o Git vence o portal
    assert os.environ["LLM_TOP_P"] == str(config["agente"]["decodificacao"]["top_p"])
    assert os.environ["PROMPT_ROTEADOR"] == config["agente"]["subagentes"]["roteador"]


def test_sem_ambiente_nada_e_aplicado():
    assert configuracao.aplicar("") == {}
    assert configuracao.aplicar("desconhecido") == {}


def test_config_invalida_impede_a_subida(monkeypatch, tmp_path):
    arquivo = tmp_path / "gitops" / "staging" / "agents.yaml"
    arquivo.parent.mkdir(parents=True)
    arquivo.write_text("ambiente: staging\nagente: {provedor: gpt}\n", encoding="utf-8")
    monkeypatch.setattr(configuracao, "PASTA", tmp_path)
    with pytest.raises(ValueError, match="provedor inválido"):
        configuracao.carregar("staging")


# --- Canary e shadow ----------------------------------------------------------------------------


def com_canary(percentual: int) -> dict:
    canary = {
        "ativo": True,
        "percentual": percentual,
        "subagentes": {"roteador": "v1"},
        "categorias_shadow": ["fraude_vendedor", "artigo_proibido"],
    }
    return {**com_flags(), "rollout": {"canary": canary}}


def ids_no_canary(percentual: int, quantos: int = 1000) -> list[str]:
    return [f"cliente-{i}" for i in range(quantos) if configuracao.no_canary(f"cliente-{i}", percentual)]


def test_sorteio_respeita_o_percentual_e_e_estavel():
    assert 30 <= len(ids_no_canary(5)) <= 70  # ~5% de 1000
    assert ids_no_canary(5) == ids_no_canary(5)  # o mesmo cliente cai sempre do mesmo lado
    assert set(ids_no_canary(5)) <= set(ids_no_canary(25))  # ao subir 5 → 25%, quem já estava continua
    assert not configuracao.no_canary(None, 50)  # sem id: versão estável


def test_sem_canary_ativo_todos_recebem_a_estavel(monkeypatch):
    monkeypatch.setattr(app, "CONFIG", com_flags())
    dados = cliente.post("/chamado", json={"texto": "meu pedido atrasou", "cliente_id": "x"}).json()
    assert dados["versao"] == "estavel"


def test_cliente_no_canary_recebe_a_versao_nova(monkeypatch):
    monkeypatch.setattr(app, "CONFIG", com_canary(50))
    cliente_canary = ids_no_canary(50)[0]
    dados = cliente.post(
        "/chamado", json={"texto": "meu pedido atrasou", "cliente_id": cliente_canary}
    ).json()
    assert dados["versao"] == "canary"
    assert dados["canary"]["percentual"] == 50


def test_categoria_de_risco_roda_em_shadow(monkeypatch, capsys):
    """Fraude: mesmo sorteado para o canary, o cliente recebe a estável; a nova só vai para o log."""
    monkeypatch.setattr(app, "CONFIG", com_canary(50))
    cliente_canary = ids_no_canary(50)[0]
    texto = {"texto": "abri a caixa e estava vazia, é golpe", "cliente_id": cliente_canary}
    dados = cliente.post("/chamado", json=texto).json()
    assert dados["categoria"] == "fraude_vendedor"
    assert dados["versao"] == "estavel (canary em shadow)"
    log = capsys.readouterr().out
    assert '"evento": "shadow"' in log and '"concordam": true' in log


def test_erro_na_versao_em_shadow_nao_derruba_o_atendimento(monkeypatch):
    monkeypatch.setattr(app, "CONFIG", com_canary(50))
    original = app.atender.atender

    def falha_na_nova(texto, categoria=None, mostrar_politica=False, versoes=None):
        if versoes:
            raise RuntimeError("versão nova quebrada")
        return original(texto, categoria, mostrar_politica)

    monkeypatch.setattr(app.atender, "atender", falha_na_nova)
    texto = {"texto": "abri a caixa e estava vazia, é golpe", "cliente_id": ids_no_canary(50)[0]}
    resposta = cliente.post("/chamado", json=texto)
    assert resposta.status_code == 200
    assert resposta.json()["versao"] == "estavel (canary em shadow)"
