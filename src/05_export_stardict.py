"""Fase 5: exporta build/lexicon.db para StarDict com HTML limpo para tinta eletrônica.

Cada lema vira um verbete. As chaves de busca são a grafia do lema, as variantes
(tabela `variante`), as formas da Fase 4 (tabela `forma`) e, com --cliticas, as
formas com clítico do MorphoBr (fitava-me, fê-lo, dir-se-ia).

Ordem das acepções: glossário próprio, Wikcionário, Dicionário Aberto. Definição
repetida entre fontes sai uma vez só. Remissão resolvida na Fase 3 traz a
definição do alvo embutida ("→ garbo: elegância..."), sem beco sem saída.

    uv run python src/05_export_stardict.py [--db build/lexicon.db] [--saida dist]
        [--formato Stardict|StardictMergeSyns] [--cliticas]

O bookname do .ifo é exatamente "Maducionário", o nome que o plugin do KOReader
procura nos resultados.
"""

from __future__ import annotations

import argparse
import html
import importlib.util
import re
import sqlite3
import sys
import time
from collections import defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

from fontes import MORPHOBR, chave

RAIZ = Path(__file__).resolve().parents[1]
DB = RAIZ / "build" / "lexicon.db"
DIST = RAIZ / "dist"
NOME = "Maducionário"
ARQUIVO = "maducionario"
FORMATOS = ("Stardict", "StardictMergeSyns")
ORDEM_ORIGEM = {"glossario": 0, "wikcionario": 1, "dicaberto": 2}
MAX_SINONIMOS = 8
MAX_ETIMOLOGIA = 220
WIKILINK = re.compile(r"\[\[([^\]|:]+)(?::\d+)?(?:\|([^\]]*))?\]\]")


def _carregar(nome: str):
    spec = importlib.util.spec_from_file_location(
        nome, Path(__file__).parent / f"{nome}.py"
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def texto(t: str) -> str:
    """Texto de fonte pronto para HTML: sem marcação de wiki, escapado."""
    t = WIKILINK.sub(lambda m: m.group(2) or m.group(1), t)
    t = re.sub(r"[ \t]+", " ", t).strip()
    linhas = [l.strip().lstrip("#*: ").strip() for l in t.split("\n")]
    return "<br>".join(html.escape(l, quote=False) for l in linhas if l)


def comparavel(t: str) -> str:
    return re.sub(r"\W+", " ", chave(WIKILINK.sub(r"\1", t))).strip()


@dataclass
class Acep:
    origem: str
    ordem: int
    classe: str
    rotulos: str
    definicao: str
    exemplo: str | None
    alvo: str | None = None
    expandida: str | None = None


@dataclass
class Verbete:
    lema_id: int
    grafia: str
    chave: str = ""
    acepcoes: list[Acep] = field(default_factory=list)
    sinonimos: list[str] = field(default_factory=list)
    etimologia: str | None = None


def html_verbete(v: Verbete) -> str:
    """HTML curto: classe em itálico, acepções numeradas, sinônimos e etimologia."""
    vistas: set[str] = set()
    grupos: dict[str, list[Acep]] = {}
    for a in sorted(v.acepcoes, key=lambda a: (ORDEM_ORIGEM.get(a.origem, 9), a.ordem)):
        k = comparavel(a.definicao)
        if not k or k in vistas:
            continue
        vistas.add(k)
        grupos.setdefault(a.classe.strip(), []).append(a)
    partes = []
    for classe, acs in grupos.items():
        if classe:
            partes.append(f"<p><i>{texto(classe)}</i></p>")
        itens = []
        for a in acs:
            li = ""
            if a.rotulos:
                li += f"<small>({texto(a.rotulos)})</small> "
            li += texto(a.definicao)
            if a.expandida:
                li += f"<br>→ <b>{texto(a.alvo or '')}</b>: {texto(a.expandida)}"
            if a.exemplo:
                li += f"<br><i>{texto(a.exemplo)}</i>"
            itens.append(f"<li>{li}</li>")
        partes.append("<ol>" + "".join(itens) + "</ol>")
    if v.sinonimos:
        sins = ", ".join(texto(s) for s in v.sinonimos[:MAX_SINONIMOS])
        partes.append(f"<p><i>Sinônimos:</i> {sins}</p>")
    if v.etimologia:
        e = v.etimologia.strip().lstrip(":").strip()
        if len(e) > MAX_ETIMOLOGIA:
            e = e[: MAX_ETIMOLOGIA - 1].rsplit(" ", 1)[0] + "…"
        partes.append(f"<p><small><i>Etimologia:</i> {texto(e)}</small></p>")
    return "".join(partes)


def ler_verbetes(con: sqlite3.Connection) -> dict[int, Verbete]:
    vs = {
        lid: Verbete(lid, g, chave=k)
        for lid, k, g in con.execute("SELECT id, chave, grafia FROM lema")
    }
    tem_rem = con.execute(
        "SELECT 1 FROM sqlite_master WHERE name = 'remissao'"
    ).fetchone()
    sql = (
        "SELECT a.lema_id, a.origem, a.ordem, a.classe, a.rotulos, a.definicao, a.exemplo"
        + (
            ", r.alvo, r.definicao_expandida FROM acepcao a LEFT JOIN remissao r"
            " ON r.acepcao_id = a.id"
            if tem_rem
            else ", NULL, NULL FROM acepcao a"
        )
        + " ORDER BY a.lema_id, a.id"
    )
    for lid, *campos in con.execute(sql):
        vs[lid].acepcoes.append(Acep(*campos))
    for lid, s in con.execute(
        "SELECT lema_id, sinonimo FROM sinonimo ORDER BY lema_id, origem = 'own', rowid"
    ):
        if s not in vs[lid].sinonimos:
            vs[lid].sinonimos.append(s)
    for lid, t in con.execute(
        "SELECT lema_id, texto FROM etimologia ORDER BY lema_id,"
        " CASE origem WHEN 'glossario' THEN 0 WHEN 'wikcionario' THEN 1 ELSE 2 END, rowid"
    ):
        if vs[lid].etimologia is None:
            vs[lid].etimologia = t
    return vs


def chaves_de_busca(
    con: sqlite3.Connection, cliticas: Iterable[tuple[str, int]] = ()
) -> dict[int, list[str]]:
    """Formas extras de cada lema: variantes, tabela `forma` e clíticos."""
    extras: dict[int, list[str]] = defaultdict(list)
    fontes: list[Iterable[tuple[str, int]]] = [
        con.execute("SELECT variante, lema_id FROM variante")
    ]
    if con.execute("SELECT 1 FROM sqlite_master WHERE name = 'forma'").fetchone():
        fontes.append(con.execute("SELECT forma, lema_id FROM forma"))
    fontes.append(cliticas)
    for fonte in fontes:
        for f, lid in fonte:
            extras[lid].append(f)
    return extras


def entradas(
    db: Path, cliticas: bool = False, morphobr: Path = MORPHOBR
) -> Iterator[tuple[list[str], str]]:
    """(chaves de busca, HTML) por lema com pelo menos uma acepção."""
    con = sqlite3.connect(db)
    vs = ler_verbetes(con)
    cl: Iterable[tuple[str, int]] = ()
    if cliticas:
        flex = _carregar("04_build_inflections")
        cl = flex.formas_cliticas(
            dict(con.execute("SELECT chave, id FROM lema")), morphobr
        )
    extras = chaves_de_busca(con, cl)
    con.close()
    for lid, v in vs.items():
        if not v.acepcoes:
            continue
        # Entrudo, Juazeiro: a chave em minúsculas também, para não depender da
        # tolerância à caixa do leitor.
        palavras = list(dict.fromkeys([v.grafia, v.chave or v.grafia]))
        vistas = set(palavras)
        for f in extras.get(lid, ()):
            if f not in vistas:
                vistas.add(f)
                palavras.append(f)
        # O byte nulo separa os campos do .idx e do .syn: um só corrompe o índice.
        palavras = list(dict.fromkeys(p.replace("\0", "") for p in palavras))
        yield palavras, html_verbete(v)


def exportar(
    db: Path,
    saida: Path,
    formato: str = "Stardict",
    cliticas: bool = False,
    morphobr: Path = MORPHOBR,
) -> dict:
    from pyglossary.glossary_v2 import Glossary

    if not getattr(exportar, "_init", False):
        Glossary.init()
        exportar._init = True
    t0 = time.perf_counter()
    glos = Glossary()
    glos.setInfo("name", NOME)
    glos.setInfo(
        "description",
        "Dicionário literário de português para o KOReader:"
        " Wikcionário, Dicionário Aberto, MorphoBr e glossário próprio."
        " Licença CC BY-SA 4.0; créditos em https://github.com/thinkmadu/maducionario",
    )
    n_ent = n_chaves = 0
    for palavras, defi in entradas(db, cliticas, morphobr):
        glos.addEntry(glos.newEntry(palavras, defi, defiFormat="h"))
        n_ent += 1
        n_chaves += len(palavras)
    saida.mkdir(parents=True, exist_ok=True)
    for velho in saida.glob(f"{ARQUIVO}.*"):
        velho.unlink()
    glos.write(
        str(saida / f"{ARQUIVO}.ifo"),
        formatName=formato,
        dictzip=True,
        sametypesequence="h",
    )
    arquivos = {p.name: p.stat().st_size for p in sorted(saida.glob(f"{ARQUIVO}.*"))}
    return {
        "formato": formato,
        "cliticas": cliticas,
        "verbetes": n_ent,
        "chaves": n_chaves,
        "arquivos": arquivos,
        "bytes": sum(arquivos.values()),
        "segundos": round(time.perf_counter() - t0, 1),
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--db", type=Path, default=DB)
    ap.add_argument("--saida", type=Path, default=DIST / ARQUIVO)
    ap.add_argument("--formato", choices=FORMATOS, default="Stardict")
    ap.add_argument(
        "--cliticas", action="store_true", help="incluir formas com clítico"
    )
    ap.add_argument("--morphobr", type=Path, default=MORPHOBR)
    a = ap.parse_args()
    if not a.db.exists():
        raise SystemExit(f"{a.db} não existe; rode src/02_ingest_and_merge.py")
    print(exportar(a.db, a.saida, a.formato, a.cliticas, a.morphobr))


if __name__ == "__main__":
    main()
