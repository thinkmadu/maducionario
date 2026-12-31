"""Regras de grafia antiga (1913 e pré-Acordo) para ligar variantes a lemas atuais.

A Fase 2 usa só `candidatos_modernos` para ligar uma entrada do DicAberto a um
lema que já existe no Wikcionário. Nenhuma regra cria lema: um candidato só vale
quando bate com uma palavra real da outra fonte, e o chamador descarta o caso
ambíguo (mais de um lema possível).
"""

from __future__ import annotations

import re
from itertools import product

# Cada regra troca todas as ocorrências de uma vez; o gerador combina as regras
# que se aplicam à palavra, ligando e desligando cada uma.
REGRAS: list[tuple[re.Pattern, str]] = [
    (re.compile(p), r)
    for p, r in [
        (r"ph", "f"),  # pharmácia → farmácia
        (r"th", "t"),  # theatro → teatro
        (r"rh", "r"),  # rheumatismo → reumatismo
        (r"ch(?=[rl])", "c"),  # chrysanthemo → crisântemo
        (r"y", "i"),  # lyrio → lírio
        (r"([bdfglmnpt])\1", r"\1"),  # cellula, commum, attento → célula, comum, atento
        (r"cc(?=[ei])", "c"),  # accento → acento
        (r"c(?=[çt])", ""),  # acção, acto → ação, ato
        (r"p(?=[tç])", ""),  # baptismo, excepção → batismo, exceção
        (r"mn", "n"),  # damno → dano
        (r"ç", "ss"),  # alvíçaras → alvíssaras
        (r"^h", ""),  # hontem → ontem
        (
            r"(?<=\w{4})z$",
            "s",
        ),  # portuguez → português; só com 5+ letras (taz não vira tas)
        (r"oi", "ou"),  # besoiro → besouro
    ]
]
MAX_REGRAS = 8  # acima disso a palavra é rara demais para valer 2^n candidatos


def candidatos_modernos(palavra: str) -> set[str]:
    """Todas as grafias obtidas ligando ou desligando cada regra aplicável.

    Não inclui a própria palavra. Acento não é tratado aqui: quem compara usa a
    chave sem acento (`fontes.chave_sem_acento`).
    """
    aplicaveis = [(rx, rep) for rx, rep in REGRAS if rx.search(palavra)]
    if not aplicaveis or len(aplicaveis) > MAX_REGRAS:
        return set()
    saida = set()
    for liga in product((False, True), repeat=len(aplicaveis)):
        p = palavra
        for (rx, rep), on in zip(aplicaveis, liga):
            if on:
                p = rx.sub(rep, p)
        saida.add(p)
    saida.discard(palavra)
    return saida


# ---------------------------------------------------------------- Fase 4
# Grafias que um livro antigo ou português pode trazer para uma palavra atual.
# Geram candidatos a mais; um candidato que não existe em nenhum livro só ocupa
# uma linha no índice e nunca aparece no popup.

DIFERENCIAIS = {
    "para": "pára",
    "pelo": "pêlo",
    "pela": "péla",
    "polo": "pólo",
    "pera": "pêra",
}
_DITONGO_ABERTO = re.compile(r"([eo])i(a|as|co|ca|cos|cas|de|des)$")  # ideia → idéia
_HIATO_OO = re.compile(r"oo(s?)$")  # voo → vôo
_EEM = re.compile(r"eem$")  # leem → lêem
_TREMA = re.compile(r"([gq])u([ei])")  # cinquenta → cinqüenta
_EU_NASAL = re.compile(r"([êô])(?=[mn])")  # económico, género
_ACENTOS = set("áéíóúâêôãõà")


def formas_pre_acordo(palavra: str) -> set[str]:
    """Grafias anteriores ao Acordo de 1990 (idéia, heróico, vôo, lêem, cinqüenta, pára)."""
    saida = set()
    if palavra in DIFERENCIAIS:
        saida.add(DIFERENCIAIS[palavra])
    sem_acento = not (_ACENTOS & set(palavra))
    if sem_acento:
        p = _DITONGO_ABERTO.sub(
            lambda m: {"e": "é", "o": "ó"}[m[1]] + "i" + m[2], palavra
        )
        p = _HIATO_OO.sub(r"ôo\1", p)
        p = _EEM.sub("êem", p)
        if p != palavra:
            saida.add(p)
    for base in [palavra, *saida]:
        if _TREMA.search(base):
            saida.add(_TREMA.sub(r"\1ü\2", base))
    saida.discard(palavra)
    return saida


def formas_pt_eu(palavra: str) -> set[str]:
    """Grafias de Portugal: ê/ô antes de m ou n viram é/ó; ê final vira é (bebé)."""
    p = _EU_NASAL.sub(lambda m: {"ê": "é", "ô": "ó"}[m[1]], palavra)
    if p.endswith("ê"):
        p = p[:-1] + "é"
    return {p} - {palavra}


# Acento diferencial abolido em 1971: enlêvo, sôbre, êle, côr. Só vale quando o
# ê/ô está na penúltima sílaba de paroxítona sem outro acento (ou em monossílabo
# oxítona terminada em l, r ou z); iminência, albanês e hipônimo ficam como estão,
# e pôde e pôr guardam o diferencial que o Acordo manteve.
_DIFERENCIAL_1971 = re.compile(
    r"^(?P<antes>[^áéíóúâêôãõàü]*)(?P<v>[êô])(?P<depois>[^aeiouáéíóúâêôãõàü]*[aeo]s?|[^aeiouáéíóúâêôãõàü]*em|[^aeiouáéíóúâêôãõàü]*ens|[lrz])$"
)


_DIFERENCIAL_MANTIDO = {"pôde", "pôr", "têm", "vêm"}


def formas_pos_1971(palavra: str) -> set[str]:
    """Grafia atual de palavra com acento diferencial antigo (enlêvo → enlevo)."""
    if " " in palavra or "-" in palavra or palavra in _DIFERENCIAL_MANTIDO:
        return set()
    m = _DIFERENCIAL_1971.match(palavra)
    if not m:
        return set()
    return {m["antes"] + {"ê": "e", "ô": "o"}[m["v"]] + m["depois"]}


def plural_regular(palavra: str) -> set[str]:
    """Plural regular de substantivo simples (isbá → isbás, copeque → copeques)."""
    if " " in palavra or palavra.endswith(("ão", "s", "x")):
        return set()
    if palavra[-1] in "aeiouáéíóúâêô":
        return {palavra + "s"}
    if palavra[-1] in "rz":
        return {palavra + "es"}
    if palavra.endswith(("al", "ol", "ul")):
        return {palavra[:-1] + "is"}
    if palavra.endswith("m"):
        return {palavra[:-1] + "ns"}
    return set()
