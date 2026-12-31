"""Fase 1 do Maducionário: auditoria das fontes baixadas em data/raw/.

Lê cada dump comprimido em streaming (leitores em src/fontes.py), sem
descompactar no disco, e gera build/auditoria_fontes.md com os números da
seção "Fontes" de docs/como-funciona.md, mais build/auditoria_fontes.json com os mesmos números.
A seção 8 do relatório (leitura dos números) vem de data/auditoria_leitura.md,
escrita à mão, para sobreviver a uma nova execução.

Uso, a partir da raiz do projeto:
    uv run python src/01_audit_sources.py
"""

from __future__ import annotations

import json
import random
import re
import time
from collections import Counter, defaultdict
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
    ler_morphobr,
    limpar_def,
    log,
)

LEITURA = RAIZ / "data" / "auditoria_leitura.md"

PALAVRAS_TESTE = [
    "garboso",
    "garbo",
    "estólido",
    "alvíssaras",
    "tílburi",
    "versta",
    "mujique",
    "fitava-me",
]
CLITICOS = (
    "-me",
    "-te",
    "-se",
    "-lhe",
    "-lhes",
    "-nos",
    "-vos",
    "-o",
    "-a",
    "-os",
    "-as",
    "-lo",
    "-la",
    "-los",
    "-las",
    "-no",
    "-na",
)

# Grafias alternativas conferidas à mão no dump bruto em 29/11/2026 (o DicAberto
# de 1913 escreve alvíçaras) ou usuais nas traduções (mujik, verste, tilbury).
VARIANTES = {
    "alvíssaras": ["alvíçaras", "alvíssara"],
    "tílburi": ["tilbury", "tilburi"],
    "versta": ["verste", "werst"],
    "mujique": ["mujik", "mujiks", "mujic"],
}

SEMENTE = 20261129
N_EXEMPLOS = 20


def bases_cliticas(palavras):
    """Buscas extras de cada palavra de teste: base sem clítico e variantes."""
    for p in palavras:
        for c in CLITICOS:
            if p.endswith(c) and len(p) > len(c) + 1:
                yield p[: -len(c)]
                break
        yield from VARIANTES.get(p, [])


def chaves_teste() -> set[str]:
    return {chave(p) for p in PALAVRAS_TESTE} | {
        chave(b) for b in bases_cliticas(PALAVRAS_TESTE)
    }


# ---------------------------------------------------------------- remissões
# Cada padrão casa no começo da definição, sem distinguir maiúsculas. A grafia
# de 1913 do DicAberto (acto, effeito, á) entra junto com a atual.
PADROES_REMISSAO = {
    "Que tem X": re.compile(
        r"^que (tem|apresenta|possui|contém|contem)\b", re.IGNORECASE
    ),
    "Relativo a X": re.compile(
        r"^(relativ|referente|pertencente|concernente|respeitante|atinente)[oa]?s? (a|ao|aos|à|às|á|ás|com)\b",
        re.IGNORECASE,
    ),
    "O mesmo que X": re.compile(r"^(o |a )?mesmo que\b", re.IGNORECASE),
    "Ato ou efeito de X": re.compile(
        r"^(acto|ato|acção|ação|accão) (ou|e) (effeito|efeito) de\b", re.IGNORECASE
    ),
    "Diz-se de": re.compile(r"^diz-se\b", re.IGNORECASE),
}
LIMITE_RESTO = 3  # palavras depois do padrão para contar como beco sem saída


def classificar_def(texto: str) -> tuple[str | None, bool]:
    """Devolve (padrão casado, se é estrito).

    Estrito: depois do padrão sobram no máximo LIMITE_RESTO palavras, ou seja,
    a definição só aponta para outra palavra ("O mesmo que besoiro.").
    """
    t = limpar_def(texto)
    for nome, rx in PADROES_REMISSAO.items():
        m = rx.match(t)
        if m:
            resto = re.findall(r"[\wÀ-ÿ'-]+", t[m.end() :])
            return nome, len(resto) <= LIMITE_RESTO
    return None, False


class Remissoes:
    """Acumula a taxa de remissão por verbete de uma fonte."""

    def __init__(self) -> None:
        self.verbetes = 0
        self.algum = 0
        self.estrito = 0
        self.por_padrao = Counter()
        self.por_padrao_estrito = Counter()
        self.acepcoes = 0
        self.exemplos: list[tuple[str, str]] = []

    def registrar(self, lema: str, defs: list[str]) -> None:
        if not defs:
            return
        self.verbetes += 1
        classes = [classificar_def(d) for d in defs]
        self.acepcoes += len(defs)
        for nome, estrito in classes:
            if nome:
                self.por_padrao[nome] += 1
                if estrito:
                    self.por_padrao_estrito[nome] += 1
        if any(n for n, _ in classes):
            self.algum += 1
        if all(n and e for n, e in classes):
            self.estrito += 1
            self.exemplos.append((lema, " | ".join(limpar_def(d) for d in defs)))

    def amostra(self) -> list[tuple[str, str]]:
        rng = random.Random(SEMENTE)
        return sorted(rng.sample(self.exemplos, min(N_EXEMPLOS, len(self.exemplos))))

    def resumo(self) -> dict:
        return {
            "verbetes_com_definicao": self.verbetes,
            "acepcoes": self.acepcoes,
            "verbetes_com_alguma_remissao": self.algum,
            "verbetes_so_remissao_curta": self.estrito,
            "taxa_alguma": self.algum / self.verbetes if self.verbetes else 0,
            "taxa_estrita": self.estrito / self.verbetes if self.verbetes else 0,
            "acepcoes_por_padrao": dict(self.por_padrao),
            "acepcoes_curtas_por_padrao": dict(self.por_padrao_estrito),
        }


# ---------------------------------------------------------------- Wikcionário


def auditar_wikcionario() -> dict:
    log("Wikcionário (Kaikki): lendo")
    leitor = Kaikki()
    linhas_pt = 0
    pos = Counter()
    tem_acepcao: set[str] = set()
    tem_sinonimo: set[str] = set()
    tem_etimologia: set[str] = set()
    tem_exemplo: set[str] = set()
    so_flexao: set[str] = set()
    todas: set[str] = set()
    defs_por_lema: dict[str, list[str]] = defaultdict(list)
    grafia: dict[str, str] = {}
    teste = {k: [] for k in chaves_teste()}

    for d in leitor:
        linhas_pt += 1
        palavra = d["word"]
        k = chave(palavra)
        todas.add(k)
        grafia.setdefault(k, palavra)
        pos[d.get("pos", "?")] += 1
        glosas = []
        flexao = False
        for s in d.get("senses", []):
            if eh_flexao(s):
                flexao = True
                continue
            gl = glosa(s)
            if gl:
                glosas.append(gl)
            if s.get("examples"):
                tem_exemplo.add(k)
            if s.get("synonyms"):
                tem_sinonimo.add(k)
        if glosas:
            tem_acepcao.add(k)
            defs_por_lema[k].extend(glosas)
        elif flexao:
            so_flexao.add(k)
        if d.get("synonyms"):
            tem_sinonimo.add(k)
        if any(t.strip() for t in d.get("etymology_texts", [])):
            tem_etimologia.add(k)
        if k in teste:
            teste[k].append(
                {
                    "pos": d.get("pos_title") or d.get("pos"),
                    "glosas": glosas[:4],
                    "flexao_de": sorted(
                        {
                            fo["word"]
                            for s in d.get("senses", [])
                            for fo in s.get("form_of", [])
                        }
                    ),
                    "etimologia": (d.get("etymology_texts") or [""])[0],
                    "sinonimos": [s["word"] for s in d.get("synonyms", [])][:6],
                }
            )

    so_flexao -= tem_acepcao
    rem = Remissoes()
    for k in sorted(defs_por_lema):
        rem.registrar(grafia[k], defs_por_lema[k])
    lemas = tem_acepcao
    log(f"  {linhas_pt:,} linhas pt, {len(lemas):,} lemas com acepção")
    return {
        "linhas_total": leitor.linhas,
        "linhas_pt": linhas_pt,
        "palavras_distintas": len(todas),
        "lemas": len(lemas),
        "so_flexao": len(so_flexao),
        "sem_acepcao_nem_flexao": len(todas - lemas - so_flexao),
        "com_sinonimo": len(tem_sinonimo & lemas),
        "com_etimologia": len(tem_etimologia & lemas),
        "com_exemplo": len(tem_exemplo & lemas),
        "pos": dict(pos.most_common()),
        "remissao": rem.resumo(),
        "_amostra": rem.amostra(),
        "_lemas": lemas,
        "_teste": teste,
    }


# ---------------------------------------------------------------- Dicionário Aberto


def auditar_dicaberto() -> dict:
    log("Dicionário Aberto: lendo dump MySQL")
    leitor = DicAberto()
    lidos = recuperados = com_etim = com_exemplo = acepcoes = 0
    lemas: set[str] = set()
    rem = Remissoes()
    teste_chaves = chaves_teste()
    teste_frouxo = {chave_sem_acento(p): p for p in teste_chaves}
    teste: dict[str, list] = defaultdict(list)
    gram = Counter()

    for v in leitor:
        lidos += 1
        recuperados += v.recuperado
        k = chave(v.palavra)
        lemas.add(k)
        defs = [a.definicao for a in v.acepcoes]
        acepcoes += len(defs)
        gram.update(a.classe for a in v.acepcoes if a.classe)
        com_etim += bool(v.etimologia)
        com_exemplo += any(a.exemplos for a in v.acepcoes)
        rem.registrar(v.palavra, defs)
        alvo = k if k in teste_chaves else teste_frouxo.get(chave_sem_acento(v.palavra))
        if alvo:
            teste[alvo].append(
                {
                    "verbete": v.palavra,
                    "homografo": v.homografo,
                    "classe": [a.classe for a in v.acepcoes],
                    "definicoes": defs,
                    "etimologia": f"({v.etimologia})" if v.etimologia else "",
                }
            )

    log(f"  {leitor.ativos:,} verbetes ativos, {len(lemas):,} lemas distintos")
    return {
        "linhas_word": leitor.linhas_word,
        "verbetes_ativos": leitor.ativos,
        "verbetes_lidos": lidos,
        "sem_revisao": leitor.sem_revisao,
        "xml_recuperado": recuperados,
        "xml_falhou": leitor.falhas_xml,
        "lemas": len(lemas),
        "acepcoes": acepcoes,
        "com_etimologia": com_etim,
        "com_exemplo": com_exemplo,
        "classes_mais_comuns": dict(gram.most_common(12)),
        "remissao": rem.resumo(),
        "_amostra": rem.amostra(),
        "_lemas": lemas,
        "_teste": teste,
    }


# ---------------------------------------------------------------- MorphoBr


def auditar_morphobr(uniao: set[str], wik: set[str], dic: set[str]) -> dict:
    log("MorphoBr: lendo")
    linhas = 0
    formas: set[str] = set()
    lemas: set[str] = set()
    classes = Counter()
    alvos = chaves_teste()
    teste: dict[str, list] = defaultdict(list)
    for forma, lema, tags in ler_morphobr():
        linhas += 1
        formas.add(forma)
        if lema not in lemas:
            lemas.add(lema)
            classes[tags.split("+", 1)[0]] += 1
        if forma in alvos or lema in alvos:
            teste[forma if forma in alvos else lema].append(f"{forma} → {lema}+{tags}")
    lemas_k = {chave(x) for x in lemas}
    n_formas = len(formas)
    del formas
    log(f"  {linhas:,} linhas, {n_formas:,} formas, {len(lemas_k):,} lemas")
    return {
        "linhas": linhas,
        "formas_distintas": n_formas,
        "lemas_distintos": len(lemas_k),
        "lemas_por_classe": dict(classes.most_common()),
        "lemas_na_uniao": len(lemas_k & uniao),
        "lemas_no_wikcionario": len(lemas_k & wik),
        "lemas_no_dicaberto": len(lemas_k & dic),
        "lemas_fora_das_fontes": len(lemas_k - uniao),
        "_amostra_fora": sorted(
            random.Random(SEMENTE).sample(sorted(lemas_k - uniao), 20)
        ),
        "_teste": teste,
    }


# ---------------------------------------------------------------- OpenWordnet-PT


def auditar_own(uniao: set[str]) -> dict:
    log("OpenWordnet-PT: lendo")
    leitor = OpenWordnet()
    entradas = 0
    lemas: set[str] = set()
    pos = Counter()
    alvos = {chave(p) for p in PALAVRAS_TESTE}
    teste: dict[str, list] = defaultdict(list)
    for e in leitor:
        entradas += 1
        k = chave(e.forma)
        lemas.add(k)
        pos[e.classe] += 1
        if k in alvos:
            teste[k].extend(e.synsets)
    log(f"  {leitor.synsets:,} synsets, {len(lemas):,} lemas")
    return {
        "synsets": leitor.synsets,
        "synsets_com_definicao": leitor.synsets_com_definicao,
        "entradas_lexicais": entradas,
        "lemas_distintos": len(lemas),
        "entradas_por_classe": dict(pos.most_common()),
        "lemas_na_uniao": len(lemas & uniao),
        "arquivos_macos_ignorados": leitor.ignorados,
        "_teste": teste,
    }


# ---------------------------------------------------------------- relatório


def pct(a: int, b: int) -> str:
    return f"{100 * a / b:.1f}%".replace(".", ",") if b else "n/d"


def n(x: int) -> str:
    return f"{x:,}".replace(",", ".")


def tabela_remissao(r: dict) -> list[str]:
    linhas = [
        "| Padrão | Acepções que começam assim | Delas, curtas (só remetem) |",
        "|---|---|---|",
    ]
    for nome in PADROES_REMISSAO:
        linhas.append(
            f"| {nome} | {n(r['acepcoes_por_padrao'].get(nome, 0))} | {n(r['acepcoes_curtas_por_padrao'].get(nome, 0))} |"
        )
    return linhas


def escapar_md(t: str) -> str:
    return t.replace("|", "\\|").replace("\n", " ")


def montar_relatorio(
    w: dict, d: dict, m: dict, o: dict, sobre: dict, sobre_frouxa: dict, segundos: float
) -> str:
    hoje = date.today().strftime("%d/%m/%Y")
    L: list[str] = []
    a = L.append
    a("# Auditoria das fontes do Maducionário")
    a("")
    a(
        f"Gerado por `src/01_audit_sources.py` em {hoje}, em {segundos:.0f} s, a partir dos dumps de `data/raw/` lidos em streaming. "
        "Os números em JSON ficam em `build/auditoria_fontes.json`."
    )
    a("")
    a("## Resumo")
    a("")
    a("| Medida | Valor |")
    a("|---|---|")
    a(f"| Lemas pt do Wikcionário (com acepção própria) | {n(w['lemas'])} |")
    a(
        f"| Verbetes ativos do Dicionário Aberto | {n(d['verbetes_ativos'])} ({n(d['lemas'])} lemas distintos) |"
    )
    a(f"| Lemas em ambos | {n(sobre['ambos'])} |")
    a(
        f"| Só Wikcionário / só DicAberto | {n(sobre['so_wik'])} / {n(sobre['so_dic'])} |"
    )
    a(
        f"| Verbetes só de remissão curta: Wikcionário | {pct(w['remissao']['verbetes_so_remissao_curta'], w['remissao']['verbetes_com_definicao'])} |"
    )
    a(
        f"| Verbetes só de remissão curta: DicAberto | {pct(d['remissao']['verbetes_so_remissao_curta'], d['remissao']['verbetes_com_definicao'])} |"
    )
    a(
        f"| MorphoBr: formas / lemas | {n(m['formas_distintas'])} / {n(m['lemas_distintos'])} |"
    )
    a(
        f"| Lemas do MorphoBr presentes na união | {n(m['lemas_na_uniao'])} ({pct(m['lemas_na_uniao'], m['lemas_distintos'])}) |"
    )
    a(
        f"| OpenWordnet-PT: synsets / lemas pt | {n(o['synsets'])} / {n(o['lemas_distintos'])} |"
    )
    a("")
    a(
        'Comparação de lemas: chave exata em NFC e minúsculas (`chave()`), salvo onde a tabela diz "sem acento".'
    )
    a("")

    a("## 1. Wikcionário (Kaikki, ptwiktionary)")
    a("")
    a(
        f'O arquivo tem {n(w["linhas_total"])} linhas JSON; {n(w["linhas_pt"])} são de `lang_code == "pt"` (uma linha por palavra e classe gramatical), '
        f"somando {n(w['palavras_distintas'])} palavras distintas. Delas, {n(w['lemas'])} têm ao menos uma acepção própria (lema), "
        f'{n(w["so_flexao"])} são só forma flexionada (`form_of`, como "fitava" → fitar) e {n(w["sem_acepcao_nem_flexao"])} não têm glosa nenhuma.'
    )
    a("")
    a("| Lemas com... | Quantidade | Fração dos lemas |")
    a("|---|---|---|")
    a(f"| acepção | {n(w['lemas'])} | 100% |")
    a(f"| sinônimo | {n(w['com_sinonimo'])} | {pct(w['com_sinonimo'], w['lemas'])} |")
    a(
        f"| etimologia | {n(w['com_etimologia'])} | {pct(w['com_etimologia'], w['lemas'])} |"
    )
    a(f"| exemplo | {n(w['com_exemplo'])} | {pct(w['com_exemplo'], w['lemas'])} |")
    a("")
    a(
        "Linhas pt por classe (`pos`): "
        + ", ".join(f"{k} {n(v)}" for k, v in list(w["pos"].items())[:12])
        + "."
    )
    a("")

    a("## 2. Dicionário Aberto")
    a("")
    a(
        "Lido do dump MySQL sem MySQL: o script percorre os `INSERT` das tabelas `word` e `revision` e pega, para cada palavra não apagada, "
        f"a revisão `word.last_revision`, que guarda o verbete em XML. A tabela `word` tem {n(d['linhas_word'])} linhas; "
        f"{n(d['verbetes_ativos'])} estão ativas (cada homógrafo é uma linha) e formam {n(d['lemas'])} lemas distintos."
    )
    a("")
    a("| Medida | Valor |")
    a("|---|---|")
    a(f"| Verbetes lidos com XML | {n(d['verbetes_lidos'])} |")
    a(f"| Sem revisão correspondente | {n(d['sem_revisao'])} |")
    a(
        f"| XML malformado recuperado / perdido | {n(d['xml_recuperado'])} / {n(d['xml_falhou'])} |"
    )
    a(f"| Acepções (`<sense>` com `<def>`) | {n(d['acepcoes'])} |")
    a(
        f"| Verbetes com etimologia | {n(d['com_etimologia'])} ({pct(d['com_etimologia'], d['verbetes_lidos'])}) |"
    )
    a(
        f'| Verbetes com exemplo (`<cit type="example">`) | {n(d["com_exemplo"])} ({pct(d["com_exemplo"], d["verbetes_lidos"])}) |'
    )
    a("")
    a(
        "Classes gramaticais mais comuns (`gramGrp`): "
        + ", ".join(f"{k} {n(v)}" for k, v in d["classes_mais_comuns"].items())
        + "."
    )
    a("")

    a("## 3. Sobreposição de lemas")
    a("")
    a("| Comparação | Só Wikcionário | Só DicAberto | Ambos | União |")
    a("|---|---|---|---|---|")
    a(
        f"| Chave exata | {n(sobre['so_wik'])} | {n(sobre['so_dic'])} | {n(sobre['ambos'])} | {n(sobre['uniao'])} |"
    )
    a(
        f"| Sem acento | {n(sobre_frouxa['so_wik'])} | {n(sobre_frouxa['so_dic'])} | {n(sobre_frouxa['ambos'])} | {n(sobre_frouxa['uniao'])} |"
    )
    a("")
    a(
        'Parte do "só DicAberto" é grafia de 1913 (abrachiocephalia, pharmácia) de palavra que o Wikcionário tem na grafia atual; '
        "tirar o acento não resolve isso, porque a diferença é de letra (ph/f, ll/l, cç)."
    )
    a("")

    a("## 4. Verbetes circulares ou de remissão")
    a("")
    a(
        f"Cada acepção é comparada com cinco padrões no começo do texto. Ela é **curta** quando sobram até {LIMITE_RESTO} palavras depois do padrão "
        '("O mesmo que besoiro.", "que apresenta garbo, elegância"). Um verbete é **beco sem saída** quando todas as acepções dele são curtas; '
        "é o caso que o critério 1 de docs/como-funciona.md manda resolver."
    )
    a("")
    for nome, x in (("Wikcionário", w), ("Dicionário Aberto", d)):
        r = x["remissao"]
        a(f"### {nome}")
        a("")
        a(
            f"De {n(r['verbetes_com_definicao'])} verbetes com definição, {n(r['verbetes_com_alguma_remissao'])} ({pct(r['verbetes_com_alguma_remissao'], r['verbetes_com_definicao'])}) "
            f"têm ao menos uma acepção que começa com um padrão e {n(r['verbetes_so_remissao_curta'])} ({pct(r['verbetes_so_remissao_curta'], r['verbetes_com_definicao'])}) são beco sem saída."
        )
        a("")
        L.extend(tabela_remissao(r))
        a("")
        a(f"Vinte becos sem saída sorteados (semente {SEMENTE}):")
        a("")
        a("| Lema | Definição |")
        a("|---|---|")
        for lema, defs in x["_amostra"]:
            a(f"| {escapar_md(lema)} | {escapar_md(defs[:200])} |")
        a("")

    a("## 5. MorphoBr")
    a("")
    a(
        f"{n(m['linhas'])} linhas `forma<TAB>lema+tags`, com {n(m['formas_distintas'])} formas distintas e {n(m['lemas_distintos'])} lemas distintos."
    )
    a("")
    a("| Lemas do MorphoBr que existem em... | Quantidade | Fração |")
    a("|---|---|---|")
    a(
        f"| Wikcionário | {n(m['lemas_no_wikcionario'])} | {pct(m['lemas_no_wikcionario'], m['lemas_distintos'])} |"
    )
    a(
        f"| Dicionário Aberto | {n(m['lemas_no_dicaberto'])} | {pct(m['lemas_no_dicaberto'], m['lemas_distintos'])} |"
    )
    a(
        f"| União das duas | {n(m['lemas_na_uniao'])} | {pct(m['lemas_na_uniao'], m['lemas_distintos'])} |"
    )
    a(
        f"| Nenhuma | {n(m['lemas_fora_das_fontes'])} | {pct(m['lemas_fora_das_fontes'], m['lemas_distintos'])} |"
    )
    a("")
    a(
        "Lemas por classe (primeira tag): "
        + ", ".join(f"{k} {n(v)}" for k, v in m["lemas_por_classe"].items())
        + "."
    )
    a("")
    a(
        "Vinte lemas do MorphoBr fora das duas fontes (sorteio): "
        + ", ".join(m["_amostra_fora"])
        + "."
    )
    a("")

    a("## 6. OpenWordnet-PT")
    a("")
    a(
        f"{n(o['synsets'])} synsets ({n(o['synsets_com_definicao'])} com `<Definition>`), {n(o['entradas_lexicais'])} entradas lexicais e "
        f"{n(o['lemas_distintos'])} lemas pt distintos, dos quais {n(o['lemas_na_uniao'])} ({pct(o['lemas_na_uniao'], o['lemas_distintos'])}) existem na união Wikcionário e DicAberto. "
        "Entradas por classe: "
        + ", ".join(f"{k} {n(v)}" for k, v in o["entradas_por_classe"].items())
        + ". "
        f"Ignorados {len(o['arquivos_macos_ignorados'])} arquivos `._*` do macOS dentro do tar."
    )
    a("")

    a("## 7. Conferência manual")
    a("")
    for p in PALAVRAS_TESTE:
        k = chave(p)
        a(f"### {p}")
        a("")
        busca = [k] + [chave(b) for b in bases_cliticas([p])]
        for kk in busca:
            rotulo = (
                "variante"
                if kk in map(chave, VARIANTES.get(p, []))
                else "base sem clítico"
            )
            prefixo = "" if kk == k else f"Pela {rotulo} **{kk}**: "
            if kk != k and not any(x["_teste"].get(kk) for x in (w, d, m)):
                a(f"- {prefixo}ausente das três fontes")
                continue
            ws = w["_teste"].get(kk, [])
            if ws:
                partes = []
                for e in ws:
                    if e["glosas"]:
                        partes.append(f"{e['pos']}: " + "; ".join(e["glosas"]))
                    elif e["flexao_de"]:
                        partes.append(
                            f"{e['pos']}, flexão de {', '.join(e['flexao_de'])}"
                        )
                    if e["etimologia"]:
                        partes.append(f"etimologia: {e['etimologia']}")
                    if e["sinonimos"]:
                        partes.append("sinônimos: " + ", ".join(e["sinonimos"]))
                a(f"- {prefixo}**Wikcionário:** " + escapar_md(" · ".join(partes)))
            else:
                a(f"- {prefixo}**Wikcionário:** ausente")
            ds = d["_teste"].get(kk, [])
            if ds:
                partes = []
                for e in ds:
                    cab = e["verbete"] + (f" ({e['homografo']})" if len(ds) > 1 else "")
                    partes.append(
                        f"{cab}, {', '.join(c for c in e['classe'] if c)}: "
                        + " / ".join(e["definicoes"])
                        + (f" {e['etimologia']}" if e["etimologia"] else "")
                    )
                a(f"- {prefixo}**DicAberto:** " + escapar_md(" · ".join(partes)))
            else:
                a(f"- {prefixo}**DicAberto:** ausente")
            ms = m["_teste"].get(kk, [])
            a(
                f"- {prefixo}**MorphoBr:** "
                + (
                    escapar_md("; ".join(ms[:6]))
                    + (f" (e mais {len(ms) - 6})" if len(ms) > 6 else "")
                    if ms
                    else "ausente"
                )
            )
            if kk == k:
                os_ = o["_teste"].get(kk, [])
                a("- **OpenWordnet-PT:** " + (", ".join(os_) if os_ else "ausente"))
        a("")

    a("## 8. Leitura dos números para as Fases 2 a 4")
    a("")
    if LEITURA.exists():
        a(LEITURA.read_text(encoding="utf-8").strip())
    else:
        a(f"(Falta `{LEITURA.relative_to(RAIZ)}`, texto escrito à mão.)")
    a("")
    return "\n".join(L)


def sobreposicao(a: set[str], b: set[str]) -> dict:
    return {
        "so_wik": len(a - b),
        "so_dic": len(b - a),
        "ambos": len(a & b),
        "uniao": len(a | b),
    }


def publico(x: dict) -> dict:
    return {k: v for k, v in x.items() if not k.startswith("_")}


def main() -> None:
    exigir_fontes()
    BUILD.mkdir(exist_ok=True)
    t0 = time.time()

    w = auditar_wikcionario()
    d = auditar_dicaberto()
    sobre = sobreposicao(w["_lemas"], d["_lemas"])
    sobre_frouxa = sobreposicao(
        {chave_sem_acento(x) for x in w["_lemas"]},
        {chave_sem_acento(x) for x in d["_lemas"]},
    )
    uniao = w["_lemas"] | d["_lemas"]
    m = auditar_morphobr(uniao, w["_lemas"], d["_lemas"])
    o = auditar_own(uniao)

    segundos = time.time() - t0
    (BUILD / "auditoria_fontes.md").write_text(
        montar_relatorio(w, d, m, o, sobre, sobre_frouxa, segundos), encoding="utf-8"
    )
    dados = {
        "data": date.today().isoformat(),
        "segundos": round(segundos),
        "wikcionario": publico(w),
        "dicaberto": publico(d),
        "sobreposicao": sobre,
        "sobreposicao_sem_acento": sobre_frouxa,
        "morphobr": publico(m),
        "openwordnet_pt": publico(o),
    }
    (BUILD / "auditoria_fontes.json").write_text(
        json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    log(f"Pronto em {segundos:.0f} s: build/auditoria_fontes.md")


if __name__ == "__main__":
    main()
