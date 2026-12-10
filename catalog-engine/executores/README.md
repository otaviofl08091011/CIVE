# CIVE Catalog Engine — executores independentes 0.5.0 (staging)

Três processos Docker, cada um com seu próprio ciclo de 60 segundos entre rodadas. O GitHub continua a ser a memória compartilhada e o GitHub Actions o único executor autorizado da fila/auditoria final. O modelo é local, Qwen3-VL via Ollama; o buscador é SearXNG local. Nenhum serviço de IA pago é requerido. O host precisa ficar ligado, com internet, disco, RAM e capacidade de inferência adequados. O modelo de 8B tem arquivo de aproximadamente 6 GB; RAM necessária varia com contexto e concorrência. Não há garantia de latência de 60 segundos por produto: 60 segundos é a pausa após cada rodada. Os modelos e imagens Docker precisam ser baixados. O software não é um serviço cloud já implantado.

## Instalação e ativação segura (Windows ou Linux com Docker Compose)
1. Clone a branch exclusiva: git clone --branch catalogo-piloto-001 --single-branch https://github.com/otaviofl08091011/CIVE.git
2. Entre em CIVE/catalog-engine/executores.
3. Copie .env.example para .env. Defina SEARXNG_SECRET como valor aleatório longo, gerado localmente. CIVE_WRITE=0 por padrão.
4. Crie um token GitHub fine-grained, restrito exclusivamente ao repositório CIVE, com Contents: Read and write; configure validade, sem permissões adicionais. Salve apenas em secrets/github_token (texto puro local, sem newline obrigatório). NÃO envie token ao chat, commit ou issue. O arquivo precisa ser legível pelo UID 65534 dentro do contêiner; proteja a pasta secrets com permissões de acesso do seu usuário (Linux chmod 700 secrets; arquivo 0444 dentro da pasta protegida). Em Windows use as permissões locais da pasta. O .gitignore exclui .env e secrets.
5. Execute docker compose up -d search ollama
6. Execute docker compose exec ollama ollama pull qwen3-vl:8b (ou o modelo de visão escolhido em .env).
7. Execute docker compose build
8. Execute docker compose run --rm nomen NOMEN --check. Confira preflight_pass: acesso GitHub ao snapshot, pesquisa e JSON do modelo. Execute também docker compose run --rm visus VISUS --once e docker compose run --rm veritas VERITAS --once em modo sem escrita; confira logs e qualidade. Não desligue os agendamentos antigos até validar esses testes no host.
9. Para o corte operacional: pause as três automações ChatGPT, altere CIVE_WRITE=1 no .env, execute docker compose up -d nomen visus veritas. Confirme primeiro relatório e recibo real no GitHub antes de considerar migração concluída. Não rode dois executores do mesmo papel intencionalmente; arquivos imutáveis impedem sobrescrita, mas podem ocorrer buscas duplicadas.
10. docker compose logs -f nomen visus veritas; docker compose ps. Para parar, docker compose stop nomen visus veritas. Para voltar ao modo anterior, pare os workers e reative as automações.

## Direitos e fontes
A pesquisa usa resultados do buscador, abre somente páginas públicas que não bloqueiem o robô em robots.txt; respeite também termos de uso e autorizações de cada fonte. Configure CIVE_ALLOWED_DOMAINS para restringir aos domínios autorizados após revisão. Nunca burle bloqueios, CAPTCHA ou login. As fotos são inspecionadas temporariamente em memória, não re-hospedadas. Não há autorização de reutilização presumida. rights.json é um registro local de autorizações específicas e verificadas: images[URL exata] = {image_sha256, reviewed:true, permission, source_url, proof}. A prova literal precisa constar na página acessível e o hash deve corresponder à imagem; aprovação depende ainda de auditoria humana de licença/escopo. Sem fonte autorizada, VISUS continua pendente. A licença e os termos do modelo e dos provedores de busca também precisam ser observados. Domínios diferentes não garantem independência editorial; o auditor deve verificar. A visão local não garante leitura perfeita de embalagem; aprovação só com evidência.

## Escopo e limitações
- O GitHub protege os tickets imutáveis e os hashes; somente o reducer muda o estado do produto.
- A tarefa permanece aberta até título, foto, direitos e auditoria aprovados. O prazo de disponibilidade depende das evidências. Nenhum título ou imagem é declarado verificado com fontes fictícias.
- O ciclo de polling é de 60 s; cotas de GitHub, busca, desempenho do host e cooldowns do reducer continuam aplicáveis.
- A execução por 24h exige computador/servidor do proprietário; o presente ambiente de chat não é servidor persistente.
- O teste CI usa dados sintéticos e o snapshot real para integridade, não confirma a qualidade do modelo nem pesquisa/visão reais.
- A chave GitHub é restrita ao repositório, mas não ao branch no escopo do token; os executores restringem paths e branch em código. Não use token com outras permissões.


## Cloud Worker v4 — experimental read-only runtime

The Google Cloud pilot runs `python cloud_worker.py AUTO` (or one explicit role). It is separate from the older local Compose worker above. Do not switch local workers to write mode based on cloud CI alone.

- Explicit `CIVE_ALLOW_API=1` is required; `CIVE_WRITE=0` and `CIVE_ALLOW_GROUNDING=0` are mandatory. Default is one ticket per role execution. Optional `CIVE_DRY_RUN_TICKETS=2` or `3` respects dispatched order and current ticket/round validation. No deployment or environment change is performed by CI.
- Per role invocation, at most four Gemini HTTP attempts (including retry), max 2,048 generated tokens per request, 90,000 UTF-8 text bytes per request excluding image payload, and a cooperative 240-second research/inference deadline. These are not global quota/spending guarantees; DNS, network and GitHub calls may overrun the cooperative deadline. Configure external task timeout separately. With 3 roles, the aggregate upper bound is 12 attempted model calls per single job execution, not per day.
- The optional `CIVE_ALLOW_SEARCH=1` requires an operator-configured HTTPS `CIVE_SEARCH_URL`; cloud search refuses private DNS results and redirects. No search endpoint is provisioned by this change. Source pages still require approved domains and robots permission. Domain diversity and literal excerpts do not prove editorial independence by themselves.
- The image gate remains conservative: `CIVE_ALLOW_IMAGE_PROCESSING=1` plus actual GTIN membership in the pinned owner declaration and cohort manifest are needed for image bytes. Peer image-origin pages are fetched separately from independent VERITAS evidence. No image is persisted. Exact asset/rights validation remains pending; no claim of independent license.
- `cloud_dry_run` logs results and token usage. `cloud_batch_summary` distinguishes selected, completed and unprocessed tickets. `checkpoint_candidate` emits a handoff compatible with the current compiler only when no checkpoint exists for that context, containing literal research observations (not approvals). This is not a GitHub write or automatically resumed persistent state. Import requires separate current-context validation and authorization.
- Tests use synthetic observations and pinned real compiler/context fixtures; they do not call Gemini or validate real-world product identity. Numerical checks are conservative and limited to recognized explicit formats; complex presentations remain subject to independent evidence and review. No final catalog approval is granted by cloud dry run.


## V5 isolated staging

Branch: `catalogo-cerebro-v5`. The V4 executor and existing pilot are not switched automatically. The V5 executor is `python cloud_v5.py --gtin <GTIN> --max-seconds 900`. Its write adapter is hardcoded to this branch and permits immutable NOMEN/VISUS reports and one-item VERITAS batches only. The reducer owns queue, receipts and audit history. NEXUS counts only a matching applied receipt and a new final queue state. Explicit owner attestation replaces per-image licensing searches; no assertion of independently verified copyright license, no known explicit restrictions bypass, no production writes. The source page must link the inspected asset, which is re-fetched and hash-checked by VERITAS. Pixel minimum, aesthetic requirements, expiry and market status are not identity gates.

Required operator-supplied settings: existing `GITHUB_TOKEN` with contents write on the isolated branch, existing `GEMINI_API_KEY`, `CIVE_V5_STAGING=1`, `CIVE_WRITE=1`, `CIVE_ALLOW_API=1`, `CIVE_ALLOW_IMAGE_PROCESSING=1`, `CIVE_ALLOW_SEARCH=1`, `CIVE_SEARCH_URL` (public HTTPS configured SearXNG), `CIVE_ALLOW_GROUNDING=0`. Do not print credentials or add paid services. Four model HTTP attempts per role, 240 s cooperative deadline per role, one selected GTIN per run. Existing hard limits, robots checks, domain allowlist, provenance, and current-ticket validation retained. Run only after isolated CI and reducer refresh. Start with a single real product and verify receipt; synthetic tests do not prove catalog accuracy or runtime throughput. No cloud deployment is performed by this commit.
