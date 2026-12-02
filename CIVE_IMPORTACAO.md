# CIVE — inventário de importação (24/11/2026)

Este lote preserva as versões existentes no GitHub. Não remove nem substitui o README original.

- `index.html` e os sete HTML informativos sem prefixo: versão publicada 4.5.28, recuperada do manifesto de produção.
- `tutorial-images/`: 33 imagens originais; mantenha o caminho exato.
- `CIVE_...html`: versões históricas recuperadas, não destinadas ao uso atual. As páginas antigas podem depender de rotas absolutas e de serviços da época; não são homologadas para operação.
- `CIVE_4_5_17_online_manifest.json` e `CIVE_4_5_18_assets_manifest.json`: manifestos originais; as 33 imagens compartilhadas conferem com seus SHA-1.

Versões representadas: 4.5.1, 4.5.17, 4.5.18, 4.5.25, 4.5.26, 4.5.27 e 4.5.28. Há variantes da 4.5.17 e 4.5.18. Outros arquivos citados no histórico, inclusive 4.3, 4.4, 4.4.1, 4.5 a 4.5.15 (exceto 4.5.1), e 4.5.19 a 4.5.24, não puderam ser recuperados integralmente nesta sessão; não foram simulados. A existência de cada número intermediário não está confirmada.

O código de engenharia candidato, scripts de banco e relatório detalhado são separados no pacote local. Não devem ser publicados automaticamente neste repositório público. A importação é somente versionamento; não implica migração do banco nem publicação automática intencional. Revise os arquivos e o comportamento da integração de deploy antes de realizar merge. Nunca use versões históricas contra dados reais sem validação.
