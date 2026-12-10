# CIVE-PROVÃO-025 — Catálogo colaborativo

Status: decisão aprovada, núcleo isolado em V5. A ponte com aplicativo 4.5.28 e a implantação Cloud Run são etapas posteriores. Nenhuma modificação no banco de produção.

CIVE-PROVAO-025: aceitar contribuições de qualquer GTIN válido, inclusive fora da CMED. Título comercial validado e padronizado pelo NOMEN e confirmado pelo VERITAS é obrigatório em todo produto aprovado. Fotografia opcional somente pela exceção 024. Cliente contribui apenas com campos globais ausentes, nunca substitui título ou foto aprovados; bloquear também no servidor, inclusive concorrência. NOMEN pesquisa e normaliza título, VISUS inspeciona a foto enviada (mãos, fundo, ângulo e estética permitidos; produto e apresentação reconhecíveis e embalagem em boas condições), VERITAS confirma identidade e correspondência, NEXUS coordena. Cadastro privado provisório não depende da aprovação global. Sem nova pesquisa automática de foto de produto já aprovado sem foto; apenas contribuição manual. Não publicar dados privados, foto pessoal ou contribuição não validada; não exigir dados de estoque, lote ou validade. Manter segregação de clientes e não alterar produção.

## Contrato de integração

| Estado global | Cliente pode enviar título? | Cliente pode enviar foto? |
|---|---|---|
| Inexistente | Sim, obrigatório para contribuição nova | Sim, opcional no cadastro privado |
| Aprovado sem foto (024) | Não | Sim |
| Aprovado com foto | Não | Não |

Um título não confirmado jamais aparece como produto aprovado, mesmo se VISUS já validou uma foto. O cadastro local e dados de lote/validade/quantidade não esperam a V5. Envio de título/foto não é aprovação. Quando faltam fotos para GTIN novo, 024 exige histórico real; a ponte deverá entregar um histórico validado pelo redutor, não um booleano vindo do navegador. Depois de aprovado sem foto não pesquisar novamente; cliente pode enviar uma foto voluntariamente. As fotos passam por avaliação da identidade, condição e privacidade, não estética. A autorização de compartilhamento da contribuição deve ser apresentada no aplicativo; não transmitir imagens privadas a clientes de outras lojas antes de validação e autorização. O armazenamento e a fila de contribuições devem ficar privados, fora deste repositório público.

A ponte futura deve implementar: leitura autenticada de catálogo publicado; submissão autenticada e idempotente de campos faltantes; upload privado limitado a imagem; lease e deduplicação de tarefas por GTIN; execução dos avaliadores; persistência da evidência privada; compare-and-set transacional com bloqueio da linha; impedir alteração de campos aprovados inclusive por RPC e concorrência; leitura da versão nova pelo aplicativo. Nenhum service key no navegador. GTIN canônico de 14 dígitos para comparação, preservando zeros e código exibido. O módulo Python não cria nem escreve tabelas, e não é um serviço de fila implantado. Não misturar campanha CMED fixa e contribuições externas.

O resultado `ready_for_atomic_publish` é uma proposta interna, não aprovação registrada. O cliente nunca envia resultados NOMEN/VISUS/VERITAS nem prova 024. O redutor revalida as referências e a identidade; publicação final depende de transação segura na ponte. Validar end-to-end e RLS antes de produção.
