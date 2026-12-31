"""Importa as palavras salvas no Kindle (pendentes.tsv do plugin) para o pipeline.

Segue o ciclo de docs/como-funciona.md: ignora linhas já importadas (chave quando +
consulta), normaliza a consulta, classifica cada palavra em um de quatro casos,
agrupa a mesma consulta salva mais de uma vez e manda cada caso ao seu destino,
sem nunca repetir palavra num destino e sem apagar nada do Kindle.

| Caso | Destino em --dados |
|---|---|
| flexão não resolvida | casos_flexao.tsv (Fase 4) |
| verbete fraco | fila_enriquecimento.tsv |
| ausente das fontes | rascunho em custom_glossary.yaml |
| já resolvida | só o corpus |

Toda palavra importada entra em test_corpus.txt; o relatório vai para
build/relatorio_pendentes.md.

    uv run python src/00_import_pendentes.py [--tsv CAMINHO] [--db build/lexicon.db] [--dados data]
"""

from __future__ import annotations

import argparse
import getpass
import glob
import importlib.util
import re
import sqlite3
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import yaml

import glossario
from fontes import chave, chave_sem_acento
from grafia import candidatos_modernos

RAIZ = Path(__file__).resolve().parents[1]
DB = RAIZ / "build" / "lexicon.db"
DADOS = RAIZ / "data"
RELATORIO = RAIZ / "build" / "relatorio_pendentes.md"
COLUNAS = [
    "quando",
    "consulta",
    "lema_popup",
    "motivo",
    "livro",
    "antes",
    "depois",
    "nota",
]

FLEXAO, FRACO, AUSENTE, RESOLVIDA = (
    "flexão não resolvida",
    "verbete fraco",
    "ausente das fontes",
    "já resolvida",
)
CASOS = (FLEXAO, FRACO, AUSENTE, RESOLVIDA)

CLITICOS = {
    "me",
    "te",
    "se",
    "lhe",
    "lhes",
    "nos",
    "vos",
    "o",
    "a",
    "os",
    "as",
    "lo",
    "la",
    "los",
    "las",
    "no",
    "na",
    "nas",
    "mo",
    "ma",
    "to",
    "ta",
    "lho",
    "lha",
}
# fê-lo → fez, amá-lo → amar, vendê-lo → vender, pô-lo → pôr, parti-lo → partir
INFINITIVO = {
    "á": ["ar"],
    "ê": ["er", "ez"],
    "ô": ["or", "ôr"],
    "i": ["ir"],
    "í": ["ir"],
}
# radical do futuro e do condicional irregulares: dir-se-ia, far-se-á, trar-lhe-ei
# formas irregulares frequentes antes de ênclise: fê-lo (fez), di-lo (diz), trá-lo (traz)
VERBO_IRREGULAR = {
    "fez": "fazer",
    "fiz": "fazer",
    "diz": "dizer",
    "traz": "trazer",
    "quis": "querer",
    "pôs": "pôr",
    "pus": "pôr",
}
FUTURO_IRREGULAR = {"dir": "dizer", "far": "fazer", "trar": "trazer"}
# (sufixo da forma, troca) para chegar a um lema: plural, feminino, superlativo, verbo
SUFIXOS = [
    ("ões", "ão"),
    ("ães", "ão"),
    ("ãos", "ão"),
    ("ais", "al"),
    ("éis", "el"),
    ("eis", "el"),
    ("óis", "ol"),
    ("uis", "ul"),
    ("is", "il"),
    ("ns", "m"),
    ("es", ""),
    ("s", ""),
    ("íssimos", "o"),
    ("íssimas", "o"),
    ("íssimo", "o"),
    ("íssima", "o"),
    ("a", "o"),
    ("as", "o"),
    ("ona", "ão"),
    ("inho", "o"),
    ("inha", "a"),
]
TERMINACOES_VERBO = [
    "ávamos",
    "íamos",
    "ássemos",
    "êssemos",
    "íssemos",
    "aríamos",
    "eríamos",
    "iríamos",
    "aram",
    "eram",
    "iram",
    "avam",
    "iam",
    "ando",
    "endo",
    "indo",
    "ado",
    "ada",
    "ados",
    "adas",
    "ido",
    "ida",
    "idos",
    "idas",
    "ava",
    "avas",
    "aste",
    "este",
    "iste",
    "ou",
    "eu",
    "iu",
    "ei",
    "ia",
    "ias",
    "ará",
    "erá",
    "irá",
    "aria",
    "eria",
    "iria",
    "asse",
    "esse",
    "isse",
    "ar",
    "er",
    "ir",
    "a",
    "e",
    "o",
    "as",
    "es",
    "am",
    "em",
    "amos",
    "emos",
    "imos",
]


def carregar_modulo(nome: str):
    spec = importlib.util.spec_from_file_location(
        nome.replace(".", "_"), Path(__file__).with_name(f"{nome}.py")
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


remissoes = carregar_modulo("03_resolve_remissoes")


# ---------------------------------------------------------------- leitura


def ler_tsv(caminho: Path) -> list[dict]:
    # split("\n"), e não splitlines(): este também quebra em U+2028, que pode vir do livro.
    linhas = caminho.read_text(encoding="utf-8").split("\n")
    if linhas and linhas[0].startswith("quando\tconsulta"):
        linhas = linhas[1:]
    saida = []
    for l in linhas:
        if not l.strip():
            continue
        campos = (l.split("\t") + [""] * len(COLUNAS))[: len(COLUNAS)]
        d = dict(zip(COLUNAS, (c.strip() for c in campos)))
        if d["consulta"]:
            saida.append(d)
    return saida


def achar_tsv(dados: Path) -> Path:
    usuario = getpass.getuser()
    for p in sorted(
        glob.glob(f"/media/{usuario}/*/koreader/maducionario/pendentes.tsv")
    ):
        return Path(p)
    copia = dados / "kindle" / "pendentes.tsv"
    if copia.exists():
        return copia
    raise SystemExit(
        "Não achei pendentes.tsv: o Kindle não está montado em /media/"
        f"{usuario}/ nem há cópia em {copia}.\n"
        "Saia do KOReader (só então o Kindle aparece como disco USB), conecte o cabo"
        " e rode de novo, ou passe --tsv CAMINHO."
    )


def ler_importados(caminho: Path) -> set[tuple[str, str]]:
    if not caminho.exists():
        return set()
    saida = set()
    for l in caminho.read_text(encoding="utf-8").split("\n")[1:]:
        partes = l.split("\t")
        if len(partes) >= 2:
            saida.add((partes[0], partes[1]))
    return saida


def acrescentar(caminho: Path, linhas: list[str], cabecalho: str | None = None) -> None:
    if not linhas:
        return
    novo = not caminho.exists() or caminho.stat().st_size == 0
    caminho.parent.mkdir(parents=True, exist_ok=True)
    with open(caminho, "a", encoding="utf-8") as f:
        if novo and cabecalho:
            f.write(cabecalho + "\n")
        f.writelines(l + "\n" for l in linhas)


def primeira_coluna(caminho: Path, pula_cabecalho: bool = True) -> set[str]:
    if not caminho.exists():
        return set()
    linhas = caminho.read_text(encoding="utf-8").split("\n")
    if pula_cabecalho:
        linhas = linhas[1:]
    return {chave(l.split("\t")[0]) for l in linhas if l.strip()}


# ---------------------------------------------------------------- normalização


def normalizar(consulta: str) -> str:
    """Minúsculas, NFC e sem pontuação nas pontas ("Garboso," → "garboso")."""
    return re.sub(r"^[^\wÀ-ÿ]+|[^\wÀ-ÿ]+$", "", chave(consulta))


def sem_clitico(forma: str) -> list[str]:
    """Bases possíveis tirando ênclise ou mesóclise (fitava-me, fê-lo, dir-se-ia).

    Na ênclise com -lo/-la o infinitivo vem antes da base, porque "fê" ou "dá"
    também existem como lema e esconderiam o verbo.
    """
    partes = forma.split("-")
    if len(partes) == 3 and partes[1] in CLITICOS:  # mesóclise: dir-se-ia → diria
        saida = [partes[0] + partes[2]]
        if partes[0] in FUTURO_IRREGULAR:
            saida.insert(0, FUTURO_IRREGULAR[partes[0]])
        return saida
    if len(partes) >= 2 and partes[-1] in CLITICOS:
        base = "-".join(partes[:-1])
        saida = []
        if partes[-1].startswith("l") and base and base[-1] in INFINITIVO:
            saida += [base[:-1] + t for t in INFINITIVO[base[-1]]]
        saida.append(base)
        return [VERBO_IRREGULAR.get(s, s) for s in saida]
    return []


@dataclass
class Banco:
    lemas: dict[str, int]
    sem_acento: dict[str, int | None]
    formas: dict[str, int]  # MorphoBr, se a tabela existir (Fase 4)
    fraco: set[int]

    @classmethod
    def abrir(cls, db: Path) -> Banco:
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        lemas = dict(con.execute("SELECT chave, id FROM lema"))
        for var, lid in con.execute("SELECT variante, lema_id FROM variante"):
            lemas.setdefault(chave(var), lid)
        sem_acento: dict[str, int | None] = {}
        for k, lid in lemas.items():
            s = chave_sem_acento(k)
            sem_acento[s] = lid if sem_acento.get(s, lid) == lid else None  # ambíguo
        tabelas = {
            t
            for (t,) in con.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        formas = {}
        for t in ("forma", "morphobr"):
            if t in tabelas:
                cols = {c[1] for c in con.execute(f"PRAGMA table_info({t})")}
                if {"forma", "lema"} <= cols:
                    for f_, l_ in con.execute(f"SELECT forma, lema FROM {t}"):
                        if chave(l_) in lemas:
                            formas.setdefault(chave(f_), lemas[chave(l_)])
        fraco = cls._fracos(con, "remissao" in tabelas)
        con.close()
        return cls(lemas, sem_acento, formas, fraco)

    @staticmethod
    def _fracos(con: sqlite3.Connection, tem_remissao: bool) -> set[int]:
        """Lema cujas acepções são todas curtas ou remissões sem expansão."""
        expandidas = set()
        if tem_remissao:
            expandidas = {
                a
                for (a,) in con.execute(
                    "SELECT acepcao_id FROM remissao WHERE saltos > 0"
                )
            }
        por_lema: dict[int, bool] = {}
        for aid, lid, d in con.execute("SELECT id, lema_id, definicao FROM acepcao"):
            ruim = (remissoes.detectar(d) is not None and aid not in expandidas) or len(
                d
            ) < 12
            por_lema[lid] = por_lema.get(lid, True) and ruim
        return {lid for lid, ruim in por_lema.items() if ruim}

    def direto(self, forma: str) -> int | None:
        """Lema pela própria forma, pela variante ou pela grafia antiga."""
        if forma in self.lemas:
            return self.lemas[forma]
        for c in candidatos_modernos(forma):
            if c in self.lemas:
                return self.lemas[c]
            if self.sem_acento.get(chave_sem_acento(c)):
                return self.sem_acento[chave_sem_acento(c)]
        return self.sem_acento.get(chave_sem_acento(forma)) or None

    def por_flexao(self, forma: str, lema_popup: str) -> int | None:
        if forma in self.formas:
            return self.formas[forma]
        bases = sem_clitico(forma) or [forma]
        for b in bases:  # exato primeiro: a chave sem acento pegaria "fér" por "fer"
            if (lid := self.lemas.get(b)) is not None:
                return lid
        for b in bases:
            if (lid := self.direto(b)) is not None:
                return lid
        for b in bases:
            for suf, troca in SUFIXOS:
                if (
                    b.endswith(suf)
                    and len(b) > len(suf) + 2
                    and (lid := self.direto(b[: -len(suf)] + troca)) is not None
                ):
                    return lid
            for t in TERMINACOES_VERBO:
                if b.endswith(t) and len(b) > len(t) + 1:
                    raiz = b[: -len(t)]
                    for inf in ("ar", "er", "ir"):
                        if (lid := self.lemas.get(raiz + inf)) is not None:
                            return lid
        popup = normalizar(lema_popup)
        if popup and popup != forma and (lid := self.direto(popup)) is not None:
            return lid
        return None


# ---------------------------------------------------------------- classificação


@dataclass
class Item:
    consulta: str  # normalizada
    linhas: list[dict] = field(default_factory=list)
    caso: str = ""
    lema: str = ""

    @property
    def vezes(self) -> int:
        return len(self.linhas)

    def contextos(self) -> list[str]:
        saida = []
        for l in self.linhas:
            trecho = f"{l['antes']} [{l['consulta']}] {l['depois']}".strip()
            c = f"{l['livro']}: {trecho}" if l["livro"] else trecho
            if l["nota"]:
                c += f" (nota: {l['nota']})"
            if c not in saida:
                saida.append(c)
        return saida


def classificar(item: Item, banco: Banco, grafia_lema: dict[int, str]) -> None:
    fraco_marcado = any(l["motivo"] == "fraco" for l in item.linhas)
    lid = banco.direto(item.consulta)
    if lid is not None:
        item.lema = grafia_lema.get(lid, item.consulta)
        item.caso = FRACO if fraco_marcado or lid in banco.fraco else RESOLVIDA
        return
    popup = next((l["lema_popup"] for l in item.linhas if l["lema_popup"]), "")
    lid = banco.por_flexao(item.consulta, popup)
    if lid is not None:
        item.lema = grafia_lema.get(lid, "")
        item.caso = FLEXAO
        return
    if tem_clitico(item.consulta):
        # Forma verbal com clítico cujo verbo não se achou: é flexão para a
        # Fase 4 (MorphoBr), nunca rascunho de glossário.
        item.lema = ""
        item.caso = FLEXAO
        return
    item.lema = item.consulta
    item.caso = AUSENTE


def tem_clitico(forma: str) -> bool:
    return bool(sem_clitico(forma))


# ---------------------------------------------------------------- destinos


def lemas_do_glossario(caminho: Path) -> set[str]:
    if not caminho.exists():
        return set()
    saida = set()
    for v in glossario.carregar(caminho):
        saida.add(chave(v["lema"]))
        saida |= {chave(x) for x in v.get("variantes", [])}
    return saida


def acrescentar_rascunhos(caminho: Path, itens: list[Item]) -> list[Item]:
    ja = lemas_do_glossario(caminho)
    novos = [i for i in itens if chave(i.lema) not in ja]
    if not novos:
        return []
    blocos = []
    for i in novos:
        v = {
            "lema": i.lema,
            "classe": "",
            "definicao": "",
            "fonte_contexto": " | ".join(i.contextos()),
            "status": "rascunho",
            "vezes": i.vezes,
        }
        blocos.append(
            yaml.safe_dump([v], allow_unicode=True, sort_keys=False, width=1000)
        )
    texto = caminho.read_text(encoding="utf-8") if caminho.exists() else ""
    prefixo = "" if not texto or texto.endswith("\n") else "\n"
    with open(caminho, "a", encoding="utf-8") as f:
        f.write(
            prefixo + f"\n# rascunhos importados do Kindle em {date.today():%d/%m/%Y}\n"
        )
        f.write("\n".join(blocos))
    glossario.carregar(caminho)  # o arquivo continua válido
    return novos


def importar(tsv: Path, db: Path, dados: Path, relatorio: Path) -> dict:
    dados.mkdir(parents=True, exist_ok=True)
    registro = dados / "pendentes_importados.tsv"
    importados = ler_importados(registro)
    linhas = ler_tsv(tsv)
    novas, vistas = [], set()
    for l in linhas:
        k = (l["quando"], l["consulta"])
        if k in importados or k in vistas:
            continue
        vistas.add(k)
        novas.append(l)

    banco = Banco.abrir(db)
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    grafia_lema = dict(con.execute("SELECT id, grafia FROM lema"))
    con.close()

    grupos: dict[str, Item] = {}
    for l in novas:
        k = normalizar(l["consulta"])
        if k:
            grupos.setdefault(k, Item(k)).linhas.append(l)
    itens = sorted(grupos.values(), key=lambda i: (-i.vezes, i.consulta))
    for i in itens:
        classificar(i, banco, grafia_lema)
    por_caso = defaultdict(list)
    for i in itens:
        por_caso[i.caso].append(i)

    rascunhos = acrescentar_rascunhos(dados / "custom_glossary.yaml", por_caso[AUSENTE])

    fila = dados / "fila_enriquecimento.tsv"
    ja_fila = primeira_coluna(fila)
    acrescentar(
        fila,
        [
            f"{i.lema}\t{i.consulta}\t{i.vezes}\t{' | '.join(i.contextos())}"
            for i in por_caso[FRACO]
            if chave(i.lema) not in ja_fila
        ],
        "lema\tconsulta\tvezes\tcontextos",
    )
    flex = dados / "casos_flexao.tsv"
    ja_flex = primeira_coluna(flex)
    acrescentar(
        flex,
        [
            f"{i.consulta}\t{i.lema}\t{i.vezes}\t{' | '.join(i.contextos())}"
            for i in por_caso[FLEXAO]
            if i.consulta not in ja_flex
        ],
        "consulta\tlema\tvezes\tcontextos",
    )
    corpus = dados / "test_corpus.txt"
    ja_corpus = primeira_coluna(corpus, pula_cabecalho=False)
    acrescentar(corpus, [i.consulta for i in itens if i.consulta not in ja_corpus])

    # Registro por último: se algo acima falhar, a próxima execução refaz.
    acrescentar(
        registro, [f"{l['quando']}\t{l['consulta']}" for l in novas], "quando\tconsulta"
    )

    res = {
        "linhas_lidas": len(linhas),
        "linhas_novas": len(novas),
        "itens": len(itens),
        "por_caso": {c: len(por_caso[c]) for c in CASOS},
        "rascunhos_novos": len(rascunhos),
    }
    escrever_relatorio(relatorio, tsv, res, itens, dados / "custom_glossary.yaml")
    return res


def escrever_relatorio(
    caminho: Path, tsv: Path, res: dict, itens: list[Item], gloss: Path
) -> None:
    a = [
        "# Relatório de pendências do Kindle",
        "",
        f"Gerado em {date.today():%d/%m/%Y} por `src/00_import_pendentes.py` a partir de `{tsv}`.",
        "",
        (
            f"{res['linhas_lidas']} linhas no arquivo, {res['linhas_novas']} novas,"
            f" agrupadas em {res['itens']} palavras."
        ),
        "",
        "| Caso | Palavras novas |",
        "|---|---|",
        *[f"| {c} | {n} |" for c, n in res["por_caso"].items()],
        "",
    ]
    if itens:
        a += [
            "## Palavras desta importação",
            "",
            "| Consulta | Vezes | Caso | Lema |",
            "|---|---|---|---|",
        ]
        a += [f"| {i.consulta} | {i.vezes} | {i.caso} | {i.lema} |" for i in itens]
        a.append("")
    esperando = [
        v
        for v in (glossario.carregar(gloss) if gloss.exists() else [])
        if v["status"] == "rascunho"
    ]
    a += ["## Rascunhos esperando definição", ""]
    if esperando:
        a += ["| Lema | Vezes | Contexto |", "|---|---|---|"]
        a += [
            f"| {v['lema']} | {v.get('vezes', '')} | {str(v['fonte_contexto']).replace('|', '/')} |"
            for v in esperando
        ]
    else:
        a.append("Nenhum.")
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text("\n".join(a) + "\n", encoding="utf-8")
    print("\n".join(a))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument(
        "--tsv", type=Path, help="padrão: Kindle montado ou data/kindle/pendentes.tsv"
    )
    ap.add_argument("--db", type=Path, default=DB)
    ap.add_argument(
        "--dados", type=Path, default=DADOS, help="pasta data (para teste em tmp)"
    )
    ap.add_argument("--relatorio", type=Path, default=RELATORIO)
    a = ap.parse_args()
    if not a.db.exists():
        raise SystemExit(f"{a.db} não existe; rode src/02_ingest_and_merge.py")
    tsv = a.tsv or achar_tsv(a.dados)
    importar(tsv, a.db, a.dados, a.relatorio)


if __name__ == "__main__":
    main()
