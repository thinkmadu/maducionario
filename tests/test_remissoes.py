"""Resolvedor de remissões (Fase 3) sobre um banco pequeno criado no teste."""

import importlib.util
import sqlite3
import sys
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[1] / "src"


def carregar(nome: str):
    spec = importlib.util.spec_from_file_location(
        nome.replace(".", "_"), SRC / f"{nome}.py"
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


ingest = carregar("02_ingest_and_merge")
rem = carregar("03_resolve_remissoes")


def criar_banco(caminho: Path, lemas: dict[str, list[str]], variantes=()) -> Path:
    con = sqlite3.connect(caminho)
    con.executescript(ingest.ESQUEMA)
    with con:
        for i, (palavra, defs) in enumerate(lemas.items(), 1):
            con.execute(
                "INSERT INTO lema VALUES (?,?,?,?)", (i, palavra, palavra, "dicaberto")
            )
            for o, d in enumerate(defs, 1):
                con.execute(
                    "INSERT INTO acepcao (lema_id, origem, ordem, classe, definicao, grafia_fonte)"
                    " VALUES (?, 'dicaberto', ?, 'adj.', ?, ?)",
                    (i, o, d, palavra),
                )
        for var, alvo in variantes:
            lid = con.execute(
                "SELECT id FROM lema WHERE chave = ?", (alvo,)
            ).fetchone()[0]
            con.execute(
                "INSERT INTO variante VALUES (?,?,'grafia_1913','teste')", (lid, var)
            )
    con.close()
    return caminho


def remissoes(db: Path) -> dict[str, tuple]:
    con = sqlite3.connect(db)
    linhas = con.execute(
        "SELECT l.chave, r.alvo, r.saltos, r.definicao_expandida FROM remissao r"
        " JOIN acepcao a ON a.id = r.acepcao_id JOIN lema l ON l.id = a.lema_id"
    ).fetchall()
    con.close()
    return {k: (alvo, s, d) for k, alvo, s, d in linhas}


@pytest.mark.parametrize(
    "texto, alvo",
    [
        ("Que tem garbo.", "garbo"),
        ("que apresenta garbo, elegância", "garbo, elegância"),
        ("O mesmo que [[bandear:1]].", "bandear"),
        ("mesmo que touro", "touro"),
        ("Relativo ao movimento.", "movimento"),
        ("Acto ou effeito de garbar.", "garbar"),
        ("ver boate", "boate"),
        ("(V. [[bandear:1]]).", "bandear"),
        ("v. t. (e der.) O mesmo que abrandar, etc.", "abrandar"),
        ("plural de marido", "marido"),
        ("variante de gogó", "gogó"),
        ("fem. de [[trapeiro:1]].", "trapeiro"),
        ("O mesmo que homónimo. (Cast. tocayo)", "homónimo"),
        ("O mesmo que neblina. (Cp. nuvre)", "neblina"),
    ],
)
def test_detecta_remissao(texto, alvo):
    assert rem.detectar(texto)[1] == alvo


@pytest.mark.parametrize(
    "texto",
    [
        "Galhardia, donaire, elegância.",
        "Diz-se de quem anda depressa.",
        "Que tem a forma e aparência da substância do cérebro.",
        "variante de zíper: item de fechamento de roupas como calças",
    ],
)
def test_nao_confunde_definicao_plena(texto):
    assert rem.detectar(texto) is None


def test_garbo_expande_garboso(tmp_path):
    db = criar_banco(
        tmp_path / "l.db",
        {
            "garbo": ["Galhardia, donaire, elegância."],
            "garboso": ["Que tem garbo.", "que apresenta garbo, elegância"],
        },
    )
    res = rem.resolver(db)
    alvo, saltos, d = remissoes(db)["garboso"]
    assert (alvo, saltos, d) == ("garbo", 1, "Galhardia, donaire, elegância.")
    assert res["circulares_antes"] == 2 and res["circulares_depois"] == 0
    assert res["lemas_antes"] == 1 and res["lemas_depois"] == 0


def test_cadeia_de_dois_saltos(tmp_path):
    db = criar_banco(
        tmp_path / "l.db",
        {
            "a": ["O mesmo que b."],
            "b": ["O mesmo que c."],
            "c": ["Definição plena de c."],
        },
    )
    rem.resolver(db)
    r = remissoes(db)
    assert r["a"] == ("b", 2, "Definição plena de c.")
    assert r["b"] == ("c", 1, "Definição plena de c.")


def test_tres_saltos_passa_do_limite(tmp_path):
    db = criar_banco(
        tmp_path / "l.db",
        {
            "a": ["O mesmo que b."],
            "b": ["O mesmo que c."],
            "c": ["O mesmo que d."],
            "d": ["Fim."],
        },
    )
    rem.resolver(db)
    assert remissoes(db)["a"][1:] == (-1, None)


def test_ciclo_nao_trava(tmp_path):
    db = criar_banco(
        tmp_path / "l.db", {"a": ["O mesmo que b."], "b": ["O mesmo que a."]}
    )
    res = rem.resolver(db)
    r = remissoes(db)
    assert r["a"][1:] == (-1, None) and r["b"][1:] == (-1, None)
    assert res["circulares_depois"] == 2


def test_alvo_ausente_e_auto_remissao(tmp_path):
    db = criar_banco(tmp_path / "l.db", {"a": ["O mesmo que zzz."], "b": ["Ver b."]})
    rem.resolver(db)
    r = remissoes(db)
    assert r["a"] == ("zzz", -1, None)
    assert r["b"][1] == -1


def test_alvo_por_variante_e_acepcao_plena_posterior(tmp_path):
    db = criar_banco(
        tmp_path / "l.db",
        {
            "besouro": ["O mesmo que escaravelho.", "Inseto coleóptero."],
            "x": ["O mesmo que besoiro."],
        },
        variantes=[("besoiro", "besouro")],
    )
    rem.resolver(db)
    assert remissoes(db)["x"] == ("besouro", 1, "Inseto coleóptero.")


def test_grafia_europeia_acha_o_lema_pela_chave_sem_acento(tmp_path):
    db = criar_banco(
        tmp_path / "l.db",
        {
            "homônimo": ["Pessoa com o mesmo nome de outra."],
            "tocaio": ["O mesmo que homónimo. (Cast. tocayo)"],
        },
    )
    rem.resolver(db)
    assert remissoes(db)["tocaio"] == (
        "homônimo",
        1,
        "Pessoa com o mesmo nome de outra.",
    )


def test_idempotente_e_relatorio(tmp_path):
    db = criar_banco(
        tmp_path / "l.db", {"garbo": ["Elegância."], "garboso": ["Que tem garbo."]}
    )
    rel = tmp_path / "rel.md"
    primeiro = rem.resolver(db, rel)
    segundo = rem.resolver(db, rel)
    assert primeiro == segundo
    con = sqlite3.connect(db)
    assert con.execute("SELECT count(*) FROM remissao").fetchone()[0] == 1
    con.close()
    texto = rel.read_text(encoding="utf-8")
    assert "Acepções circulares" in texto and "Antes" in texto and "Depois" in texto


def test_homografo_escolhe_acepcao_da_mesma_classe(tmp_path):
    db = tmp_path / "h.db"
    con = sqlite3.connect(db)
    con.executescript(ingest.ESQUEMA)
    with con:
        con.execute("INSERT INTO lema VALUES (1, 'cara', 'cara', 'wikcionario')")
        con.execute("INSERT INTO lema VALUES (2, 'carinha', 'carinha', 'wikcionario')")
        for lid, cl, d in [
            (1, "Preposição", "em direção a, para, contra"),
            (1, "Substantivo", "parte anterior da cabeça"),
            (2, "Substantivo", "o mesmo que cara"),
        ]:
            con.execute(
                "INSERT INTO acepcao (lema_id, origem, ordem, classe, definicao, grafia_fonte)"
                " VALUES (?, 'wikcionario', 1, ?, ?, 'x')",
                (lid, cl, d),
            )
    con.close()
    rem.resolver(db)
    con = sqlite3.connect(db)
    assert con.execute("SELECT definicao_expandida FROM remissao").fetchone() == (
        "parte anterior da cabeça",
    )
    con.close()


@pytest.mark.parametrize(
    "classe, fam",
    [
        ("Substantivo", "sub"),
        ("m.", "sub"),
        ("f. pl.", "sub"),
        ("adj.", "adj"),
        ("v. t.", "verbo"),
        ("Forma verbal", "verbo"),
        ("Advérbio", "adv"),
        ("Preposição", "preposição"),
    ],
)
def test_familia(classe, fam):
    assert rem.familia(classe) == fam
