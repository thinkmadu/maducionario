"""Testes rápidos dos leitores e das regras de grafia, sem tocar nos dumps."""

from fontes import chave, chave_sem_acento, desescapar, limpar_def, linhas_insert
from grafia import candidatos_modernos


def test_insert_mysql_com_escapes_e_null():
    sql = r"""INSERT  IGNORE INTO `word` VALUES (1,'a-d\'el-rei',2,NULL),(2,'<def>\nO mesmo que _besoiro_.\n</def>',0,-3);"""
    assert list(linhas_insert(sql)) == [
        [1, "a-d'el-rei", 2, None],
        [2, "<def>\nO mesmo que _besoiro_.\n</def>", 0, -3],
    ]


def test_parenteses_e_virgula_dentro_de_string_nao_quebram_tupla():
    sql = "INSERT INTO `t` VALUES (1,'Relativo (a), isto','x'),(2,'),(',NULL);"
    assert list(linhas_insert(sql)) == [
        [1, "Relativo (a), isto", "x"],
        [2, "),(", None],
    ]


def test_desescapar():
    assert desescapar(r"\"oi\" \\ \t") == '"oi" \\ \t'


def test_chaves():
    assert chave("  Garboso ") == "garboso"
    assert chave_sem_acento("Alvíçaras") == "alvicaras"
    assert limpar_def("\nO mesmo que _besoiro_.\n") == "O mesmo que besoiro."


def test_grafia_1913_gera_a_forma_atual():
    casos = {
        "alvíçaras": "alvíssaras",
        "pharmácia": "farmácia",
        "acção": "ação",
        "theatro": "teatro",
        "besoiro": "besouro",
        "portuguez": "portugues",
        "cellula": "celula",
    }
    for antiga, atual in casos.items():
        assert atual in candidatos_modernos(antiga), antiga


def test_grafia_nao_mexe_em_palavra_curta_com_z():
    assert candidatos_modernos("taz") == set()
    assert (
        "luz" not in candidatos_modernos("luz") and candidatos_modernos("luz") == set()
    )


def test_formas_pre_acordo():
    from grafia import formas_pre_acordo

    casos = {
        "ideia": "idéia",
        "heroico": "heróico",
        "jiboia": "jibóia",
        "voo": "vôo",
        "leem": "lêem",
        "cinquenta": "cinqüenta",
        "para": "pára",
    }
    for atual, antiga in casos.items():
        assert antiga in formas_pre_acordo(atual), atual
    assert formas_pre_acordo("feio") == set()
    assert formas_pre_acordo("céu") == set()


def test_formas_pt_eu():
    from grafia import formas_pt_eu

    assert formas_pt_eu("econômico") == {"económico"}
    assert formas_pt_eu("gênero") == {"género"}
    assert formas_pt_eu("bebê") == {"bebé"}
    assert formas_pt_eu("casa") == set()


def test_formas_pos_1971():
    from grafia import formas_pos_1971

    assert formas_pos_1971("enlêvo") == {"enlevo"}
    assert formas_pos_1971("sôbre") == {"sobre"} and formas_pos_1971("côr") == {"cor"}
    assert formas_pos_1971("adquiridôr") == {"adquiridor"}
    for mantida in ["iminência", "hipônimo", "albanês", "três", "pôde", "pôr", "têm"]:
        assert formas_pos_1971(mantida) == set(), mantida


def test_plural_regular():
    from grafia import plural_regular

    assert plural_regular("isbá") == {"isbás"} and plural_regular("copeque") == {
        "copeques"
    }
    assert plural_regular("samovar") == {"samovares"} and plural_regular("pud") == set()
    assert plural_regular("kvas") == set() and plural_regular("sertão") == set()
