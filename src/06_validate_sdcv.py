"""Fase 6: valida o StarDict gerado contra o corpus literário e as palavras do Kindle.

Acerto útil: a consulta devolve o verbete do lema esperado e esse verbete tem pelo
menos uma acepção que não é remissão sem saída. Palavra vinda do Kindle
(`data/test_corpus.txt`) não tem lema esperado: conta como útil se algum verbete
volta com acepção útil.

A busca usa `src/stardict.py` (busca exata no .idx e no .syn, como o sdcv faz
antes da aproximada). Se o `sdcv` estiver instalado, mede também o tempo dele por
consulta; o tempo no Kindle só se confere no aparelho.

    uv run python src/06_validate_sdcv.py [--ifo dist/maducionario/maducionario.ifo ...]
"""

from __future__ import annotations

import argparse
import csv
import html
import importlib.util
import re
import shutil
import statistics
import subprocess
import sys
import time
from datetime import date
from pathlib import Path

from fontes import chave
from stardict import LeitorStarDict

RAIZ = Path(__file__).resolve().parents[1]
IFO = RAIZ / "dist" / "maducionario" / "maducionario.ifo"
CORPUS = RAIZ / "data" / "corpus_literario.tsv"
KINDLE = RAIZ / "data" / "test_corpus.txt"
RELATORIO = RAIZ / "build" / "relatorio_validacao.md"
META = 0.95
LI = re.compile(r"<li>(.*?)</li>", re.DOTALL)
TAG = re.compile(r"<[^>]+>")


def _detectar():
    spec = importlib.util.spec_from_file_location(
        "rem03", Path(__file__).parent / "03_resolve_remissoes.py"
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod.detectar


detectar = _detectar()


def util(html: str) -> bool:
    """Tem acepção que não é remissão sem definição embutida."""
    for li in LI.findall(html):
        if "→" in li:
            return True
        if detectar(TAG.sub("", li.split("<br>")[0])) is None:
            return True
    return False


def ler_corpus(corpus: Path, kindle: Path) -> list[tuple[str, str, str]]:
    itens: list[tuple[str, str, str]] = []
    if corpus.exists():
        with corpus.open(encoding="utf-8") as f:
            itens += [
                (r["palavra"], r["lema"], r["tipo"])
                for r in csv.DictReader(f, delimiter="\t")
            ]
    vistos = {p for p, _, _ in itens}
    if kindle.exists():
        for p in kindle.read_text(encoding="utf-8").split("\n"):
            if p.strip() and p.strip() not in vistos:
                vistos.add(p.strip())
                itens.append((p.strip(), "", "Kindle"))
    return itens


def avaliar(leitor: LeitorStarDict, palavra: str, lema: str) -> str:
    vs = leitor.verbetes(palavra) or leitor.verbetes(palavra.lower())
    if not vs:
        return "ausente"
    if lema:
        # Verbete do lema esperado (comparado pelo conteúdo, porque no
        # StardictMergeSyns a cabeça é a forma buscada), verbete próprio da forma
        # buscada (vôo, económico) ou remissão expandida para o lema esperado.
        do_lema_html = {h for c, h in leitor.verbetes(lema) if chave(c) == chave(lema)}
        seta = f"→ <b>{html.escape(lema, quote=False)}</b>"
        do_lema = [
            h
            for c, h in vs
            if h in do_lema_html or chave(c) == chave(palavra) or seta in h.lower()
        ]
        if not do_lema:
            return "outro lema"
        return "útil" if any(util(h) for h in do_lema) else "só remissão"
    return "útil" if any(util(h) for _, h in vs) else "só remissão"


def medir(leitor: LeitorStarDict, palavras: list[str], voltas: int = 5) -> dict:
    tempos = []
    for _ in range(voltas):
        for p in palavras:
            t = time.perf_counter()
            leitor.verbetes(p)
            tempos.append((time.perf_counter() - t) * 1000)
    tempos.sort()
    return {
        "media_ms": statistics.mean(tempos),
        "p95_ms": tempos[int(0.95 * (len(tempos) - 1))],
    }


def medir_sdcv(ifo: Path, palavras: list[str]) -> dict | None:
    sdcv = shutil.which("sdcv")
    if not sdcv:
        return None
    tempos = []
    for p in palavras:
        t = time.perf_counter()
        subprocess.run(
            [
                sdcv,
                "--non-interactive",
                "--json-output",
                "--utf8-input",
                "--utf8-output",
                "--data-dir",
                str(ifo.parent),
                "--",
                p,
            ],
            capture_output=True,
            check=False,
        )
        tempos.append((time.perf_counter() - t) * 1000)
    tempos.sort()
    return {
        "media_ms": statistics.mean(tempos),
        "p95_ms": tempos[int(0.95 * (len(tempos) - 1))],
    }


def validar(
    ifos: list[Path],
    corpus: Path = CORPUS,
    kindle: Path = KINDLE,
    relatorio: Path | None = RELATORIO,
    voltas: int = 5,
) -> list[dict]:
    itens = ler_corpus(corpus, kindle)
    resultados = []
    for ifo in ifos:
        t = time.perf_counter()
        leitor = LeitorStarDict(ifo)
        carga = time.perf_counter() - t
        casos = [(p, l, tp, avaliar(leitor, p, l)) for p, l, tp in itens]
        uteis = sum(1 for *_, r in casos if r == "útil")
        arquivos = {
            p.name: p.stat().st_size for p in sorted(ifo.parent.glob(ifo.stem + ".*"))
        }
        resultados.append(
            {
                "ifo": ifo,
                "bookname": leitor.info.get("bookname"),
                "chaves": leitor.palavras(),
                "bytes": sum(arquivos.values()),
                "arquivos": arquivos,
                "carga_s": carga,
                "consulta": medir(leitor, [p for p, *_ in itens], voltas),
                "sdcv": medir_sdcv(ifo, [p for p, *_ in itens]),
                "total": len(casos),
                "uteis": uteis,
                "taxa": uteis / len(casos) if casos else 0.0,
                "falhas": [c for c in casos if c[3] != "útil"],
            }
        )
    texto = montar_relatorio(resultados)
    print(texto)
    if relatorio:
        relatorio.write_text(texto, encoding="utf-8")
    return resultados


def n(x: float, casas: int = 0) -> str:
    s = f"{x:,.{casas}f}"
    return s.replace(",", "_").replace(".", ",").replace("_", ".")


def montar_relatorio(rs: list[dict]) -> str:
    l = [
        "# Relatório de validação (Fase 6)",
        "",
        (
            f"Gerado em {date.today():%d/%m/%Y} por `src/06_validate_sdcv.py`. Corpus: lista curada de"
            " `data/corpus_literario.tsv` (palavras escolhidas à mão, não extraídas automaticamente"
            " de livros) mais o que veio do Kindle em `data/test_corpus.txt`."
        ),
        "",
        "| Pacote | Chaves | Tamanho | Carga (leitor Python) | Consulta média / p95 | sdcv média / p95 | Acerto útil |",
        "|---|---|---|---|---|---|---|",
    ]
    for r in rs:
        s = r["sdcv"]
        sd = f"{n(s['media_ms'], 1)} / {n(s['p95_ms'], 1)} ms" if s else "sdcv ausente"
        c = r["consulta"]
        l.append(
            f"| `{r['ifo'].parent.name}` | {n(r['chaves'])} | {n(r['bytes'] / 1e6, 1)} MB"
            f" | {n(r['carga_s'], 1)} s | {n(c['media_ms'], 3)} / {n(c['p95_ms'], 3)} ms | {sd}"
            f" | {r['uteis']}/{r['total']} ({n(100 * r['taxa'], 1)}%) |"
        )
    l += ["", f"Meta: pelo menos {n(100 * META)}% de acerto útil.", ""]
    principal = rs[0]
    l += [f"## Falhas em `{principal['ifo'].parent.name}`", ""]
    if principal["falhas"]:
        l += ["| Palavra | Lema esperado | Tipo | Resultado |", "|---|---|---|---|"]
        l += [
            f"| {p} | {lm or '(Kindle)'} | {tp} | {res} |"
            for p, lm, tp, res in principal["falhas"]
        ]
    else:
        l.append("Nenhuma.")
    l += [
        "",
        (
            "O tempo de consulta vem de um leitor em Python com o índice inteiro na memória;"
            " serve para comparar pacotes entre si, não para prever o tempo do KOReader no Kindle."
        ),
        "",
    ]
    return "\n".join(l)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument(
        "--ifo",
        type=Path,
        action="append",
        help="pode repetir; o primeiro é o principal",
    )
    ap.add_argument("--corpus", type=Path, default=CORPUS)
    ap.add_argument("--kindle", type=Path, default=KINDLE)
    ap.add_argument("--relatorio", type=Path, default=RELATORIO)
    ap.add_argument("--voltas", type=int, default=5)
    a = ap.parse_args()
    ifos = a.ifo or [IFO]
    for ifo in ifos:
        if not ifo.exists():
            raise SystemExit(f"{ifo} não existe; rode src/05_export_stardict.py")
    rs = validar(ifos, a.corpus, a.kindle, a.relatorio, a.voltas)
    if rs[0]["taxa"] < META:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
