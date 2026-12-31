"""Glossário próprio (data/custom_glossary.yaml): carga, validação e ingestão.

Só verbete `status: pronto` entra no banco, como acepção de origem `glossario`
(mais etimologia e variantes, quando houver). Rascunho fica no YAML esperando
definição e nunca chega ao popup.

    uv run python src/glossario.py                 # só valida e conta
    uv run python src/glossario.py --ingerir [--db build/lexicon.db]
"""

from __future__ import annotations

import argparse
import sqlite3
from pathlib import Path

import yaml

from fontes import chave

RAIZ = Path(__file__).resolve().parents[1]
YAML = RAIZ / "data" / "custom_glossary.yaml"
DB = RAIZ / "build" / "lexicon.db"
OBRIGATORIOS = ("lema", "classe", "definicao", "fonte_contexto", "status")
STATUS = ("pronto", "rascunho")
ORIGEM = "glossario"


class GlossarioInvalido(ValueError):
    pass


def validar(verbetes) -> list[dict]:
    """Confere a lista inteira e levanta GlossarioInvalido com todos os erros."""
    if verbetes is None:
        return []
    if not isinstance(verbetes, list):
        raise GlossarioInvalido("o glossário deve ser uma lista de verbetes")
    erros, vistos = [], {}
    for i, v in enumerate(verbetes, 1):
        onde = f"verbete {i}"
        if not isinstance(v, dict):
            erros.append(f"{onde}: não é um mapa")
            continue
        onde = f"verbete {i} ({v.get('lema', '?')})"
        for campo in OBRIGATORIOS:
            if campo not in v:
                erros.append(f"{onde}: falta o campo {campo}")
        status = v.get("status")
        if status not in STATUS:
            erros.append(f"{onde}: status {status!r} inválido (use pronto ou rascunho)")
        exigidos = OBRIGATORIOS if status == "pronto" else ("lema", "status")
        for campo in exigidos:
            if campo in v and not str(v[campo] or "").strip():
                erros.append(f"{onde}: campo {campo} vazio")
        variantes = v.get("variantes", [])
        if not isinstance(variantes, list) or not all(
            isinstance(x, str) for x in variantes
        ):
            erros.append(f"{onde}: variantes deve ser lista de textos")
        k = chave(str(v.get("lema") or ""))
        if k:
            if k in vistos:
                erros.append(f"{onde}: lema repetido (já no verbete {vistos[k]})")
            vistos[k] = i
    if erros:
        raise GlossarioInvalido("\n".join(erros))
    return verbetes


def carregar(caminho: Path = YAML) -> list[dict]:
    with open(caminho, encoding="utf-8") as f:
        return validar(yaml.safe_load(f))


def prontos(verbetes: list[dict]) -> list[dict]:
    return [v for v in verbetes if v["status"] == "pronto"]


def _aceitar_origem(con: sqlite3.Connection, tabela: str) -> None:
    """Acrescenta 'glossario' ao CHECK de origem (refaz a tabela, receita do SQLite)."""
    sql = con.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = ?", (tabela,)
    ).fetchone()[0]
    if f"'{ORIGEM}'" in sql:
        return
    antigo = "'wikcionario', 'dicaberto')"
    if antigo not in sql:
        raise RuntimeError(f"CHECK de origem inesperado em {tabela}: {sql}")
    novo = sql.replace(antigo, f"'wikcionario', 'dicaberto', '{ORIGEM}')", 1).replace(
        f"CREATE TABLE {tabela}", f"CREATE TABLE {tabela}_nova", 1
    )
    indices = [
        s
        for (s,) in con.execute(
            "SELECT sql FROM sqlite_master WHERE type = 'index' AND tbl_name = ? AND sql IS NOT NULL",
            (tabela,),
        )
    ]
    con.execute("PRAGMA legacy_alter_table = ON")
    con.execute(novo)
    con.execute(f"INSERT INTO {tabela}_nova SELECT * FROM {tabela}")
    con.execute(f"DROP TABLE {tabela}")
    con.execute(f"ALTER TABLE {tabela}_nova RENAME TO {tabela}")
    for s in indices:
        con.execute(s)
    con.execute("PRAGMA legacy_alter_table = OFF")


def ingerir(db: Path, verbetes: list[dict]) -> dict:
    """Grava os verbetes prontos no banco. Idempotente: tira antes o que veio do glossário."""
    con = sqlite3.connect(db)
    with con:
        for t in ("acepcao", "etimologia"):
            _aceitar_origem(con, t)
        con.execute("DELETE FROM acepcao WHERE origem = ?", (ORIGEM,))
        con.execute("DELETE FROM etimologia WHERE origem = ?", (ORIGEM,))
        con.execute("DELETE FROM variante WHERE origem = ?", (ORIGEM,))
        con.execute("DELETE FROM lema WHERE fontes = ?", (ORIGEM,))
        con.execute(
            "UPDATE lema SET fontes = replace(fontes, ',' || ?, '') WHERE fontes LIKE '%,' || ?",
            (ORIGEM, ORIGEM),
        )
        novos = existentes = 0
        for v in prontos(verbetes):
            k = chave(v["lema"])
            linha = con.execute("SELECT id FROM lema WHERE chave = ?", (k,)).fetchone()
            if linha:
                lid = linha[0]
                existentes += 1
                con.execute(
                    "UPDATE lema SET fontes = fontes || ',' || ? WHERE id = ?",
                    (ORIGEM, lid),
                )
            else:
                novos += 1
                lid = con.execute(
                    "INSERT INTO lema (chave, grafia, fontes) VALUES (?,?,?)",
                    (k, v["lema"].strip(), ORIGEM),
                ).lastrowid
            con.execute(
                "INSERT INTO acepcao (lema_id, origem, ordem, classe, definicao, grafia_fonte)"
                " VALUES (?,?,1,?,?,?)",
                (
                    lid,
                    ORIGEM,
                    v["classe"].strip(),
                    v["definicao"].strip(),
                    v["lema"].strip(),
                ),
            )
            if str(v.get("etimologia") or "").strip():
                con.execute(
                    "INSERT OR IGNORE INTO etimologia VALUES (?,?,?)",
                    (lid, ORIGEM, v["etimologia"].strip()),
                )
            for var in v.get("variantes", []):
                if chave(var) != k:
                    con.execute(
                        "INSERT OR IGNORE INTO variante VALUES (?,?,'forma_alternativa',?)",
                        (lid, var, ORIGEM),
                    )
    con.close()
    return {
        "prontos": novos + existentes,
        "lemas_novos": novos,
        "lemas_existentes": existentes,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--yaml", type=Path, default=YAML)
    ap.add_argument("--db", type=Path, default=DB)
    ap.add_argument("--ingerir", action="store_true", help="grava os prontos no banco")
    a = ap.parse_args()
    vs = carregar(a.yaml)
    print(
        f"{len(vs)} verbetes válidos: {len(prontos(vs))} prontos, {len(vs) - len(prontos(vs))} rascunhos"
    )
    if a.ingerir:
        print(ingerir(a.db, vs))


if __name__ == "__main__":
    main()
