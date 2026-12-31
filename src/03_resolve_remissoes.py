"""Fase 3: resolve acepções de remissão ("Que tem garbo.", "O mesmo que X").

Para cada acepção que só aponta para outra palavra, procura o lema-alvo e grava
em `remissao` a primeira acepção não remissiva dele, seguindo no máximo
MAX_SALTOS remissões. Ciclo, alvo ausente ou cadeia longa demais: `saltos = -1`
e nenhuma definição expandida.

A tabela é recriada a cada execução (idempotente). O relatório mostra a taxa de
acepções circulares antes (todas as remissivas) e depois (remissivas que ficaram
sem expansão), por acepção e por lema (lema cujas acepções são todas remissivas).

    uv run python src/03_resolve_remissoes.py [--db build/lexicon.db]
"""

from __future__ import annotations

import argparse
import re
import sqlite3
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from fontes import chave, chave_sem_acento

RAIZ = Path(__file__).resolve().parents[1]
DB = RAIZ / "build" / "lexicon.db"
MAX_SALTOS = 2
LIMITE_RESTO = 3  # palavras depois do padrão para a acepção contar como remissão

# Padrões no começo da definição, sem distinguir maiúsculas; o grupo `alvo` é o
# resto. "Diz-se de" fica de fora: a auditoria da Fase 1 mostrou que quase
# sempre vem seguido de definição completa.
PADROES: dict[str, re.Pattern] = {
    nome: re.compile(rx + r"\s+(?P<alvo>.+)$", re.IGNORECASE)
    for nome, rx in {
        "O mesmo que X": r"^(?:o |a )?mesmo que",
        "Que tem X": r"^que (?:tem|apresenta|possui|contém|contem)",
        "Relativo a X": r"^(?:relativ|referente|pertencente|concernente|respeitante|atinente)[oa]?s?"
        r" (?:a|ao|aos|à|às|á|ás|com|de|do|da)",
        "Ato ou efeito de X": r"^(?:acto|ato|acção|ação|accão) (?:ou|e) (?:effeito|efeito) de",
        "Ver X": r"^(?:ver|veja|vide)",
        "Variante de X": r"^(?:variante|forma alternativa|grafia alternativa|forma antiga|grafia antiga"
        r"|forma arcaica|grafia arcaica|var\.) de",
        "Plural de X": r"^(?:plural|pl\.) de",
        "Feminino de X": r"^(?:feminino|fem\.|masculino|masc\.) de",
        "Diminutivo de X": r"^(?:diminutivo|aumentativo|dim\.|aum\.) de",
    }.items()
}
# "V. bandear": só com V maiúsculo, porque "v. t." é abreviatura de classe.
VEJA = re.compile(r"^V\.\s+(?P<alvo>.+)$")
CLASSE_INLINE = re.compile(
    r"^(?:(?:v|adj|adv|m|f|pl|loc|t|i|p|pr|intr|tr|s)\. )+(?:\(e der\.\) )?"
)
WIKILINK = re.compile(r"\[\[([^\]|:]+)(?::\d+)?(?:\|[^\]]*)?\]\]")
ARTIGO = re.compile(
    r"^(?:o|a|os|as|um|uma|ao|aos|à|às|do|da|dos|das)\s+", re.IGNORECASE
)
SEPARADOR = re.compile(r"\s*(?:[,;:]|\bou\b|\be\b)\s*")


def limpar(texto: str) -> str:
    t = WIKILINK.sub(r"\1", texto.replace("_", ""))
    t = re.sub(r"\s+", " ", t).strip()
    t = CLASSE_INLINE.sub("", t)
    if t.startswith("(") and t.endswith(")"):  # "(V. bandear)."
        t = t[1:-1]
    elif t.startswith("(") and t.endswith(")."):
        t = t[1:-2]
    t = re.sub(r",? etc\.?$", "", t)
    return t.strip(" .;")


def detectar(texto: str) -> tuple[str, str] | None:
    """(padrão, alvo bruto) se a definição só remete a outra palavra."""
    t = limpar(texto)
    casos = [(n, rx.match(t)) for n, rx in PADROES.items()] + [("Ver X", VEJA.match(t))]
    for nome, m in casos:
        if m:
            alvo = m.group("alvo").strip(" .;")
            if 0 < len(re.findall(r"[\wÀ-ÿ'-]+", alvo)) <= LIMITE_RESTO:
                # "homónimo. (Cast. tocayo)": a nota depois do ponto não é alvo
                alvo = re.split(r"\.\s|\s*\(", alvo, maxsplit=1)[0].strip(" .;")
                return nome, alvo
            return None
    return None


def familia(classe: str) -> str:
    """Classe gramatical reduzida: Substantivo, m., f. → sub; v. t., Verbo → verbo."""
    c = classe.strip().lower()
    if c.startswith(("subst", "locução subst")) or re.match(r"^(?:m|f|s)\.", c):
        return "sub"
    if c.startswith(("adj", "locução adj")):
        return "adj"
    if c.startswith(
        ("verb", "forma verbal", "locução verbal", "expressão verbal")
    ) or re.match(r"^v\.", c):
        return "verbo"
    if c.startswith(("adv", "locução adv")):
        return "adv"
    return c.split(" ")[0] if c else ""


def candidatos(alvo: str) -> list[str]:
    """Chaves a tentar, na ordem: frase inteira, sem artigo, cada segmento."""
    saida = []
    for c in [alvo, ARTIGO.sub("", alvo)] + [
        ARTIGO.sub("", s) for s in SEPARADOR.split(alvo)
    ]:
        k = chave(c.strip(" .;()"))
        if k and k not in saida:
            saida.append(k)
    return saida


@dataclass
class Acepcao:
    id: int
    lema_id: int
    definicao: str
    remissao: tuple[str, str] | None
    classe: str = ""


class Resolvedor:
    def __init__(self, con: sqlite3.Connection) -> None:
        self.lema_por_chave = dict(con.execute("SELECT chave, id FROM lema"))
        self.grafia = dict(con.execute("SELECT id, grafia FROM lema"))
        for variante, lema_id in con.execute("SELECT variante, lema_id FROM variante"):
            self.lema_por_chave.setdefault(chave(variante), lema_id)
        # chave sem acento só quando aponta para um lema só (homónimo → homônimo)
        self.sem_acento: dict[str, int | None] = {}
        for k, lid in self.lema_por_chave.items():
            s = chave_sem_acento(k)
            self.sem_acento[s] = lid if self.sem_acento.get(s, lid) == lid else None
        self.acepcoes: dict[int, list[Acepcao]] = {}
        for aid, lid, d, cl in con.execute(
            "SELECT id, lema_id, definicao, classe FROM acepcao ORDER BY lema_id, id"
        ):
            self.acepcoes.setdefault(lid, []).append(
                Acepcao(aid, lid, d, detectar(d), cl)
            )

    def achar(self, alvo: str) -> int | None:
        for k in candidatos(alvo):
            if k in self.lema_por_chave:
                return self.lema_por_chave[k]
        for k in candidatos(alvo):
            if self.sem_acento.get(chave_sem_acento(k)):
                return self.sem_acento[chave_sem_acento(k)]
        return None

    def expandir(self, origem: Acepcao) -> tuple[str, int, str | None]:
        """(alvo exibido, saltos, definição expandida) de uma acepção remissiva."""
        _, alvo_txt = origem.remissao
        visitados = {origem.lema_id}
        atual_txt = alvo_txt
        primeiro = None
        for salto in range(1, MAX_SALTOS + 1):
            lid = self.achar(atual_txt)
            if primeiro is None:
                primeiro = self.grafia[lid] if lid is not None else alvo_txt
            if lid is None or lid in visitados:
                return primeiro, -1, None
            visitados.add(lid)
            acs = self.acepcoes.get(lid, [])
            # Homógrafo: prefere a acepção da mesma classe (carinha, substantivo,
            # pega "cara" substantivo, não a preposição).
            plenas = [a for a in acs if a.remissao is None]
            fam = familia(origem.classe)
            plena = next((a for a in plenas if familia(a.classe) == fam), None) or (
                plenas[0] if plenas else None
            )
            if plena:
                return primeiro, salto, plena.definicao
            if not acs:
                return primeiro, -1, None
            atual_txt = acs[0].remissao[1]
        return primeiro, -1, None


def resolver(db: Path, relatorio: Path | None = None) -> dict:
    con = sqlite3.connect(db)
    r = Resolvedor(con)
    linhas = []
    for acs in r.acepcoes.values():
        for a in acs:
            if a.remissao:
                alvo, saltos, exp = r.expandir(a)
                linhas.append((a.id, alvo, saltos, exp))
    with con:
        con.execute("DROP TABLE IF EXISTS remissao")
        con.execute(
            "CREATE TABLE remissao (acepcao_id INTEGER PRIMARY KEY REFERENCES acepcao(id),"
            " alvo TEXT NOT NULL, saltos INTEGER NOT NULL, definicao_expandida TEXT)"
        )
        con.executemany("INSERT INTO remissao VALUES (?,?,?,?)", linhas)
    con.close()

    total = sum(len(v) for v in r.acepcoes.values())
    expandidas = {aid for aid, _, s, _ in linhas if s > 0}
    remissivas = {aid for aid, *_ in linhas}
    lemas_antes = lemas_depois = 0
    for acs in r.acepcoes.values():
        if acs and all(a.id in remissivas for a in acs):
            lemas_antes += 1
            if not any(a.id in expandidas for a in acs):
                lemas_depois += 1
    por_saltos: dict[int, int] = {}
    for *_, s, _ in linhas:
        por_saltos[s] = por_saltos.get(s, 0) + 1
    res = {
        "acepcoes": total,
        "lemas": len(r.acepcoes),
        "circulares_antes": len(remissivas),
        "circulares_depois": len(remissivas) - len(expandidas),
        "lemas_antes": lemas_antes,
        "lemas_depois": lemas_depois,
        "por_saltos": por_saltos,
    }
    texto = montar_relatorio(res)
    print(texto)
    if relatorio:
        relatorio.write_text(texto, encoding="utf-8")
    return res


def pct(a: int, b: int) -> str:
    return f"{100 * a / b:.1f}%".replace(".", ",") if b else "0%"


def n(x: int) -> str:
    return f"{x:,}".replace(",", ".")


def montar_relatorio(r: dict) -> str:
    s = r["por_saltos"]
    return "\n".join(
        [
            "# Relatório de remissões (Fase 3)",
            "",
            (
                f"Gerado em {date.today():%d/%m/%Y} por `src/03_resolve_remissoes.py`"
                f" (até {MAX_SALTOS} saltos, sem ciclo)."
            ),
            "",
            "| Medida | Antes | Depois |",
            "|---|---|---|",
            (
                f"| Acepções circulares | {n(r['circulares_antes'])} ({pct(r['circulares_antes'], r['acepcoes'])})"
                f" | {n(r['circulares_depois'])} ({pct(r['circulares_depois'], r['acepcoes'])}) |"
            ),
            (
                f"| Lemas só com acepções circulares | {n(r['lemas_antes'])} ({pct(r['lemas_antes'], r['lemas'])})"
                f" | {n(r['lemas_depois'])} ({pct(r['lemas_depois'], r['lemas'])}) |"
            ),
            "",
            (
                f'Base: {n(r["acepcoes"])} acepções em {n(r["lemas"])} lemas. "Depois" conta a remissão'
                " que ficou sem definição expandida."
            ),
            "",
            "| Resultado | Acepções |",
            "|---|---|",
            f"| Resolvida em 1 salto | {n(s.get(1, 0))} |",
            f"| Resolvida em 2 saltos | {n(s.get(2, 0))} |",
            f"| Sem expansão (alvo ausente, ciclo ou cadeia longa) | {n(s.get(-1, 0))} |",
            "",
            "## Limitações conhecidas",
            "",
            (
                "- A expansão usa a primeira acepção não remissiva do alvo com a mesma classe gramatical"
                ' da remissão (carinha, substantivo, recebe "cara" substantivo). Sem acepção da mesma'
                " classe, usa a primeira do alvo, que pode ser de outro sentido."
            ),
            (
                '- Fica sem expansão o alvo que é frase descritiva ("Que tem sete ângulos."), nome'
                ' próprio ("Relativo ao poeta Filinto Elísio.") ou palavra ausente das duas fontes.'
            ),
            "",
        ]
    )


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--db", type=Path, default=DB)
    ap.add_argument(
        "--relatorio",
        type=Path,
        help="padrão: relatorio_remissoes.md na pasta do banco",
    )
    a = ap.parse_args()
    if not a.db.exists():
        raise SystemExit(f"{a.db} não existe; rode src/02_ingest_and_merge.py")
    resolver(a.db, a.relatorio or a.db.parent / "relatorio_remissoes.md")


if __name__ == "__main__":
    main()
