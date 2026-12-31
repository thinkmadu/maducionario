.PHONY: tudo fontes dicionario validar pacote pendentes teste lint

tudo: fontes dicionario validar pacote

fontes:       ## baixa as fontes (cerca de 104 MB)
	uv run python src/baixar_fontes.py

dicionario:   ## gera dist/maducionario/ (cerca de 2 GB de memória)
	uv run python src/02_ingest_and_merge.py
	uv run python src/glossario.py --ingerir
	uv run python src/03_resolve_remissoes.py
	uv run python src/04_build_inflections.py
	uv run python src/05_export_stardict.py --cliticas

validar:      ## confere as 201 palavras do corpus
	uv run python src/06_validate_sdcv.py

pacote:       ## monta os zips da versão
	uv run python src/07_empacotar.py

pendentes:    ## importa as palavras salvas no Kindle
	uv run python src/00_import_pendentes.py

teste:
	uv run pytest -q

lint:
	uv run ruff check .
	uv run ruff format --check .
