"""Leitor StarDict mínimo para conferir o que a Fase 5 gerou, sem sdcv.

Lê .ifo, .idx, .syn (ou .syn.dz) e .dict.dz como o sdcv: busca binária no índice
ordenado pela comparação do StarDict (g_ascii_strcasecmp e, no empate, strcmp)
e, se a palavra não está no .idx, no .syn. Não reproduz a busca aproximada do
sdcv nem o tempo do KOReader no Kindle: serve para teste e medida relativa.
"""

from __future__ import annotations

import bisect
import gzip
import struct
from pathlib import Path


def ordem_stardict(palavra: bytes) -> tuple[bytes, bytes]:
    # bytes.lower() só mexe em A-Z, igual ao g_ascii_strcasecmp
    return palavra.lower(), palavra


def _ler(caminho: Path) -> bytes:
    dz = caminho.with_name(caminho.name + ".dz")
    if dz.exists():
        return gzip.decompress(dz.read_bytes())
    return caminho.read_bytes()


def _entradas(dados: bytes, tam_valor: int) -> list[tuple[bytes, bytes]]:
    saida, i = [], 0
    while i < len(dados):
        fim = dados.index(b"\0", i)
        saida.append((dados[i:fim], dados[fim + 1 : fim + 1 + tam_valor]))
        i = fim + 1 + tam_valor
    return saida


class LeitorStarDict:
    def __init__(self, ifo: Path) -> None:
        self.base = ifo.with_suffix("")
        linhas = ifo.read_text(encoding="utf-8").splitlines()
        if linhas[0] != "StarDict's dict ifo file":
            raise ValueError(f"{ifo} não é um .ifo")
        self.info = dict(l.split("=", 1) for l in linhas[1:] if "=" in l)
        bits = int(self.info.get("idxoffsetbits", "32"))
        fmt = ">QI" if bits == 64 else ">II"
        self.idx = [
            (p, struct.unpack(fmt, v))
            for p, v in _entradas(
                _ler(self.base.with_suffix(".idx")), struct.calcsize(fmt)
            )
        ]
        self._chaves = [ordem_stardict(p) for p, _ in self.idx]
        syn = self.base.with_suffix(".syn")
        self.syn = []
        if syn.exists() or syn.with_name(syn.name + ".dz").exists():
            self.syn = [
                (p, struct.unpack(">I", v)[0]) for p, v in _entradas(_ler(syn), 4)
            ]
        self._chaves_syn = [ordem_stardict(p) for p, _ in self.syn]
        self.dados = _ler(self.base.with_suffix(".dict"))

    @staticmethod
    def _iguais(lista, chaves, alvo: bytes):
        k = ordem_stardict(alvo)
        i = bisect.bisect_left(chaves, (k[0], b""))
        while i < len(lista) and chaves[i][0] == k[0]:
            if lista[i][0] == alvo:
                yield i, lista[i][1]
            i += 1

    def verbetes(self, palavra: str) -> list[tuple[str, str]]:
        """(cabeça do verbete, definição) cuja chave é exatamente `palavra`."""
        alvo = palavra.encode("utf-8")
        pos = {i for i, _ in self._iguais(self.idx, self._chaves, alvo)}
        pos |= {v for _, v in self._iguais(self.syn, self._chaves_syn, alvo)}
        saida = []
        for i in sorted(pos):
            cabeca, (off, tam) = self.idx[i]
            saida.append(
                (cabeca.decode("utf-8"), self.dados[off : off + tam].decode("utf-8"))
            )
        return saida

    def buscar(self, palavra: str) -> list[str]:
        return [d for _, d in self.verbetes(palavra)]

    def palavras(self) -> int:
        return int(self.info["wordcount"]) + int(self.info.get("synwordcount", "0"))
