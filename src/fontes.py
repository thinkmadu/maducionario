"""Leitores em streaming das fontes de data/raw/, comuns às fases do Maducionário.

Nenhum leitor descompacta no disco: gzip, xz e tar.xz são lidos direto do
arquivo comprimido. Usado por 01_audit_sources.py e 02_ingest_and_merge.py.
"""

from __future__ import annotations

import gzip
import json
import lzma
import re
import sys
import tarfile
import time
import unicodedata
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from lxml import etree as LET

RAIZ = Path(__file__).resolve().parent.parent
RAW = RAIZ / "data" / "raw"
BUILD = RAIZ / "build"

KAIKKI = RAW / "wikcionario" / "raw-wiktextract-data.jsonl.gz"
DICABERTO = RAW / "dicionario-aberto" / "data-20151213.sql.xz"
MORPHOBR = RAW / "morphobr" / "morphobr.tsv.gz"
OWN = RAW / "openwordnet-pt" / "own-pt-2026.04.07.tar.xz"
FONTES = (KAIKKI, DICABERTO, MORPHOBR, OWN)


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", file=sys.stderr, flush=True)


def exigir_fontes() -> None:
    for arq in FONTES:
        if not arq.exists():
            sys.exit(f"Falta {arq.relative_to(RAIZ)}; rode src/baixar_fontes.py antes.")


# ---------------------------------------------------------------- normalização


def chave(palavra: str) -> str:
    """Chave exata do lema: NFC, minúsculas, sem espaço nas pontas."""
    return unicodedata.normalize("NFC", palavra).strip().casefold()


def chave_sem_acento(palavra: str) -> str:
    """Chave frouxa: sem diacríticos (ç vira c)."""
    nfd = unicodedata.normalize("NFD", chave(palavra))
    return "".join(c for c in nfd if unicodedata.category(c) != "Mn")


def limpar_def(texto: str) -> str:
    """Tira o itálico em sublinhado do DicAberto e normaliza espaços."""
    return re.sub(r"\s+", " ", texto.replace("_", "")).strip(" \n\t;")


# ---------------------------------------------------------------- Wikcionário (Kaikki)


class Kaikki:
    """Itera as linhas `lang_code == "pt"` do Kaikki; `linhas` conta todas as lidas."""

    def __init__(self, caminho: Path = KAIKKI) -> None:
        self.caminho = caminho
        self.linhas = 0

    def __iter__(self) -> Iterator[dict]:
        with gzip.open(self.caminho, "rt", encoding="utf-8") as f:
            for linha in f:
                self.linhas += 1
                d = json.loads(linha)
                if d.get("lang_code") == "pt":
                    yield d
                if self.linhas % 200_000 == 0:
                    log(f"  Kaikki: {self.linhas:,} linhas")


def eh_flexao(sentido: dict) -> bool:
    return bool(sentido.get("form_of")) or "form-of" in sentido.get("tags", [])


def glosa(sentido: dict) -> str:
    return " ".join(g for g in sentido.get("glosses", []) if g).strip()


# ---------------------------------------------------------------- Dicionário Aberto (dump MySQL)

TOKEN_SQL = re.compile(r"'((?:[^'\\]|\\.)*)'|(NULL)|(-?\d+(?:\.\d+)?)|(\()|(\))")
ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "0": "\0", "Z": "\x1a", "b": "\b"}
INSERT = re.compile(r"^INSERT\s+(?:IGNORE\s+)?INTO `([^`]+)`")


def desescapar(s: str) -> str:
    return re.sub(r"\\(.)", lambda m: ESCAPES.get(m.group(1), m.group(1)), s)


def linhas_insert(texto: str) -> Iterator[list]:
    """Gera as tuplas de um `INSERT ... VALUES (...),(...);` do mysqldump."""
    inicio = texto.index(" VALUES ") + 8
    linha: list | None = None
    for m in TOKEN_SQL.finditer(texto, inicio):
        s, nulo, num, abre, fecha = m.groups()
        if abre:
            linha = []
        elif fecha:
            if linha is not None:
                yield linha
            linha = None
        elif linha is not None:
            if s is not None:
                linha.append(desescapar(s))
            elif nulo:
                linha.append(None)
            else:
                linha.append(float(num) if "." in num else int(num))


def ler_tabelas_sql(caminho: Path, tabelas: set[str]) -> Iterator[tuple[str, list]]:
    with lzma.open(caminho, "rt", encoding="utf-8") as f:
        for texto in f:
            m = INSERT.match(texto)
            if m and m.group(1) in tabelas:
                for row in linhas_insert(texto):
                    yield m.group(1), row


def texto_elem(el) -> str:
    return "".join(el.itertext()) if el is not None else ""


def parse_entry(xml: str):
    """Devolve (raiz, recuperado). Tenta o parser estrito e cai no lxml com recover."""
    try:
        return ET.fromstring(xml), False
    except ET.ParseError:
        return LET.fromstring(xml.encode("utf-8"), LET.XMLParser(recover=True)), True


@dataclass
class AcepcaoDA:
    classe: str
    definicao: str
    exemplos: list[str]
    rotulos: str = ""  # textos de <usg> (Prov., Bras., Med.), separados por "; "


@dataclass
class VerbeteDA:
    word_id: int
    palavra: str
    homografo: int
    acepcoes: list[AcepcaoDA]
    etimologia: str
    recuperado: bool


class DicAberto:
    """Itera os verbetes ativos do DicAberto pela revisão `word.last_revision`.

    A tabela `revision` vem antes de `word` no dump, então as revisões ficam em
    memória (cerca de 250 mil textos XML curtos) até a tabela `word` chegar.
    """

    def __init__(self, caminho: Path = DICABERTO) -> None:
        self.caminho = caminho
        self.linhas_word = self.ativos = self.sem_revisao = self.falhas_xml = 0
        self.revisoes_ativas = 0

    def __iter__(self) -> Iterator[VerbeteDA]:
        revisoes: dict[tuple[int, int], str] = {}
        for tabela, row in ler_tabelas_sql(self.caminho, {"revision", "word"}):
            if tabela == "revision":
                rev_id, word_id, _c, _t, xml, deleted = row[:6]
                if not deleted:
                    revisoes[(word_id, rev_id)] = xml
                continue
            self.linhas_word += 1
            word_id, palavra, sense, last_rev, deleted = row[:5]
            if deleted:
                continue
            self.ativos += 1
            xml = revisoes.pop((word_id, last_rev), None)
            if xml is None:
                self.sem_revisao += 1
                continue
            try:
                raiz, rec = parse_entry(xml)
            except (LET.LxmlError, ValueError):
                self.falhas_xml += 1
                continue
            yield self._verbete(word_id, palavra, sense, raiz, rec)
        self.revisoes_ativas = len(revisoes)

    @staticmethod
    def _verbete(word_id, palavra, sense, raiz, rec) -> VerbeteDA:
        acepcoes = []
        for s in raiz.iter("sense"):
            d = limpar_def(texto_elem(s.find("def")))
            if not d:
                continue
            exemplos = [
                limpar_def(texto_elem(c)).strip("«»")
                for c in s.iter("cit")
                if c.get("type") == "example"
            ]
            acepcoes.append(
                AcepcaoDA(
                    texto_elem(s.find("gramGrp")).strip(),
                    d,
                    [e for e in exemplos if e],
                    "; ".join(
                        texto_elem(u).strip()
                        for u in s.iter("usg")
                        if texto_elem(u).strip()
                    ),
                )
            )
        etim = limpar_def(texto_elem(raiz.find("etym"))).strip("()")
        return VerbeteDA(word_id, palavra, sense, acepcoes, etim, rec)


# ---------------------------------------------------------------- MorphoBr


def ler_morphobr(caminho: Path = MORPHOBR) -> Iterator[tuple[str, str, str]]:
    """Gera (forma, lema, tags) de cada linha `forma<TAB>lema+tags`."""
    with gzip.open(caminho, "rt", encoding="utf-8") as f:
        for i, linha in enumerate(f, 1):
            forma, _, analise = linha.rstrip("\n").partition("\t")
            lema, _, tags = analise.partition("+")
            yield forma, lema, tags
            if i % 2_000_000 == 0:
                log(f"  MorphoBr: {i:,} linhas")


# ---------------------------------------------------------------- OpenWordnet-PT


@dataclass
class EntradaOWN:
    forma: str
    classe: str
    synsets: list[str]


class OpenWordnet:
    """Itera o XML WN-LMF de dentro do tar.xz, ignorando os `._*` do macOS.

    Gera EntradaOWN para cada LexicalEntry; conta synsets e definições.
    """

    def __init__(self, caminho: Path = OWN) -> None:
        self.caminho = caminho
        self.synsets = self.synsets_com_definicao = 0
        self.ignorados: list[str] = []

    def __iter__(self) -> Iterator[EntradaOWN]:
        with tarfile.open(self.caminho, "r|xz") as tar:
            for membro in tar:
                nome = Path(membro.name).name
                if nome.startswith("._"):
                    self.ignorados.append(membro.name)
                    continue
                if not (membro.isfile() and nome.endswith(".xml")):
                    continue
                for _ev, el in ET.iterparse(tar.extractfile(membro), events=("end",)):
                    if el.tag == "LexicalEntry":
                        lem = el.find("Lemma")
                        yield EntradaOWN(
                            lem.get("writtenForm"),
                            lem.get("partOfSpeech"),
                            [s.get("synset") for s in el.iter("Sense")],
                        )
                        el.clear()
                    elif el.tag == "Synset":
                        self.synsets += 1
                        if el.find("Definition") is not None:
                            self.synsets_com_definicao += 1
                        el.clear()
