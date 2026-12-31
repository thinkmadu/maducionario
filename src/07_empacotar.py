"""Fase 7: monta em dist/ os arquivos que vão para a página de versões.

- maducionario.zip: pasta do dicionário StarDict, com os créditos e as licenças;
- maducionario.koplugin.zip: plugin do KOReader, com a licença do código;
- SHA256SUMS: soma dos dois.

    uv run python src/07_empacotar.py
"""

from __future__ import annotations

import argparse
import hashlib
import zipfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
DIST = RAIZ / "dist"
PLUGIN = RAIZ / "plugins" / "maducionario.koplugin"
DICIONARIO = (".ifo", ".idx", ".dict.dz", ".syn")
LICENCAS = {
    "CREDITOS.md": RAIZ / "CREDITOS.md",
    "LICENCA-CC-BY-SA-4.0.txt": RAIZ / "LICENSES" / "CC-BY-SA-4.0.txt",
    "LICENCA-Apache-2.0.txt": RAIZ / "LICENSES" / "Apache-2.0.txt",
}


def zipar(destino: Path, pasta: str, arquivos: dict[str, Path]) -> None:
    with zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED) as z:
        for nome, origem in sorted(arquivos.items()):
            z.write(origem, f"{pasta}/{nome}")


def empacotar(dist: Path = DIST) -> list[Path]:
    origem = dist / "maducionario"
    dicionario = {f"maducionario{s}": origem / f"maducionario{s}" for s in DICIONARIO}
    faltando = [p.name for p in dicionario.values() if not p.exists()]
    if faltando:
        raise SystemExit(
            f"Falta {', '.join(faltando)}; rode src/05_export_stardict.py --cliticas"
        )
    pacotes = [dist / "maducionario.zip", dist / "maducionario.koplugin.zip"]
    zipar(pacotes[0], "maducionario", dicionario | LICENCAS)
    plugin = {p.name: p for p in PLUGIN.glob("*.lua")} | {"LICENSE": RAIZ / "LICENSE"}
    zipar(pacotes[1], PLUGIN.name, plugin)
    somas = [f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}" for p in pacotes]
    (dist / "SHA256SUMS").write_text("\n".join(somas) + "\n", encoding="utf-8")
    return pacotes


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dist", type=Path, default=DIST)
    for p in empacotar(ap.parse_args().dist):
        print(f"{p}: {p.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
