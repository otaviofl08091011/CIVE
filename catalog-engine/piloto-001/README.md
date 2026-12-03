# Piloto 001 — CMED/Anvisa

1000 candidatos, não aprovados. Fonte pública: https://dados.anvisa.gov.br/dados/TA_PRECO_MEDICAMENTO.csv ; cópia em https://github.com/Diorgerb/medicamento-aberto/blob/main/public/fontes/TA_PRECO_MEDICAMENTO.csv ; blob 90e39f132f3414fc19f6dc024080d05c60e797b2. Metadados da cópia declaram 26635 registros e SHA-256 e843e1ba8cbe781692101282ac4e7dee10ae66ad262a620aa03abc781918c7cf; o SHA-256 integral não foi recalculado. A data exata da publicação não consta no manifesto do espelho. Amostra inicial de linhas 1–5000, não representa a base inteira. Seleção: comercialização 2025 = Sim, restrição hospitalar = Não, registro válido em formato de 13 dígitos, nome comercial distinto do princípio ativo, EAN-13 com checksum válido, exclusão de genéricos nesta etapa e deduplicação por registro, GTIN e título. Conflitos de EAN detectados no conjunto elegível foram excluídos. A presença na lista CMED não prova estoque atual, registro sanitário vigente ou identidade visual. Nome comercial preservado; laboratório em campo separado. Apresentação original preservada, unidades normalizadas conservadoramente, abreviaturas oficiais ainda exigem revisão. Perecibilidade desconhecida, validade obrigatória. Sem fotos ou direitos de imagem confirmados. Nenhum uso de produção.

## Importar no motor local

Com os dois arquivos baixados na mesma pasta do catalog.py:

```sh
python catalog.py --db piloto-cmed.sqlite import cmed-source.json cmed-candidatos.csv
python catalog.py --db piloto-cmed.sqlite stats
```

O motor deve manter pendências e não exportar produtos aprovados até revisão. Esta branch contém somente dados públicos de staging e não foi mesclada.

## Resultado da seleção

```json
{
  "source_blob": "90e39f132f3414fc19f6dc024080d05c60e797b2",
  "source_rows_read": 4997,
  "eligible_before_dedup": 1289,
  "records": 1000,
  "distinct_gtin": 1000,
  "distinct_registration": 1000,
  "distinct_titles": 1000,
  "approved": 0,
  "pending": 1000,
  "images_reviewed": 0,
  "perishable_verified": 0,
  "types": {
    "Novo": 373,
    "Biológico": 59,
    "Similar": 479,
    "Específico": 64,
    "Fitoterápico": 25
  },
  "sample": [
    {
      "title": "Medicamento BAYCUTEN N 10 mg/g + 0,443 mg/g CREM DERM CT BG AL × 40 g",
      "ean": "7891106000956"
    },
    {
      "title": "Medicamento ORENCIA 125 mg/mL SOL INJ SC CT 4 SER PREENC VD TRANS + DISPOSITIVO ULTRASAFE PASSIVE + EXTENSORES DE APOIO",
      "ean": "7896016808197"
    },
    {
      "title": "Medicamento VERZENIOS 50 mg COM REV CT BL AL AL × 30",
      "ean": "7896382708442"
    },
    {
      "title": "Medicamento VERZENIOS 100 mg COM REV CT BL AL AL × 30",
      "ean": "7896382708466"
    },
    {
      "title": "Medicamento VERZENIOS 150 mg COM REV CT BL AL AL × 30",
      "ean": "7896382708480"
    },
    {
      "title": "Medicamento VERZENIOS 150 mg COM REV CT BL AL AL × 60",
      "ean": "7896382708497"
    }
  ],
  "csv_chars": 732006
}
```
