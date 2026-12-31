"""Download das fontes, com file:// no lugar da rede."""

import hashlib

import pytest

import baixar_fontes as bf


@pytest.fixture
def origem(tmp_path):
    arq = tmp_path / "origem.bin"
    arq.write_bytes(b"verbetes")
    return arq


def fonte(origem, tmp_path, sha=None, fixa=True):
    sha = sha or hashlib.sha256(origem.read_bytes()).hexdigest()
    return bf.Fonte(tmp_path / "raw" / "f.bin", origem.as_uri(), sha, fixa)


def test_baixa_e_nao_baixa_de_novo(origem, tmp_path):
    f = fonte(origem, tmp_path)
    assert bf.baixar(f) == "baixada"
    assert f.destino.read_bytes() == b"verbetes"
    assert bf.baixar(f) == "existente"


def test_soma_errada_em_fonte_fixa_nao_deixa_arquivo(origem, tmp_path):
    f = fonte(origem, tmp_path, sha="0" * 64)
    with pytest.raises(ValueError, match="SHA-256"):
        bf.baixar(f)
    assert list(f.destino.parent.iterdir()) == []


def test_soma_diferente_no_wikcionario_so_avisa(origem, tmp_path):
    f = fonte(origem, tmp_path, sha="0" * 64, fixa=False)
    assert bf.baixar(f) == "atualizada"
    assert f.destino.exists()


def test_fonte_fixa_trocada_no_disco_e_recusada(origem, tmp_path):
    f = fonte(origem, tmp_path)
    bf.baixar(f)
    f.destino.write_bytes(b"adulterado")
    with pytest.raises(ValueError, match="SHA-256"):
        bf.baixar(f)
