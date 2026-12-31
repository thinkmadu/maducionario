"""Fase 4: tabela `forma` (MorphoBr, grafia pré-Acordo e de Portugal).

Os testes de unidade usam um MorphoBr de brinquedo; os do banco real pulam se
`src/04_build_inflections.py` ainda não rodou.
"""

import gzip
import importlib.util
import sqlite3
import sys
from pathlib import Path

import pytest

from fontes import chave

RAIZ = Path(__file__).resolve().parents[1]
DB = RAIZ / "build" / "lexicon.db"


def carregar(nome: str):
    spec = importlib.util.spec_from_file_location(
        nome.replace(".", "_"), RAIZ / "src" / f"{nome}.py"
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


ingest = carregar("02_ingest_and_merge")
flex = carregar("04_build_inflections")


@pytest.fixture
def mini(tmp_path):
    db = tmp_path / "l.db"
    con = sqlite3.connect(db)
    con.executescript(ingest.ESQUEMA)
    with con:
        for i, p in enumerate(["fitar", "fazer", "ideia", "econômico", "belo"], 1):
            con.execute("INSERT INTO lema VALUES (?,?,?,'wikcionario')", (i, p, p))
    con.close()
    morpho = tmp_path / "m.tsv.gz"
    with gzip.open(morpho, "wt", encoding="utf-8") as f:
        f.write(
            "fitava\tfitar+V+IMPF+1+SG\n"
            "fitava-me\tfitar+V.eu.AD.1.SG+IMPF+3+SG\n"
            "fizera\tfazer+V+PQP+1+SG\n"
            "fá-lo-ia\tfazer+V.ele.ACC.3.M.SG+COND+3+SG\n"
            "belíssimas\tbelo+A+SUPER+F+PL\n"
            "ideias\tideia+N+F+PL\n"
            "zunir\tzunir+V+INF\n"
        )
    return db, morpho


def formas(db):
    con = sqlite3.connect(db)
    r = {(f, l, t) for f, l, _, t in con.execute("SELECT * FROM forma")}
    con.close()
    return r


def test_formas_sem_clitico_e_grafias(mini):
    db, morpho = mini
    res = flex.construir(db, morpho)
    fs = formas(db)
    assert {
        ("fitava", "fitar", "morphobr"),
        ("fizera", "fazer", "morphobr"),
        ("belíssimas", "belo", "morphobr"),
        ("ideias", "ideia", "morphobr"),
    } <= fs
    assert ("idéia", "ideia", "pre_acordo") in fs and (
        "idéias",
        "ideia",
        "pre_acordo",
    ) in fs
    assert ("económico", "econômico", "pt_eu") in fs
    assert not any("-" in f for f, _, _ in fs)  # clítico fica fora do banco
    assert res["cliticas_morphobr"] == 2 and res["linhas_sem_lema"] == 1


def test_idempotente(mini):
    db, morpho = mini
    flex.construir(db, morpho)
    primeiro = formas(db)
    flex.construir(db, morpho)
    assert formas(db) == primeiro


def test_cliticas_saem_do_morphobr(mini):
    db, morpho = mini
    con = sqlite3.connect(db)
    lemas = dict(con.execute("SELECT chave, id FROM lema"))
    con.close()
    assert set(flex.formas_cliticas(lemas, morpho)) == {
        ("fitava-me", 1),
        ("fá-lo-ia", 2),
    }


# ---------------------------------------------------------------- banco real


def _tem_forma():
    if not DB.exists():
        return False
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    ok = con.execute("SELECT 1 FROM sqlite_master WHERE name = 'forma'").fetchone()
    con.close()
    return bool(ok)


real = pytest.mark.skipif(not _tem_forma(), reason="rode src/04_build_inflections.py")


@real
@pytest.mark.parametrize(
    "forma, lema",
    [
        ("fiz", "fazer"),  # conjugação irregular
        ("pusera", "pôr"),  # mais-que-perfeito
        ("dissera", "dizer"),
        ("fizera", "fazer"),
        ("belíssimas", "belo"),  # superlativo sintético
        ("paupérrimo", "pobre"),
        ("lêem", "ler"),  # grafia pré-Acordo
        ("fitava", "fitar"),
        ("verstas", "versta"),  # plural de verbete do glossário
        ("garbosa", "garboso"),
        ("enlevo", "enlêvo"),  # acento diferencial anterior a 1971
        ("isbás", "isbá"),  # plural de verbete do glossário fora do MorphoBr
        ("copeques", "copeque"),
    ],
)
def test_forma_leva_ao_lema_no_banco_real(forma, lema):
    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    lemas = {
        r[0]
        for r in con.execute("SELECT lema FROM forma WHERE forma = ?", (chave(forma),))
    }
    con.close()
    assert lema in lemas
