"""Fase 5: exportação StarDict com banco e MorphoBr de brinquedo."""

import gzip
import importlib.util
import sqlite3
import sys
from html.parser import HTMLParser
from pathlib import Path

import pytest

from stardict import LeitorStarDict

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
flex = carregar("04_build_inflections")
exp = carregar("05_export_stardict")

VAZIAS = {"br", "hr", "img", "wbr"}


class Balanco(HTMLParser):
    def __init__(self):
        super().__init__()
        self.pilha, self.erros = [], []

    def handle_starttag(self, tag, attrs):
        if tag not in VAZIAS:
            self.pilha.append(tag)

    def handle_endtag(self, tag):
        if not self.pilha or self.pilha.pop() != tag:
            self.erros.append(tag)


def html_ok(h: str) -> bool:
    b = Balanco()
    b.feed(h)
    b.close()
    return not b.erros and not b.pilha


@pytest.fixture(scope="module")
def mini(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("exp")
    db = tmp / "l.db"
    con = sqlite3.connect(db)
    con.executescript(ingest.ESQUEMA)
    acs = {
        "garbo": [("dicaberto", "m.", "Galhardia, donaire, elegância.", None)],
        "garboso": [
            ("wikcionario", "Adjetivo", "que apresenta garbo", "Um rapaz garboso."),
            ("dicaberto", "adj.", "Que tem garbo.", None),
        ],
        "fitar": [
            ("wikcionario", "Verbo", "fixar os olhos em", None),
            ("dicaberto", "v. t.", "Fixar os olhos em.", None),  # repetida: sai uma vez
        ],
        "fazer": [("wikcionario", "Verbo", "criar; produzir", None)],
        "dizer": [("wikcionario", "Verbo", "exprimir por palavras", None)],
        "abafadamente": [("dicaberto", "adv.", "De modo [[abafado]] & <surdo>.", None)],
    }
    with con:
        for i, (p, lista) in enumerate(acs.items(), 1):
            con.execute("INSERT INTO lema VALUES (?,?,?,?)", (i, p, p, lista[0][0]))
            for o, (orig, cl, d, ex) in enumerate(lista, 1):
                con.execute(
                    "INSERT INTO acepcao (lema_id, origem, ordem, classe, definicao, exemplo,"
                    " grafia_fonte) VALUES (?,?,?,?,?,?,?)",
                    (i, orig, o, cl, d, ex, p),
                )
        con.execute("INSERT INTO lema VALUES (99, 'vazio', 'vazio', 'dicaberto')")
        con.execute("INSERT INTO sinonimo VALUES (1, 'galhardia', 'wikcionario')")
        con.execute(
            "INSERT INTO etimologia VALUES (1, 'wikcionario', ':Do italiano garbo')"
        )
        con.execute("INSERT INTO variante VALUES (3, 'phitar', 'grafia_1913', 'teste')")
    con.close()
    morpho = tmp / "m.tsv.gz"
    with gzip.open(morpho, "wt", encoding="utf-8") as f:
        f.write(
            "fitava\tfitar+V+IMPF+1+SG\n"
            "fitava-me\tfitar+V.eu.AD.1.SG+IMPF+3+SG\n"
            "fê-lo\tfazer+V.ele.ACC.3.M.SG+PRF+3+SG\n"
            "dir-se-ia\tdizer+V.se.AD.3.SG+COND+3+SG\n"
            "garbosas\tgaroso+A+F+PL\n"  # lema fora do banco: ignorada
        )
    rem.resolver(db)
    flex.construir(db, morpho)
    saidas = {}
    for formato in exp.FORMATOS:
        pasta = tmp / formato
        res = exp.exportar(db, pasta, formato, cliticas=True, morphobr=morpho)
        saidas[formato] = (res, LeitorStarDict(pasta / "maducionario.ifo"))
    return saidas


def test_ifo_tem_o_nome_que_o_plugin_procura(mini):
    for res, leitor in mini.values():
        assert leitor.info["bookname"] == "Maducionário"
        assert leitor.info["sametypesequence"] == "h"
        assert res["verbetes"] == 6  # lema sem acepção fica fora


def test_remissao_traz_a_definicao_do_alvo(mini):
    _, leitor = mini["Stardict"]
    [h] = leitor.buscar("garboso")
    assert (
        "Que tem garbo." in h and "→ <b>garbo</b>: Galhardia, donaire, elegância." in h
    )
    assert h.index("que apresenta garbo") < h.index(
        "Que tem garbo."
    )  # Wikcionário antes
    assert "<i>Um rapaz garboso.</i>" in h


def test_definicao_repetida_entre_fontes_sai_uma_vez(mini):
    _, leitor = mini["Stardict"]
    [h] = leitor.buscar("fitar")
    assert h.lower().count("fixar os olhos em") == 1


def test_sinonimo_e_etimologia(mini):
    _, leitor = mini["Stardict"]
    [h] = leitor.buscar("garbo")
    assert (
        "<i>Sinônimos:</i> galhardia" in h and "Etimologia:</i> Do italiano garbo" in h
    )


@pytest.mark.parametrize("formato", ["Stardict", "StardictMergeSyns"])
@pytest.mark.parametrize(
    "consulta, lema_def",
    [
        ("fitava", "fixar os olhos em"),
        ("fitava-me", "fixar os olhos em"),
        ("phitar", "fixar os olhos em"),
        ("fê-lo", "criar; produzir"),
        ("dir-se-ia", "exprimir por palavras"),
    ],
)
def test_formas_levam_ao_verbete(mini, formato, consulta, lema_def):
    _, leitor = mini[formato]
    assert any(lema_def in h for h in leitor.buscar(consulta))


def test_marcacao_de_wiki_some_e_html_e_escapado(mini):
    _, leitor = mini["Stardict"]
    [h] = leitor.buscar("abafadamente")
    assert "De modo abafado &amp; &lt;surdo&gt;." in h and "[[" not in h


def test_nenhuma_tag_quebrada(mini):
    for _, leitor in mini.values():
        for _, (off, tam) in leitor.idx:
            assert html_ok(leitor.dados[off : off + tam].decode("utf-8"))


def test_formatos_diferem_so_no_syn(mini):
    res_syn, l_syn = mini["Stardict"]
    res_merge, l_merge = mini["StardictMergeSyns"]
    assert any(n.startswith("maducionario.syn") for n in res_syn["arquivos"])
    assert not any(".syn" in n for n in res_merge["arquivos"])
    assert res_syn["chaves"] == res_merge["chaves"]
    assert l_syn.palavras() == len(l_merge.idx)


def test_html_verbete_trunca_etimologia_longa():
    v = exp.Verbete(1, "x", [exp.Acep("dicaberto", 1, "m.", "", "Coisa.", None)])
    v.etimologia = "palavra " * 100
    h = exp.html_verbete(v)
    assert h.endswith("…</small></p>") and len(h) < 400 and html_ok(h)


def test_byte_nulo_em_chave_nao_corrompe_os_indices(tmp_path):
    db = tmp_path / "l.db"
    con = sqlite3.connect(db)
    con.executescript(ingest.ESQUEMA)
    with con:
        for lid, grafia in ((1, "garbo"), (2, "a\0b")):
            con.execute(
                "INSERT INTO lema VALUES (?,?,?,?)",
                (lid, grafia, grafia, "wikcionario"),
            )
            con.execute(
                "INSERT INTO acepcao (lema_id, origem, ordem, classe, definicao,"
                " grafia_fonte) VALUES (?, 'wikcionario', 1, 'm.', 'Elegância.', ?)",
                (lid, grafia),
            )
        con.execute(
            "INSERT INTO variante VALUES (1, ?, 'forma_alternativa', 'wikcionario')",
            ("garbo\0so",),
        )
    con.close()
    exp.exportar(db, tmp_path / "dist")
    leitor = LeitorStarDict(tmp_path / "dist" / "maducionario.ifo")
    for consulta in ("garbo", "ab", "garboso"):
        assert "Elegância." in leitor.buscar(consulta)[0]
