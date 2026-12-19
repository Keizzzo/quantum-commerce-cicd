"""Testes do agent gate: a regra do enunciado, sem LLM e sem rede."""

import json

import yaml

import agent_gate

LIMITES = yaml.safe_load((agent_gate.PASTA / "limites.yaml").read_text(encoding="utf-8"))


def categoria(rot, rec, res):
    return {"roteamento": rot, "recuperacao": rec, "resposta": res}


def test_categoria_piora_mesmo_com_media_melhor():
    """O caso fraude_vendedor do enunciado: a média sobe, mas uma categoria regride."""
    baseline = {"fraude_vendedor": categoria(1.0, 1.0, 1.0), "entrega": categoria(0.33, 0.33, 0.33)}
    candidato = {"fraude_vendedor": categoria(0.33, 0.33, 0.33), "entrega": categoria(1.0, 1.0, 1.0)}

    assert agent_gate.media(candidato, "roteamento") == agent_gate.media(baseline, "roteamento")
    motivos = agent_gate.avaliar(candidato, baseline, LIMITES)
    assert any("fraude_vendedor/roteamento: regrediu" in m for m in motivos)


def test_um_caso_a_menos_e_ruido():
    """Cair 1 de 6 casos (≈17 p.p.) foi o ruído máximo medido em 4 execuções: não reprova."""
    baseline = {"entrega": categoria(0.833, 0.833, 1.0)}
    candidato = {"entrega": categoria(0.667, 0.667, 0.833)}
    assert agent_gate.avaliar(candidato, baseline, LIMITES) == []


def test_dois_casos_a_menos_e_regressao():
    """Cair 2 de 6 nunca aconteceu sem mudança no agente: é regressão, mesmo acima do piso."""
    baseline = {"entrega": categoria(1.0, 1.0, 1.0)}
    candidato = {"entrega": categoria(0.667, 0.667, 0.667)}
    motivos = agent_gate.avaliar(candidato, baseline, LIMITES)
    assert len(motivos) == 3
    assert all("regrediu" in m for m in motivos)


def test_tres_casos_a_menos_e_regressao():
    baseline = {"entrega": categoria(0.83, 0.83, 0.83)}
    candidato = {"entrega": categoria(0.33, 0.33, 0.33)}
    motivos = agent_gate.avaliar(candidato, baseline, LIMITES)
    assert any("regrediu" in m for m in motivos)
    assert any("abaixo do piso" in m for m in motivos)


def test_categoria_de_risco_tem_piso_proprio():
    """fraude_vendedor com roteamento 4/6 está acima do piso geral (50%), mas abaixo do dela (83%)."""
    taxa = categoria(0.667, 0.667, 0.667)
    assert agent_gate.avaliar({"entrega": taxa}, {}, LIMITES) == []
    motivos = agent_gate.avaliar({"fraude_vendedor": taxa}, {}, LIMITES)
    assert "fraude_vendedor/roteamento: 67% abaixo do piso de 83%" in motivos
    assert not any("resposta" in m for m in motivos)  # resposta segue o piso geral


def test_piso_sem_especifico_usa_o_geral():
    assert agent_gate.piso(LIMITES, "entrega", "roteamento") == LIMITES["piso"]["roteamento"]
    assert agent_gate.piso({"piso": {"resposta": 0.5}}, "fraude_vendedor", "resposta") == 0.5


def test_agente_atual_passa_na_propria_regua():
    """A baseline calibrada não pode ser reprovada pelos próprios limites (senão o gate trava tudo)."""
    baseline = json.loads((agent_gate.PASTA / "baseline.json").read_text(encoding="utf-8"))
    assert agent_gate.avaliar(baseline, baseline, LIMITES) == []


def test_calibrar_usa_a_mediana_inferior():
    execucoes = [{"a": categoria(v, 1.0, 1.0)} for v in (0.667, 0.5, 0.667, 0.833)]
    assert agent_gate.baseline_de(execucoes)["a"]["roteamento"] == 0.667


def test_sem_baseline_so_vale_o_piso():
    assert agent_gate.avaliar({"entrega": categoria(0.5, 0.5, 0.5)}, {}, LIMITES) == []
    assert agent_gate.avaliar({"entrega": categoria(0.17, 1.0, 1.0)}, {}, LIMITES)


def test_taxas_por_categoria_agrega_os_casos():
    def caso(cat, rot):
        return {
            "vars": {"categoria": cat},
            "namedScores": {"roteamento": rot, "recuperacao": 1, "resposta": 1},
        }

    resultado = {"results": {"results": [caso("a", 1), caso("a", 0), caso("b", 1)]}}
    taxas = agent_gate.taxas_por_categoria(resultado)
    assert taxas["a"]["roteamento"] == 0.5
    assert taxas["b"]["roteamento"] == 1.0


def test_erro_de_execucao_conta_como_reprovado():
    """Timeout ou limite do provedor não pode virar aprovação silenciosa."""
    resultado = {"results": {"results": [{"vars": {"categoria": "a"}, "namedScores": None}]}}
    assert agent_gate.taxas_por_categoria(resultado)["a"] == categoria(0, 0, 0)
