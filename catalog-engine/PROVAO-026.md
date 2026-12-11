# PROVÃO 026 — Inteligência adaptativa e descoberta

CIVE-PROVAO-026: NEXUS aplica código determinístico primeiro, modelo econômico por padrão e no máximo uma escalada por tarefa quando fontes recuperadas e independentes sustentam análise adicional. Não escalar ausência de evidência, incompatibilidade inequívoca, erro HTTP, indisponibilidade ou cota. Limites por execução e tarefa; 429/403 interrompem geração, sem fallback para serviços pagos. Pesquisa externa autenticada e opcional, com descoberta textual e visual, consultas variadas, cache temporário e histórico de relatórios. Resultados de busca são pistas, nunca prova; recuperar páginas e imagens com regras de acesso, grupos independentes e verificação real. Nenhum gate 023/024/025 é relaxado. Não reabrir produtos aprovados sem foto. Ativação somente com verificação do operador das cotas e custos; não presumir gratuidade.

## Deployment status

Implementation isolated in catalogo-cerebro-v5. Existing cive-catalog-v5 job must be rebuilt and updated after CI. Search service not yet deployed. No new paid subscriptions; cloud operations may consume existing quota or incur charges beyond it. Check billing/AI Studio before invoking. The smoke test performs no model calls and no GitHub writes. Keep PROVAO-025's private client submissions outside this public repository.

## Scope

- Base Flash-Lite (existing model); opt-in Flash 3.8, no Pro. Exact model access and free tier must be verified in the actual API account. No paid grounding. 12 HTTP generation attempts per run, 4 per role attempt, one escalation per role attempt. No guarantee of global daily or per-minute quota; 401/403/429 stop generation in that run.
- Search: optional IAM-authenticated run.app endpoint, no token leakage to result URLs, 12 network searches per execution, in-memory query cache, query variants and earlier photo reports. Only known approved domains fetched; add trusted domains explicitly after review. Search engine blocks and incomplete search results remain possible.
- Evaluation: compare same 30 GTINs in a separate experiment, only count actual reducer receipts, measure false approval via manual sample, elapsed time and model usage. Not executed by CI. Full persistent cross-agent search cache and collaborative provider bridge remain future integration.
