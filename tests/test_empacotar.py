"""Pacotes da página de versões: conteúdo, licenças e somas."""

import hashlib
import importlib
import zipfile

import pytest

emp = importlib.import_module("07_empacotar")


def test_pacotes_levam_licencas_e_somas(tmp_path):
    pasta = tmp_path / "maducionario"
    pasta.mkdir()
    for s in emp.DICIONARIO:
        (pasta / f"maducionario{s}").write_bytes(b"x")
    dic, plugin = emp.empacotar(tmp_path)
    nomes = zipfile.ZipFile(dic).namelist()
    assert "maducionario/maducionario.ifo" in nomes
    assert "maducionario/CREDITOS.md" in nomes
    assert "maducionario/LICENCA-CC-BY-SA-4.0.txt" in nomes
    assert "maducionario/LICENCA-Apache-2.0.txt" in nomes
    assert set(zipfile.ZipFile(plugin).namelist()) == {
        "maducionario.koplugin/LICENSE",
        "maducionario.koplugin/_meta.lua",
        "maducionario.koplugin/main.lua",
    }
    somas = (tmp_path / "SHA256SUMS").read_text(encoding="utf-8").splitlines()
    assert somas[0] == f"{hashlib.sha256(dic.read_bytes()).hexdigest()}  {dic.name}"


def test_sem_dicionario_diz_o_que_falta(tmp_path):
    with pytest.raises(SystemExit, match=r"maducionario\.ifo"):
        emp.empacotar(tmp_path)
