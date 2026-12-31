"""Glossário próprio: YAML real, validação e ingestão num banco pequeno."""

import importlib.util
import sqlite3
import sys
from pathlib import Path

import pytest

import glossario as g

SRC = Path(__file__).resolve().parents[1] / "src"


def _ingest():
    spec = importlib.util.spec_from_file_location(
        "ingest_02", SRC / "02_ingest_and_merge.py"
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


ESQUEMA = _ingest().ESQUEMA


def verbete(lema, status="pronto", **extra):
    v = {
        "lema": lema,
        "classe": "substantivo masculino",
        "definicao": f"Definição de {lema}.",
        "fonte_contexto": "teste",
        "status": status,
    }
    v.update(extra)
    return v


@pytest.fixture
def db(tmp_path):
    caminho = tmp_path / "l.db"
    con = sqlite3.connect(caminho)
    con.executescript(ESQUEMA)
    with con:
        con.execute("INSERT INTO lema VALUES (1, 'samovar', 'samovar', 'dicaberto')")
        con.execute(
            "INSERT INTO acepcao (lema_id, origem, ordem, classe, definicao, grafia_fonte)"
            " VALUES (1, 'dicaberto', 1, 'm.', 'Vaso de metal.', 'samovar')"
        )
    con.close()
    return caminho


def test_yaml_real_carrega_e_tem_versta_e_mujique():
    vs = g.carregar()
    lemas = {v["lema"] for v in vs}
    assert {"versta", "mujique"} <= lemas
    assert len(g.prontos(vs)) >= 40


@pytest.mark.parametrize(
    "lista, erro",
    [
        ([{"lema": "x", "status": "pronto"}], "falta o campo classe"),
        ([verbete("x", status="feito")], "status 'feito' inválido"),
        ([verbete("x"), verbete("X ")], "lema repetido"),
        ([verbete("x", definicao="  ")], "campo definicao vazio"),
        ([verbete("x", variantes="y")], "variantes deve ser lista"),
        ({"lema": "x"}, "deve ser uma lista"),
    ],
)
def test_validacao_recusa(lista, erro):
    with pytest.raises(g.GlossarioInvalido, match=erro):
        g.validar(lista)


def test_rascunho_pode_vir_sem_definicao():
    g.validar([verbete("x", status="rascunho", definicao="", classe="")])


def test_rascunho_nao_entra_no_banco(db):
    vs = g.validar(
        [
            verbete("versta", etimologia="Do russo.", variantes=["verste"]),
            verbete("samovar"),
            verbete("zzz", status="rascunho", definicao=""),
        ]
    )
    res = g.ingerir(db, vs)
    assert res == {"prontos": 2, "lemas_novos": 1, "lemas_existentes": 1}
    con = sqlite3.connect(db)
    q = lambda s, *p: con.execute(s, p).fetchall()
    assert q("SELECT count(*) FROM lema WHERE chave = 'zzz'") == [(0,)]
    assert q(
        "SELECT a.definicao FROM acepcao a JOIN lema l ON l.id = a.lema_id"
        " WHERE l.chave = 'versta' AND a.origem = 'glossario'"
    ) == [("Definição de versta.",)]
    assert q("SELECT fontes FROM lema WHERE chave = 'samovar'") == [
        ("dicaberto,glossario",)
    ]
    assert q("SELECT variante FROM variante WHERE origem = 'glossario'") == [
        ("verste",)
    ]
    assert q("SELECT texto FROM etimologia WHERE origem = 'glossario'") == [
        ("Do russo.",)
    ]
    con.close()


def test_ingestao_idempotente(db):
    vs = g.validar([verbete("versta"), verbete("samovar")])
    g.ingerir(db, vs)
    g.ingerir(db, vs)
    con = sqlite3.connect(db)
    assert con.execute(
        "SELECT count(*) FROM acepcao WHERE origem = 'glossario'"
    ).fetchone() == (2,)
    assert con.execute(
        "SELECT fontes FROM lema WHERE chave = 'samovar'"
    ).fetchone() == ("dicaberto,glossario",)
    assert con.execute("SELECT count(*) FROM lema").fetchone() == (2,)
    con.close()


def test_yaml_real_inteiro_entra_no_banco(db):
    vs = g.carregar()
    g.ingerir(db, vs)
    con = sqlite3.connect(db)
    presentes = {
        k
        for (k,) in con.execute(
            "SELECT l.chave FROM lema l JOIN acepcao a ON a.lema_id = l.id WHERE a.origem = 'glossario'"
        )
    }
    con.close()
    assert presentes == {g.chave(v["lema"]) for v in g.prontos(vs)}
