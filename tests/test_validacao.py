"""Fase 6: validador com StarDict de brinquedo gerado pela Fase 5."""

import importlib.util
import sqlite3
import sys
from pathlib import Path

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
exp = carregar("05_export_stardict")
val = carregar("06_validate_sdcv")


def test_util_reconhece_remissao_sem_saida():
    assert val.util("<ol><li>Fixar os olhos em.</li></ol>")
    assert not val.util("<ol><li>O mesmo que garbo.</li></ol>")
    assert val.util("<ol><li>Que tem garbo.<br>→ <b>garbo</b>: elegância</li></ol>")


def test_validar_classifica_e_grava_relatorio(tmp_path):
    db = tmp_path / "l.db"
    con = sqlite3.connect(db)
    con.executescript(ingest.ESQUEMA)
    with con:
        for i, (p, d) in enumerate(
            [
                ("garbo", "Elegância."),
                ("garboso", "Que tem garbo."),
                ("tolo", "O mesmo que xyz."),
            ],
            1,
        ):
            con.execute("INSERT INTO lema VALUES (?,?,?,'dicaberto')", (i, p, p))
            con.execute(
                "INSERT INTO acepcao (lema_id, origem, ordem, classe, definicao, grafia_fonte)"
                " VALUES (?, 'dicaberto', 1, 'm.', ?, ?)",
                (i, d, p),
            )
        con.execute(
            "INSERT INTO variante VALUES (3, 'tola', 'forma_alternativa', 'teste')"
        )
    con.close()
    rem.resolver(db)
    exp.exportar(db, tmp_path / "dist", "Stardict")
    corpus = tmp_path / "c.tsv"
    corpus.write_text(
        "palavra\tlema\ttipo\ngarboso\tgarboso\tt\ntola\tgarbo\tt\ntolo\ttolo\tt\nzzz\tzzz\tt\n",
        encoding="utf-8",
    )
    kindle = tmp_path / "k.txt"
    kindle.write_text(
        "garboso\ngarbo\n", encoding="utf-8"
    )  # garboso repetido conta uma vez
    rel = tmp_path / "rel.md"
    [r] = val.validar(
        [tmp_path / "dist" / "maducionario.ifo"], corpus, kindle, rel, voltas=1
    )
    res = {p: x for p, _, _, x in r["falhas"]}
    assert r["total"] == 5 and r["uteis"] == 2  # garboso e garbo (Kindle)
    assert res == {"tola": "outro lema", "tolo": "só remissão", "zzz": "ausente"}
    assert "| zzz | zzz | t | ausente |" in rel.read_text(encoding="utf-8")
