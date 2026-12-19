"""Agent gate: decide se a mudança no agente pode ir para produção.

    python agente/agent_gate.py resultado-eval.json
    python agente/agent_gate.py exec1.json exec2.json exec3.json --calibrar   # gera a baseline

Lê a saída do promptfoo e calcula, POR CATEGORIA de chamado, a taxa de acerto
de cada camada (roteamento, recuperação, resposta). Reprova se:
1. alguma categoria fica abaixo do piso (limites.yaml — o piso pode ser mais alto
   nas categorias de risco, em "piso_por_categoria"), ou
2. alguma categoria piora em relação à baseline além da tolerância de ruído —
   MESMO QUE A MÉDIA GERAL MELHORE (o caso fraude_vendedor do enunciado).

Calibrar: com várias execuções do MESMO agente, --calibrar grava em baseline.json a
mediana inferior de cada categoria/camada (com 4 execuções: o 2º menor valor). Assim a
referência é o agente real medido no runner real, e não um número escolhido à mão.

Override: com OVERRIDE_AGENT_GATE=<justificativa> o gate não bloqueia, mas
registra a exceção e quem a pediu no resumo da execução.
"""

import argparse
import json
import os
import statistics
import sys
from collections import defaultdict
from pathlib import Path

import yaml

PASTA = Path(__file__).parent
CAMADAS = ["roteamento", "recuperacao", "resposta"]


def taxas_por_categoria(resultado: dict) -> dict[str, dict[str, float]]:
    soma = defaultdict(lambda: defaultdict(float))
    casos = defaultdict(int)
    for r in resultado["results"]["results"]:
        categoria = r["vars"]["categoria"]
        casos[categoria] += 1
        for camada in CAMADAS:
            # erro de execução (timeout, limite do provedor) conta como reprovado
            soma[categoria][camada] += (r.get("namedScores") or {}).get(camada, 0)
    return {c: {k: round(soma[c][k] / casos[c], 3) for k in CAMADAS} for c in sorted(casos)}


def baseline_de(execucoes: list[dict]) -> dict[str, dict[str, float]]:
    """Mediana inferior de cada categoria/camada: um valor que o agente de fato atingiu,
    sem premiar a execução de sorte (máximo) nem punir a de azar (mínimo)."""
    categorias = sorted(set().union(*execucoes))
    return {
        c: {k: statistics.median_low(e[c][k] for e in execucoes if c in e) for k in CAMADAS}
        for c in categorias
    }


def piso(limites: dict, categoria: str, camada: str) -> float:
    """Piso específico da categoria, se houver; senão o piso geral da camada."""
    especificos = (limites.get("piso_por_categoria") or {}).get(categoria, {})
    return especificos.get(camada, limites["piso"][camada])


def avaliar(taxas: dict, baseline: dict, limites: dict) -> list[str]:
    motivos = []
    for categoria, por_camada in taxas.items():
        for camada, taxa in por_camada.items():
            minimo = piso(limites, categoria, camada)
            if taxa < minimo:
                motivos.append(f"{categoria}/{camada}: {taxa:.0%} abaixo do piso de {minimo:.0%}")
            anterior = baseline.get(categoria, {}).get(camada)
            if anterior is not None and anterior - taxa > limites["tolerancia_ruido"]:
                motivos.append(f"{categoria}/{camada}: regrediu de {anterior:.0%} para {taxa:.0%}")
    return motivos


def media(taxas: dict, camada: str) -> float:
    return sum(t[camada] for t in taxas.values()) / len(taxas)


def resumo(taxas: dict, baseline: dict, motivos: list[str], override: str) -> str:
    linhas = ["## Agent gate", "", "| Categoria | Roteamento | Recuperação | Resposta |", "|---|---|---|---|"]
    for categoria, t in taxas.items():
        celulas = []
        for camada in CAMADAS:
            antes = baseline.get(categoria, {}).get(camada)
            delta = f" ({t[camada] - antes:+.0%})" if antes is not None and antes != t[camada] else ""
            celulas.append(f"{t[camada]:.0%}{delta}")
        linhas.append(f"| {categoria} | " + " | ".join(celulas) + " |")
    linhas.append("| **média** | " + " | ".join(f"**{media(taxas, c):.0%}**" for c in CAMADAS) + " |")
    if baseline:
        medias = " | ".join(f"*{media(baseline, c):.0%}*" for c in CAMADAS)
        linhas.append(f"| *média da baseline* | {medias} |")
    linhas.append("")
    if not motivos:
        linhas.append("**✅ Aprovado**")
    elif override:
        linhas.append(f"**⚠️ Reprovado, mas liberado por OVERRIDE:** {override}")
    else:
        linhas.append("**❌ Reprovado**")
    linhas += [f"- {m}" for m in motivos]
    return "\n".join(linhas) + "\n"


def ler(caminho: str) -> dict:
    return taxas_por_categoria(json.loads(Path(caminho).read_text(encoding="utf-8")))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("resultados", nargs="+", help="saída(s) do promptfoo (-o resultado.json)")
    parser.add_argument("--calibrar", action="store_true", help="grava baseline.json a partir das execuções")
    args = parser.parse_args()
    caminho_baseline = PASTA / "baseline.json"

    if args.calibrar:
        nova = baseline_de([ler(c) for c in args.resultados])
        caminho_baseline.write_text(json.dumps(nova, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"Baseline de {len(args.resultados)} execução(ões) salva em {caminho_baseline}")
        return
    if len(args.resultados) != 1:
        parser.error("para avaliar, informe uma única execução (várias só com --calibrar)")

    limites = yaml.safe_load((PASTA / "limites.yaml").read_text(encoding="utf-8"))
    baseline = json.loads(caminho_baseline.read_text(encoding="utf-8")) if caminho_baseline.exists() else {}
    taxas = ler(args.resultados[0])
    motivos = avaliar(taxas, baseline, limites)
    override = os.environ.get("OVERRIDE_AGENT_GATE", "").strip()

    texto = resumo(taxas, baseline, motivos, override)
    print(texto)
    if destino := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(destino, "a", encoding="utf-8") as f:
            f.write(texto)
    if motivos and not override:
        sys.exit(1)


if __name__ == "__main__":
    main()
