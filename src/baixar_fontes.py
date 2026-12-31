"""Baixa as quatro fontes abertas para data/raw/ e confere a soma SHA-256.

    uv run python src/baixar_fontes.py

Arquivo que já existe não é baixado de novo. Três fontes têm versão fixa: soma
diferente apaga o download e interrompe. O extrato do Wikcionário é regerado
pelo Kaikki de tempos em tempos no mesmo endereço, então a soma diferente ali só
gera aviso: o dicionário sai com verbetes mais novos que os da última versão.
"""

from __future__ import annotations

import hashlib
import sys
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from fontes import DICABERTO, KAIKKI, MORPHOBR, OWN, RAIZ, log

GITHUB = "https://github.com"
CRU = "https://raw.githubusercontent.com"
COMMIT_DA = "6506959f9bb7dcf4207e338df3ef895e692731f2"


@dataclass(frozen=True)
class Fonte:
    destino: Path
    url: str
    sha256: str
    fixa: bool = True


FONTES = (
    Fonte(
        KAIKKI,
        "https://kaikki.org/ptwiktionary/raw-wiktextract-data.jsonl.gz",
        "0990ec2517efca42cc04c3b854a46f28f3204ab5acd337f641c32c00dd45ddae",
        fixa=False,
    ),
    Fonte(
        DICABERTO,
        f"{CRU}/ambs/Dicionario-Aberto/{COMMIT_DA}/SQL/data-20151213.sql.xz",
        "a48a2f36d59815c44adf531b6453f7cc63998e2dfa48d25452d0be33affb6fa9",
    ),
    Fonte(
        MORPHOBR,
        f"{GITHUB}/LR-POR/MorphoBr/releases/download/v2026.11/morphobr.tsv.gz",
        "0a7fc8a15d59e0046a4a232725902f9a344224b33d4154134ad71e1ff264748c",
    ),
    Fonte(
        OWN,
        f"{GITHUB}/own-pt/openWordnet-PT/releases/download/v1.1.0/{OWN.name}",
        "e3ce20e76d1467fb3a430e6ca41521e041231d26639e30ffeba886caa2dfc5f1",
    ),
)


def baixar(fonte: Fonte) -> str:
    """Baixa uma fonte e devolve "existente", "baixada" ou "atualizada"."""
    if fonte.destino.exists():
        if fonte.fixa:
            with fonte.destino.open("rb") as f:
                soma_atual = hashlib.file_digest(f, "sha256").hexdigest()
            if soma_atual != fonte.sha256:
                raise ValueError(
                    f"soma SHA-256 inesperada em {fonte.destino}; apague o arquivo"
                    " e rode de novo"
                )
        return "existente"
    fonte.destino.parent.mkdir(parents=True, exist_ok=True)
    parcial = fonte.destino.with_name(fonte.destino.name + ".parcial")
    soma = hashlib.sha256()
    try:
        with (
            urllib.request.urlopen(fonte.url, timeout=60) as origem,
            parcial.open("wb") as saida,
        ):
            while bloco := origem.read(1 << 20):
                soma.update(bloco)
                saida.write(bloco)
        igual = soma.hexdigest() == fonte.sha256
        if fonte.fixa and not igual:
            raise ValueError(f"soma SHA-256 inesperada em {fonte.url}")
        parcial.replace(fonte.destino)
    finally:
        parcial.unlink(missing_ok=True)
    return "baixada" if igual else "atualizada"


def main() -> None:
    for fonte in FONTES:
        try:
            estado = baixar(fonte)
        except (OSError, ValueError) as erro:
            sys.exit(f"Falha ao baixar {fonte.destino.name}: {erro}")
        log(f"{fonte.destino.relative_to(RAIZ)}: {estado}")
        if estado == "atualizada":
            log("  versão mais nova que a da última compilação publicada; siga normal")


if __name__ == "__main__":
    main()
