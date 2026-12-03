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
