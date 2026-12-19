# Referência do template (não usado no deploy)

`gitops-kubernetes/` é o GitOps da **Aula 3** do template `aie-devops-labs`: Kustomize (base + overlays),
Argo CD e um workflow de checks (`gitops-pr.yml`, aqui fora de `.github/workflows/`, então não roda).
Os roteiros em `roteiros/aula-03.md` ainda citam os caminhos antigos (`gitops/overlays/...`).

Ficou guardado como referência porque é o caminho **pull-based** de GitOps: um agente no cluster
(Argo CD) observa o Git e aplica sozinho. Este projeto publica no **Azure Web Apps**, sem cluster,
e usa o caminho **push-based**: a esteira aplica a configuração de `gitops/<ambiente>/agents.yaml` a
cada merge. A comparação entre os dois está no documento final.
