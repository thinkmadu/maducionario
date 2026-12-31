"""Fase 2 do Maducionário: banco unificado build/lexicon.db (SQLite).

Funde Wikcionário (Kaikki) e Dicionário Aberto por lema normalizado, guardando a
origem de cada acepção, mais sinônimos (Wikcionário e OpenWordnet-PT),
etimologia e variantes de grafia. Nada aqui resolve remissão (Fase 3) nem
flexão (Fase 4).

Ligação de grafia antiga: uma entrada do DicAberto cuja chave não existe no
Wikcionário é ligada a um lema do Wikcionário quando alguma grafia gerada por
`grafia.candidatos_modernos` bate com exatamente um lema dele (comparando sem
acento). As acepções vão para o lema atual, com a grafia original em
`acepcao.grafia_fonte` e em `variante`.

Uso, a partir da raiz do projeto:
    uv run python src/02_ingest_and_merge.py
"""

from __future__ import annotations

import os
import re
import sqlite3
import time
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date

from fontes import (
    BUILD,
    RAIZ,
    DicAberto,
    Kaikki,
    OpenWordnet,
    chave,
    chave_sem_acento,
    eh_flexao,
    exigir_fontes,
    glosa,
    log,
)
from grafia import candidatos_modernos

DB = BUILD / "lexicon.db"
PALAVRAS = RAIZ / "data" / "palavras_literarias.tsv"
CONFERENCIA = BUILD / "conferencia_lexicon.md"

ESQUEMA = """
CREATE TABLE lema (
    id      INTEGER PRIMARY KEY,
    chave   TEXT NOT NULL UNIQUE,   -- fontes.chave(): NFC e minúsculas
    grafia  TEXT NOT NULL,          -- forma de exibição (a do Wikcionário, se houver)
    fontes  TEXT NOT NULL           -- 'wikcionario', 'dicaberto' ou 'wikcionario,dicaberto'
);
CREATE TABLE acepcao (
    id            INTEGER PRIMARY KEY,
    lema_id       INTEGER NOT NULL REFERENCES lema(id),
    origem        TEXT NOT NULL CHECK (origem IN ('wikcionario', 'dicaberto')),
    ordem         INTEGER NOT NULL,           -- ordem dentro da origem
    classe        TEXT NOT NULL,              -- pos_title do Wikcionário ou gramGrp do DicAberto
    rotulos       TEXT NOT NULL DEFAULT '',   -- regional, registro, domínio
    definicao     TEXT NOT NULL CHECK (length(trim(definicao)) > 0),
    exemplo       TEXT,
    grafia_fonte  TEXT NOT NULL,              -- como a palavra está escrita na fonte
    homografo     INTEGER                     -- word.sense do DicAberto
);
CREATE TABLE sinonimo (
    lema_id   INTEGER NOT NULL REFERENCES lema(id),
    sinonimo  TEXT NOT NULL,
    origem    TEXT NOT NULL CHECK (origem IN ('wikcionario', 'own')),
    UNIQUE (lema_id, sinonimo, origem)
);
CREATE TABLE etimologia (
    lema_id  INTEGER NOT NULL REFERENCES lema(id),
    origem   TEXT NOT NULL CHECK (origem IN ('wikcionario', 'dicaberto')),
    texto    TEXT NOT NULL,
    UNIQUE (lema_id, origem, texto)
);
CREATE TABLE variante (
    lema_id   INTEGER NOT NULL REFERENCES lema(id),
    variante  TEXT NOT NULL,
    tipo      TEXT NOT NULL,   -- grafia_1913, pre_acordo, forma_alternativa
    origem    TEXT NOT NULL,   -- de onde veio a ligação
    UNIQUE (lema_id, variante)
);
CREATE TABLE meta (chave TEXT PRIMARY KEY, valor TEXT NOT NULL);
CREATE INDEX acepcao_lema ON acepcao(lema_id);
CREATE INDEX sinonimo_lema ON sinonimo(lema_id);
CREATE INDEX variante_forma ON variante(variante);
"""

# Entrada do Wikcionário que é grafia alternativa de outra, e não flexão.
ALTERNATIVA = re.compile(
    r"^(forma|grafia|ortografia|escrita) (antiga|arcaica|obsoleta|alternativa|anterior|usada|utilizada|portuguesa|brasileira)"
    r"|^variante|^antiga (grafia|forma)",
    re.IGNORECASE,
)
PRE_ACORDO = "Anterior ao AO 1990"


@dataclass
class Acep:
    origem: str
    classe: str
    rotulos: str
    definicao: str
    exemplo: str | None
    grafia_fonte: str
    homografo: int | None = None


@dataclass
class Lema:
    grafia: str
    fontes: set[str] = field(default_factory=set)
    acepcoes: list[Acep] = field(default_factory=list)
    sinonimos: dict[tuple[str, str], None] = field(
        default_factory=dict
    )  # ordenado e sem repetição
    etimologias: dict[tuple[str, str], None] = field(default_factory=dict)
    variantes: dict[str, tuple[str, str]] = field(default_factory=dict)


def rotulos_wik(s: dict) -> str:
    vistos = dict.fromkeys(t for t in s.get("raw_tags", []) + s.get("topics", []) if t)
    return "; ".join(vistos)


def ler_wikcionario(lex: dict[str, Lema]) -> list[tuple[str, str, str]]:
    """Carrega os lemas do Wikcionário. Devolve as ligações de variante pendentes
    (variante, chave do lema alvo, tipo), resolvidas depois que todos os lemas existem."""
    log("Wikcionário: lendo")
    pendentes: list[tuple[str, str, str]] = []
    for d in Kaikki():
        palavra = d["word"]
        k = chave(palavra)
        classe = d.get("pos_title") or d.get("pos", "")
        glosas = []
        for s in d.get("senses", []):
            if eh_flexao(s):
                gl = glosa(s)
                if ALTERNATIVA.match(gl):
                    for fo in s.get("form_of", []):
                        pendentes.append(
                            (palavra, chave(fo["word"]), "forma_alternativa")
                        )
                continue
            gl = glosa(s)
            if not gl:
                continue
            ex = next((e["text"] for e in s.get("examples", []) if e.get("text")), None)
            glosas.append(Acep("wikcionario", classe, rotulos_wik(s), gl, ex, palavra))
        sinonimos = list(d.get("synonyms", [])) + [
            x for s in d.get("senses", []) for x in s.get("synonyms", [])
        ]
        if glosas:
            lema = lex.setdefault(k, Lema(palavra))
            lema.fontes.add("wikcionario")
            lema.acepcoes.extend(glosas)
            for et in d.get("etymology_texts", []):
                if et.strip():
                    lema.etimologias[("wikcionario", et.strip())] = None
        for sin in sinonimos:
            w = (sin.get("word") or "").strip()
            if not w or chave(w) == k:
                continue
            if PRE_ACORDO in sin.get("raw_tags", []):
                pendentes.append((w, k, "pre_acordo"))
            elif glosas:
                lex[k].sinonimos[(w, "wikcionario")] = None
    log(f"  {len(lex):,} lemas")
    return pendentes


def ler_dicaberto(lex: dict[str, Lema]) -> dict[str, int]:
    log("Dicionário Aberto: lendo")
    verbetes = list(DicAberto())
    chaves_wik = set(lex)
    por_sem_acento: dict[str, set[str]] = defaultdict(set)
    for k in chaves_wik:
        por_sem_acento[chave_sem_acento(k)].add(k)

    conta = {
        "verbetes": len(verbetes),
        "sem_acepcao": 0,
        "ligados_grafia": 0,
        "ambiguos_grafia": 0,
    }
    for v in verbetes:
        if not v.acepcoes:
            conta["sem_acepcao"] += 1
            continue
        k = chave(v.palavra)
        alvo = k
        if k not in chaves_wik:
            achados = set()
            for c in candidatos_modernos(k):
                achados |= por_sem_acento.get(chave_sem_acento(c), set())
            if len(achados) == 1:
                alvo = achados.pop()
                conta["ligados_grafia"] += 1
            elif len(achados) > 1:
                conta["ambiguos_grafia"] += 1
        lema = lex.setdefault(alvo, Lema(v.palavra))
        lema.fontes.add("dicaberto")
        for a in v.acepcoes:
            lema.acepcoes.append(
                Acep(
                    "dicaberto",
                    a.classe,
                    a.rotulos,
                    a.definicao,
                    a.exemplos[0] if a.exemplos else None,
                    v.palavra,
                    v.homografo,
                )
            )
        if v.etimologia:
            lema.etimologias[("dicaberto", v.etimologia)] = None
        if alvo != k:
            lema.variantes.setdefault(v.palavra, ("grafia_1913", "regra+dicaberto"))
    log(f"  {conta}")
    return conta


def ligar_variantes(lex: dict[str, Lema], pendentes: list[tuple[str, str, str]]) -> int:
    ligadas = 0
    for variante, alvo, tipo in pendentes:
        if (
            alvo in lex
            and chave(variante) != alvo
            and variante not in lex[alvo].variantes
        ):
            lex[alvo].variantes[variante] = (tipo, "wikcionario")
            ligadas += 1
    return ligadas


def ler_own(lex: dict[str, Lema]) -> int:
    log("OpenWordnet-PT: lendo")
    membros: dict[str, list[str]] = defaultdict(list)
    synsets_de: dict[str, list[str]] = defaultdict(list)
    for e in OpenWordnet():
        for s in e.synsets:
            membros[s].append(e.forma)
        synsets_de[chave(e.forma)].extend(e.synsets)
    n = 0
    for k, lema in lex.items():
        for s in synsets_de.get(k, []):
            for forma in membros[s]:
                if chave(forma) != k and (forma, "own") not in lema.sinonimos:
                    lema.sinonimos[(forma, "own")] = None
                    n += 1
    return n


def gravar(lex: dict[str, Lema], meta: dict[str, str]) -> None:
    tmp = DB.with_suffix(".db.tmp")
    if tmp.exists():
        tmp.unlink()
    con = sqlite3.connect(tmp)
    con.executescript(ESQUEMA)
    with con:
        for i, k in enumerate(sorted(lex), 1):
            lema = lex[k]
            fontes = ",".join(
                f for f in ("wikcionario", "dicaberto") if f in lema.fontes
            )
            con.execute(
                "INSERT INTO lema VALUES (?,?,?,?)", (i, k, lema.grafia, fontes)
            )
            ordem = defaultdict(int)
            linhas = []
            for a in lema.acepcoes:
                ordem[a.origem] += 1
                linhas.append(
                    (
                        i,
                        a.origem,
                        ordem[a.origem],
                        a.classe,
                        a.rotulos,
                        a.definicao,
                        a.exemplo,
                        a.grafia_fonte,
                        a.homografo,
                    )
                )
            con.executemany(
                "INSERT INTO acepcao (lema_id, origem, ordem, classe, rotulos, definicao, exemplo, grafia_fonte, homografo) "
                "VALUES (?,?,?,?,?,?,?,?,?)",
                linhas,
            )
            con.executemany(
                "INSERT INTO sinonimo VALUES (?,?,?)",
                [(i, s, o) for s, o in lema.sinonimos],
            )
            con.executemany(
                "INSERT INTO etimologia VALUES (?,?,?)",
                [(i, o, t) for o, t in lema.etimologias],
            )
            con.executemany(
                "INSERT OR IGNORE INTO variante VALUES (?,?,?,?)",
                [(i, v, t, o) for v, (t, o) in lema.variantes.items()],
            )
        con.executemany("INSERT INTO meta VALUES (?,?)", sorted(meta.items()))
    vazios = con.execute(
        "SELECT count(*) FROM lema WHERE id NOT IN (SELECT lema_id FROM acepcao)"
    ).fetchone()[0]
    con.close()
    if vazios:
        raise SystemExit(f"{vazios} lemas sem acepção; banco não publicado ({tmp})")
    os.replace(tmp, DB)


def main() -> None:
    exigir_fontes()
    BUILD.mkdir(exist_ok=True)
    t0 = time.time()
    lex: dict[str, Lema] = {}
    pendentes = ler_wikcionario(lex)
    lemas_wik = len(lex)
    conta_da = ler_dicaberto(lex)
    variantes_wik = ligar_variantes(lex, pendentes)
    sinonimos_own = ler_own(lex)

    meta = {
        "gerado_em": date.today().isoformat(),
        "lemas": str(len(lex)),
        "lemas_wikcionario": str(lemas_wik),
        "lemas_so_dicaberto": str(len(lex) - lemas_wik),
        "dicaberto_ligados_por_grafia": str(conta_da["ligados_grafia"]),
        "dicaberto_ambiguos_grafia": str(conta_da["ambiguos_grafia"]),
        "dicaberto_sem_acepcao": str(conta_da["sem_acepcao"]),
        "variantes_wikcionario": str(variantes_wik),
        "sinonimos_own": str(sinonimos_own),
    }
    log("Gravando build/lexicon.db")
    gravar(lex, meta)
    escrever_conferencia()
    log(f"Pronto em {time.time() - t0:.0f} s: {len(lex):,} lemas")


def ler_palavras_literarias() -> list[dict]:
    linhas = PALAVRAS.read_text(encoding="utf-8").splitlines()
    cab = linhas[0].split("\t")
    return [dict(zip(cab, l.split("\t"))) for l in linhas[1:] if l.strip()]


def escrever_conferencia() -> None:
    """Relatório para leitura humana das palavras de data/palavras_literarias.tsv."""
    con = sqlite3.connect(DB)
    meta = dict(con.execute("SELECT chave, valor FROM meta"))
    L = [
        "# Conferência do banco unificado (Fase 2)",
        "",
        f"Gerado por `src/02_ingest_and_merge.py` em {date.today().strftime('%d/%m/%Y')} a partir de `build/lexicon.db` "
        f"({int(meta['lemas']):,} lemas).".replace(",", "."),
        "",
    ]
    for p in ler_palavras_literarias():
        L += [f"## {p['palavra']}", "", f"_{p['nota']}_", ""]
        row = con.execute(
            "SELECT id, grafia, fontes FROM lema WHERE chave = ?",
            (chave(p["palavra"]),),
        ).fetchone()
        if not row:
            L += ["**Ausente do banco.**", ""]
            continue
        lid, grafia_, fontes = row
        L.append(f"Lema **{grafia_}**, fontes: {fontes}.")
        L.append("")
        for origem, classe, rot, d, ex, gf in con.execute(
            "SELECT origem, classe, rotulos, definicao, exemplo, grafia_fonte FROM acepcao WHERE lema_id = ? ORDER BY origem DESC, ordem",
            (lid,),
        ):
            extra = (f" [{rot}]" if rot else "") + (
                f" (na fonte: {gf})" if chave(gf) != chave(grafia_) else ""
            )
            L.append(
                f"- {origem}, {classe}{extra}: {d}" + (f" Ex.: {ex}" if ex else "")
            )
        for rotulo, sql in (
            (
                "Sinônimos",
                "SELECT origem || ': ' || group_concat(sinonimo, ', ') FROM sinonimo WHERE lema_id = ? GROUP BY origem",
            ),
            (
                "Etimologia",
                "SELECT origem || ': ' || texto FROM etimologia WHERE lema_id = ?",
            ),
            (
                "Variantes",
                "SELECT variante || ' (' || tipo || ')' FROM variante WHERE lema_id = ?",
            ),
        ):
            vals = [r[0] for r in con.execute(sql, (lid,))]
            if vals:
                L.append(f"- {rotulo}: " + " · ".join(vals))
        L.append("")
    con.close()
    CONFERENCIA.write_text("\n".join(L), encoding="utf-8")


if __name__ == "__main__":
    main()
