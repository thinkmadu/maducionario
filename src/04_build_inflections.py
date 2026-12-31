"""Fase 4: formas flexionadas e grafias alternativas que levam a um lema do banco.

Grava a tabela `forma(forma, lema, lema_id, tipo)` em build/lexicon.db:

| tipo | Origem |
|---|---|
| morphobr | forma do MorphoBr sem clítico cujo lema existe no banco (fitava → fitar) |
| pre_acordo | grafia anterior ao Acordo de 1990 do lema ou da forma (idéia, cinqüenta) |
| pt_eu | grafia de Portugal (económico, género, bebé) |
| pos_1971 | grafia atual de lema com acento diferencial antigo (enlêvo → enlevo) |
| plural_glossario | plural regular de substantivo do glossário (isbás, copeques) |

As formas com clítico (fitava-me, fê-lo, dir-se-ia) não vão para o banco: são
4,5 milhões e saem direto do MorphoBr na exportação (`formas_cliticas`).
A tabela é recriada a cada execução (idempotente).

    uv run python src/04_build_inflections.py [--db build/lexicon.db] [--morphobr CAMINHO]
"""

from __future__ import annotations

import argparse
import sqlite3
from collections import Counter
from collections.abc import Iterator
from datetime import date
from pathlib import Path

from fontes import MORPHOBR, chave, ler_morphobr
from grafia import formas_pos_1971, formas_pre_acordo, formas_pt_eu, plural_regular

RAIZ = Path(__file__).resolve().parents[1]
DB = RAIZ / "build" / "lexicon.db"
RELATORIO_NOME = "relatorio_flexoes.md"

ESQUEMA = """
DROP TABLE IF EXISTS forma;
CREATE TABLE forma (
    forma    TEXT NOT NULL,
    lema     TEXT NOT NULL,      -- chave do lema
    lema_id  INTEGER NOT NULL REFERENCES lema(id),
    tipo     TEXT NOT NULL,      -- morphobr, pre_acordo, pt_eu
    PRIMARY KEY (forma, lema_id)
) WITHOUT ROWID;
"""


def eh_clitica(forma: str, tags: str) -> bool:
    """Forma verbal com pronome ligado por hífen: a análise traz V.<pessoa>."""
    return "-" in forma and tags.startswith("V.")


def formas_cliticas(
    lemas: dict[str, int], caminho: Path = MORPHOBR
) -> Iterator[tuple[str, int]]:
    """(forma com clítico, lema_id) do MorphoBr, só para lemas do banco."""
    for f, l, t in ler_morphobr(caminho):
        if eh_clitica(f, t) and (lid := lemas.get(chave(l))) is not None:
            yield chave(f), lid


def construir(
    db: Path, morphobr: Path = MORPHOBR, relatorio: Path | None = None
) -> dict:
    con = sqlite3.connect(db)
    lemas = dict(con.execute("SELECT chave, id FROM lema"))
    linhas: dict[tuple[str, int], str] = {}
    cont = Counter()
    for f, l, t in ler_morphobr(morphobr):
        lid = lemas.get(chave(l))
        if lid is None:
            cont["sem_lema"] += 1
            continue
        if eh_clitica(f, t):
            cont["cliticas"] += 1
            continue
        k = chave(f)
        if k != chave(l):
            linhas.setdefault((k, lid), "morphobr")

    # Grafias antigas e de Portugal do lema e de cada forma, sem cobrir lema real.
    base = [(k, lid) for k, lid in lemas.items()] + list(linhas)
    for k, lid in base:
        for tipo, gerar in (("pre_acordo", formas_pre_acordo), ("pt_eu", formas_pt_eu)):
            for v in gerar(k):
                if v not in lemas:
                    linhas.setdefault((v, lid), tipo)

    # Lema do Dicionário Aberto com acento diferencial anterior a 1971.
    for k, lid in lemas.items():
        for v in formas_pos_1971(k):
            if v not in lemas:
                linhas.setdefault((v, lid), "pos_1971")

    # Plural de substantivo do glossário que o MorphoBr não conhece.
    for k, lid in con.execute(
        "SELECT l.chave, l.id FROM lema l JOIN acepcao a ON a.lema_id = l.id"
        " WHERE a.origem = 'glossario' AND a.classe LIKE 'substantivo%'"
    ):
        for v in plural_regular(k):
            if v not in lemas:
                linhas.setdefault((v, lid), "plural_glossario")

    id_chave = {lid: k for k, lid in lemas.items()}
    with con:
        con.executescript(ESQUEMA)
        con.executemany(
            "INSERT INTO forma VALUES (?,?,?,?)",
            ((f, id_chave[lid], lid, tipo) for (f, lid), tipo in linhas.items()),
        )
        con.execute("CREATE INDEX forma_lema ON forma(lema_id)")
    por_tipo = Counter(linhas.values())
    res = {
        "formas": len(linhas),
        "por_tipo": dict(por_tipo),
        "formas_distintas": len({f for f, _ in linhas}),
        "lemas_com_forma": len({lid for _, lid in linhas}),
        "cliticas_morphobr": cont["cliticas"],
        "linhas_sem_lema": cont["sem_lema"],
    }
    con.close()
    texto = montar_relatorio(res)
    print(texto)
    if relatorio:
        relatorio.write_text(texto, encoding="utf-8")
    return res


def n(x: int) -> str:
    return f"{x:,}".replace(",", ".")


def montar_relatorio(r: dict) -> str:
    t = r["por_tipo"]
    return "\n".join(
        [
            "# Relatório de flexões e variantes (Fase 4)",
            "",
            f"Gerado em {date.today():%d/%m/%Y} por `src/04_build_inflections.py`.",
            "",
            "| Tipo | Ligações forma → lema |",
            "|---|---|",
            f"| Flexão do MorphoBr (sem clítico) | {n(t.get('morphobr', 0))} |",
            f"| Grafia anterior ao Acordo de 1990 | {n(t.get('pre_acordo', 0))} |",
            f"| Grafia de Portugal | {n(t.get('pt_eu', 0))} |",
            f"| Grafia atual de lema com acento diferencial (até 1971) | {n(t.get('pos_1971', 0))} |",
            f"| Plural de substantivo do glossário | {n(t.get('plural_glossario', 0))} |",
            f"| Total | {n(r['formas'])} |",
            "",
            (
                f"{n(r['formas_distintas'])} formas distintas levam a {n(r['lemas_com_forma'])} lemas."
                f" Ficaram fora do banco {n(r['cliticas_morphobr'])} formas com clítico (entram na"
                f" exportação) e {n(r['linhas_sem_lema'])} linhas do MorphoBr cujo lema não está no banco."
            ),
            "",
        ]
    )


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--db", type=Path, default=DB)
    ap.add_argument("--morphobr", type=Path, default=MORPHOBR)
    a = ap.parse_args()
    if not a.db.exists():
        raise SystemExit(f"{a.db} não existe; rode src/02_ingest_and_merge.py")
    construir(a.db, a.morphobr, a.db.parent / RELATORIO_NOME)


if __name__ == "__main__":
    main()
