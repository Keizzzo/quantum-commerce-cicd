"""Testes da API que vai para o Azure Web Apps (sem rede: provedor simulado)."""

import pytest
from fastapi.testclient import TestClient

import app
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
