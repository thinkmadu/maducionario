# Como funciona

O Maducionário é gerado por scripts em Python, sempre na mesma ordem e sem IA. As mesmas fontes produzem o mesmo conteúdo.

## Critérios

1. **Nenhum beco sem saída.** Verbete que só remete ("Que tem X", "O mesmo que X") traz a definição de X.
2. **Vocabulário dos clássicos.** Termos do Brasil do século XIX e das traduções russas.
3. **Flexões resolvidas.** Conjugação, plural, superlativo, grafia antiga e pronome (*fitava-me*, *fê-lo*, *dir-se-ia*).
4. **Leitura fácil em tinta eletrônica.** HTML curto e simples.
5. **Ciclo fechado.** Palavra salva no aparelho entra na próxima versão ou vira pendência visível.

## Etapas

| Script em `src/` | O que faz |
|---|---|
| `baixar_fontes.py` | Baixa as fontes e confere a soma SHA-256 |
| `02_ingest_and_merge.py` | Une as fontes em `build/lexicon.db` |
| `glossario.py --ingerir` | Acrescenta os verbetes prontos de `data/custom_glossary.yaml` |
| `03_resolve_remissoes.py` | Encontra os verbetes que só remetem e busca a definição, em até 2 saltos |
| `04_build_inflections.py` | Liga cada forma flexionada ao verbete |
| `05_export_stardict.py --cliticas` | Gera o dicionário no formato StarDict |
| `06_validate_sdcv.py` | Confere as palavras de `data/corpus_literario.tsv`; falha abaixo de 95% |
| `07_empacotar.py` | Monta os `.zip` com créditos e licenças |

Dois scripts ficam fora do `make tudo`: `01_audit_sources.py`, que mede as fontes, e `00_import_pendentes.py`, que importa as palavras salvas no aparelho.

## Fontes

Números da auditoria de 29/11/2026, refeita por `uv run python src/01_audit_sources.py`:

| Fonte | Conteúdo | Uso |
|---|---|---|
| Wikcionário | 85.707 palavras com definição | Base |
| Dicionário Aberto | 125.277 palavras | Termos raros e antigos |
| MorphoBr | 8.188.858 formas | Flexões |
| OpenWordnet-PT | 52.670 grupos de sinônimos | Sinônimos |

Nenhuma das duas primeiras basta sozinha: só 35.210 palavras estão em ambas. A leitura completa está em [`data/auditoria_leitura.md`](../data/auditoria_leitura.md).

## Decisões

**Por que incluir as formas com pronome?** O KOReader procura exatamente o que foi selecionado, sem tentar de novo sem o pronome. Sem essas formas, o acerto cai de 201 para 179 das 201 palavras. O custo é tamanho: de 32,7 MB para 120,9 MB.

**Por que não completar as definições com IA?** Definição inventada é difícil de perceber no meio da leitura. O caminho escolhido foi embutir a definição que já existe na fonte: as que só remetem caíram de 10,6% para 1,3%. A exceção são os 50 verbetes do glossário, escritos com ajuda de IA.

**Por que um glossário próprio?** *Versta* e *mujique* não têm definição em nenhuma das fontes.

## Da leitura para o dicionário

1. No aparelho, o botão grava a palavra em `koreader/maducionario/pendentes.tsv`. O arquivo só cresce, então desligar no meio não apaga o que já estava salvo.
2. No computador, com o KOReader fechado e o cabo ligado, `make pendentes` lê o arquivo. No Linux, ele procura em `/media/`.
3. Cada palavra recebe um destino:

| Caso | Destino |
|---|---|
| O verbete existe, mas a forma não foi achada | `data/casos_flexao.tsv` |
| O verbete é fraco | `data/fila_enriquecimento.tsv` |
| Nenhuma fonte tem a palavra | Rascunho em `data/custom_glossary.yaml` |
| Já está resolvida | Só entra na lista de testes |

4. Complete os rascunhos, troque `status: rascunho` por `status: pronto` e rode `make dicionario validar pacote`. Rascunho nunca entra no dicionário.

Os arquivos criados pela importação ficam fora do git, porque trazem livros e trechos do que você lê. O rascunho no glossário também traz: apague o trecho antes do commit.
