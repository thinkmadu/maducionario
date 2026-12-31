"""Importador de pendências do Kindle com banco e pasta temporários."""

import importlib.util
import sqlite3
import sys
from pathlib import Path

import pytest

import glossario as g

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
imp = carregar("00_import_pendentes")

CABECALHO = "quando\tconsulta\tlema_popup\tmotivo\tlivro\tantes\tdepois\tnota"
LINHAS = [
    "2026-11-29T21:14:03\tfitava-me\tfitava\tfalta\tGente pobre\t...os olhos dele\tcom ternura...\t",
    "2026-11-29T21:15:40\tgarboso\tgarboso\tfraco\tGente pobre\thomem tão\te ...\tsó remete a garbo",
    "2026-11-29T21:16:00\tversta\t\tfalta\tAlma morta\tandou uma\tinteira\t",
    "2026-11-29T21:17:00\tGarbo,\tgarbo\tfalta\tDom Casmurro\tcom\te graça\t",
    "2026-11-30T08:00:00\tversta\t\tfalta\tCrime e castigo\ta meia\tdali\t",
    "2026-11-30T08:01:00\tamá-lo\t\tfalta\tO idiota\tera preciso\tainda\t",
    "2026-11-30T08:02:00\tpharmácia\t\tfalta\tO cortiço\tna\tda esquina\t",
]


@pytest.fixture
def ambiente(tmp_path):
    db = tmp_path / "l.db"
    con = sqlite3.connect(db)
    con.executescript(ingest.ESQUEMA)
    lemas = {
        "garbo": ["Galhardia, donaire, elegância."],
        "garboso": ["Que tem garbo."],
        "fitar": ["Fixar a vista em; olhar fixamente."],
        "amar": ["Ter amor a; querer bem."],
        "farmácia": ["Estabelecimento onde se preparam e vendem remédios."],
    }
    with con:
        for i, (p, defs) in enumerate(lemas.items(), 1):
            con.execute("INSERT INTO lema VALUES (?,?,?,'dicaberto')", (i, p, p))
            for d in defs:
                con.execute(
                    "INSERT INTO acepcao (lema_id, origem, ordem, classe, definicao, grafia_fonte)"
                    " VALUES (?, 'dicaberto', 1, 'm.', ?, ?)",
                    (i, d, p),
                )
    con.close()
    dados = tmp_path / "data"
    dados.mkdir()
    tsv = tmp_path / "pendentes.tsv"
    tsv.write_text(CABECALHO + "\n" + "\n".join(LINHAS) + "\n", encoding="utf-8")
    return {"db": db, "dados": dados, "tsv": tsv, "rel": tmp_path / "build" / "rel.md"}


def rodar(a, tsv=None):
    return imp.importar(tsv or a["tsv"], a["db"], a["dados"], a["rel"])


def conteudo(pasta: Path) -> dict[str, str]:
    return {p.name: p.read_text(encoding="utf-8") for p in sorted(pasta.iterdir())}


def test_classifica_os_quatro_casos(ambiente):
    res = rodar(ambiente)
    assert res["linhas_lidas"] == 7 and res["linhas_novas"] == 7
    assert res["itens"] == 6  # versta salva duas vezes vira um item
    assert res["por_caso"] == {
        imp.FLEXAO: 2,  # fitava-me → fitar, amá-lo → amar
        imp.FRACO: 1,  # garboso
        imp.AUSENTE: 1,  # versta
        imp.RESOLVIDA: 2,  # garbo, pharmácia → farmácia
    }
    flex = (ambiente["dados"] / "casos_flexao.tsv").read_text(encoding="utf-8")
    assert "fitava-me\tfitar\t1" in flex and "amá-lo\tamar\t1" in flex
    fila = (ambiente["dados"] / "fila_enriquecimento.tsv").read_text(encoding="utf-8")
    assert fila.splitlines()[1].startswith("garboso\tgarboso\t1\t")


def test_palavra_salva_duas_vezes_vira_um_item_com_contagem_2(ambiente):
    rodar(ambiente)
    vs = g.carregar(ambiente["dados"] / "custom_glossary.yaml")
    assert len(vs) == 1
    v = vs[0]
    assert (v["lema"], v["status"], v["vezes"]) == ("versta", "rascunho", 2)
    assert (
        "Alma morta" in v["fonte_contexto"] and "Crime e castigo" in v["fonte_contexto"]
    )
    corpus = (
        (ambiente["dados"] / "test_corpus.txt").read_text(encoding="utf-8").splitlines()
    )
    assert corpus.count("versta") == 1
    assert sorted(corpus) == sorted(
        ["fitava-me", "garboso", "versta", "garbo", "amá-lo", "pharmácia"]
    )


def test_importar_o_mesmo_tsv_duas_vezes_nao_duplica(ambiente):
    rodar(ambiente)
    antes = conteudo(ambiente["dados"])
    res = rodar(ambiente)
    assert res["linhas_novas"] == 0 and res["itens"] == 0
    assert conteudo(ambiente["dados"]) == antes
    registro = (ambiente["dados"] / "pendentes_importados.tsv").read_text(
        encoding="utf-8"
    )
    assert len(registro.splitlines()) == 1 + len(LINHAS)


def test_nova_consulta_da_mesma_palavra_nao_repete_destinos(ambiente, tmp_path):
    rodar(ambiente)
    outro = tmp_path / "outro.tsv"
    outro.write_text(
        "2026-12-01T10:00:00\tversta\t\tfalta\tAna Kariênina\tcada\tda estrada\t\n"
        "2026-12-01T10:01:00\tgarboso\tgarboso\tfraco\tO idiota\tum\tjovem\t\n",
        encoding="utf-8",
    )  # sem cabeçalho: também vale
    res = rodar(ambiente, outro)
    assert res["linhas_novas"] == 2 and res["rascunhos_novos"] == 0
    assert len(g.carregar(ambiente["dados"] / "custom_glossary.yaml")) == 1
    fila = (ambiente["dados"] / "fila_enriquecimento.tsv").read_text(encoding="utf-8")
    assert len(fila.splitlines()) == 2
    corpus = (
        (ambiente["dados"] / "test_corpus.txt").read_text(encoding="utf-8").splitlines()
    )
    assert len(corpus) == len(set(corpus)) == 6


def test_palavra_ja_no_glossario_nao_vira_rascunho(ambiente):
    gl = ambiente["dados"] / "custom_glossary.yaml"
    gl.write_text(
        "- lema: versta\n  classe: substantivo feminino\n  definicao: Medida russa.\n"
        "  fonte_contexto: teste\n  status: pronto\n",
        encoding="utf-8",
    )
    res = rodar(ambiente)
    assert res["por_caso"][imp.AUSENTE] == 1 and res["rascunhos_novos"] == 0
    assert [v["lema"] for v in g.carregar(gl)] == ["versta"]


def test_rascunho_nao_entra_no_banco(ambiente):
    rodar(ambiente)
    vs = g.carregar(ambiente["dados"] / "custom_glossary.yaml")
    g.ingerir(ambiente["db"], vs)
    con = sqlite3.connect(ambiente["db"])
    assert con.execute(
        "SELECT count(*) FROM lema WHERE chave = 'versta'"
    ).fetchone() == (0,)
    con.close()


def test_relatorio_tem_contagem_e_rascunhos(ambiente):
    rodar(ambiente)
    texto = ambiente["rel"].read_text(encoding="utf-8")
    assert "| ausente das fontes | 1 |" in texto
    assert "## Rascunhos esperando definição" in texto and "| versta | 2 |" in texto


def test_verbete_expandido_pela_fase_3_deixa_de_ser_fraco(ambiente):
    rem = carregar("03_resolve_remissoes")
    rem.resolver(ambiente["db"])
    banco = imp.Banco.abrir(ambiente["db"])
    assert banco.lemas["garboso"] not in banco.fraco


@pytest.mark.parametrize(
    "forma, bases",
    [
        ("fitava-me", ["fitava"]),
        ("fê-lo", ["fer", "fazer", "fê"]),
        ("vendê-lo", ["vender", "vendez", "vendê"]),
        ("dir-se-ia", ["dizer", "diria"]),
        ("garboso", []),
    ],
)
def test_sem_clitico(forma, bases):
    assert imp.sem_clitico(forma) == bases


def test_clitico_sem_verbo_conhecido_nao_vira_rascunho(ambiente, tmp_path):
    tsv = tmp_path / "c.tsv"
    tsv.write_text(
        "2026-12-02T10:00:00\tzurbá-lo\t\tfalta\tx\t\t\t\n", encoding="utf-8"
    )
    res = rodar(ambiente, tsv)
    assert res["por_caso"][imp.FLEXAO] == 1 and res["rascunhos_novos"] == 0
    assert not (ambiente["dados"] / "custom_glossary.yaml").exists()


def test_sem_kindle_avisa(tmp_path, monkeypatch):
    monkeypatch.setattr(imp.glob, "glob", lambda _: [])
    with pytest.raises(SystemExit, match="Saia do KOReader"):
        imp.achar_tsv(tmp_path)


def test_separador_unicode_vindo_do_livro_nao_cria_registro(tmp_path):
    tsv = tmp_path / "pendentes.tsv"
    tsv.write_text(
        "2026-12-31\tversta\t\tfalta\tDom\u2028Casmurro\x0bx\tantes\tdepois\t\n",
        encoding="utf-8",
    )
    assert [d["consulta"] for d in imp.ler_tsv(tsv)] == ["versta"]
