"""Critério de pronto da Fase 2 sobre build/lexicon.db.

Pula se o banco ainda não foi gerado (`uv run python src/02_ingest_and_merge.py`,
cerca de 30 s com os dumps em data/raw/).
"""

import sqlite3
from pathlib import Path

import pytest

from fontes import chave

RAIZ = Path(__file__).resolve().parents[1]
DB = RAIZ / "build" / "lexicon.db"
PALAVRAS = RAIZ / "data" / "palavras_literarias.tsv"

pytestmark = pytest.mark.skipif(
    not DB.exists(),
    reason="build/lexicon.db não gerado; rode src/02_ingest_and_merge.py",
)


@pytest.fixture(scope="module")
def con():
    c = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    yield c
    c.close()


def palavras():
    linhas = PALAVRAS.read_text(encoding="utf-8").splitlines()
    return [
        dict(zip(linhas[0].split("\t"), l.split("\t"))) for l in linhas[1:] if l.strip()
    ]


def test_lista_tem_30_palavras_e_as_obrigatorias():
    ps = [p["palavra"] for p in palavras()]
    assert len(ps) == 30 and len(set(ps)) == 30
    assert {"garboso", "estólido", "alvíssaras", "tílburi"} <= set(ps)


def test_zero_verbetes_vazios(con):
    assert (
        con.execute(
            "SELECT count(*) FROM lema WHERE id NOT IN (SELECT lema_id FROM acepcao)"
        ).fetchone()[0]
        == 0
    )
    assert (
        con.execute(
            "SELECT count(*) FROM acepcao WHERE trim(definicao) = ''"
        ).fetchone()[0]
        == 0
    )


def test_lemas_unicos_e_contagem(con):
    # Lema criado só pelo glossário (Fase 3) fica fora da contagem da Fase 2.
    total, distintos = con.execute(
        "SELECT count(*), count(DISTINCT chave) FROM lema WHERE fontes != 'glossario'"
    ).fetchone()
    assert total == distintos
    # A união exata da Fase 1 tem 175.774 chaves; a ligação de grafia antiga
    # junta algumas, então o banco fica um pouco abaixo e nunca acima.
    assert 165_000 < total <= 175_774
    meta = dict(con.execute("SELECT chave, valor FROM meta"))
    assert int(meta["lemas"]) == total


def test_toda_acepcao_tem_origem_conhecida(con):
    origens = {r[0] for r in con.execute("SELECT DISTINCT origem FROM acepcao")}
    assert (
        {"wikcionario", "dicaberto"}
        <= origens
        <= {"wikcionario", "dicaberto", "glossario"}
    )


@pytest.mark.parametrize("p", palavras(), ids=lambda p: p["palavra"])
def test_palavra_literaria(con, p):
    row = con.execute(
        "SELECT id FROM lema WHERE chave = ?", (chave(p["palavra"]),)
    ).fetchone()
    assert row, f"{p['palavra']} ausente do banco"
    origens = {
        r[0]
        for r in con.execute(
            "SELECT DISTINCT origem FROM acepcao WHERE lema_id = ?", row
        )
    }
    # A origem `glossario` (Fase 3) se soma às fontes abertas sem substituí-las.
    assert origens - {"glossario"} == set(p["origens"].split(","))


def test_alvissaras_traz_a_acepcao_de_1913(con):
    defs = con.execute(
        "SELECT a.definicao FROM acepcao a JOIN lema l ON l.id = a.lema_id "
        "WHERE l.chave = 'alvíssaras' AND a.origem = 'dicaberto' AND a.grafia_fonte = 'alvíçaras'"
    ).fetchall()
    assert defs and "boas novas" in defs[0][0]
    assert con.execute(
        "SELECT 1 FROM variante v JOIN lema l ON l.id = v.lema_id WHERE l.chave = 'alvíssaras' AND v.variante = 'alvíçaras'"
    ).fetchone()


def test_sinonimos_das_duas_origens(con):
    def sins(lema, origem):
        return {
            r[0]
            for r in con.execute(
                "SELECT s.sinonimo FROM sinonimo s JOIN lema l ON l.id = s.lema_id WHERE l.chave = ? AND s.origem = ?",
                (lema, origem),
            )
        }

    assert {"estúpido", "parvo"} <= sins("estólido", "wikcionario")
    assert "elegante" in sins("garboso", "own")


def test_garboso_no_dicaberto_e_remissao(con):
    # A acepção bruta continua remissão; a expansão fica na tabela `remissao`.
    defs = [
        r[0]
        for r in con.execute(
            "SELECT a.definicao FROM acepcao a JOIN lema l ON l.id = a.lema_id WHERE l.chave = 'garboso' AND a.origem = 'dicaberto'"
        )
    ]
    assert defs == ["Que tem garbo."]


def glossario_gravado(con) -> bool:
    return bool(
        con.execute(
            "SELECT 1 FROM acepcao WHERE origem = 'glossario' LIMIT 1"
        ).fetchone()
    )


@pytest.mark.parametrize("palavra", ["versta", "mujique"])
def test_realia_russa_vem_do_glossario(con, palavra):
    if not glossario_gravado(con):
        pytest.skip("glossário não gravado; rode src/glossario.py --ingerir")
    origens = {
        r[0]
        for r in con.execute(
            "SELECT a.origem FROM acepcao a JOIN lema l ON l.id = a.lema_id WHERE l.chave = ?",
            (palavra,),
        )
    }
    assert origens == {"glossario"}


def test_todo_verbete_pronto_do_glossario_esta_no_banco(con):
    if not glossario_gravado(con):
        pytest.skip("glossário não gravado; rode src/glossario.py --ingerir")
    import glossario

    esperados = {chave(v["lema"]) for v in glossario.prontos(glossario.carregar())}
    presentes = {
        r[0]
        for r in con.execute(
            "SELECT l.chave FROM lema l JOIN acepcao a ON a.lema_id = l.id WHERE a.origem = 'glossario'"
        )
    }
    assert presentes == esperados
