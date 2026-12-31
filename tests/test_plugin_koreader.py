"""Testa o plugin maducionario.koplugin no LuaJIT (o mesmo motor do KOReader),
com os módulos do KOReader substituídos por stubs mínimos."""

from pathlib import Path

import pytest

luajit = pytest.importorskip("lupa.luajit21")

PLUGIN = (
    Path(__file__).resolve().parents[1]
    / "plugins"
    / "maducionario.koplugin"
    / "main.lua"
)

STUBS = r"""
local data_dir = ...
local eventos = { notificacoes = {}, infos = {}, viewers = {}, dialogos = {} }
local function mod(nome, valor) package.preload[nome] = function() return valor end end

mod("datastorage", { getDataDir = function() return data_dir end })
mod("ui/uimanager", {
  show = function(_, w) if w._tipo == "info" then table.insert(eventos.infos, w.text)
    elseif w._tipo == "viewer" then table.insert(eventos.viewers, w) end end,
  close = function() end,
  setDirty = function() end,
})
local function classe(tipo)
  return { new = function(_, o) o = o or {}; o._tipo = tipo; return o end }
end
mod("ui/widget/infomessage", classe("info"))
mod("ui/widget/textviewer", classe("viewer"))
local Input = { new = function(_, o)
  o.getInputText = function() return "parece\tmedida\nde distância" end
  o.onShowKeyboard = function() end
  table.insert(eventos.dialogos, o)
  return o
end }
mod("ui/widget/inputdialog", Input)
mod("ui/widget/notification", { SOURCE_ALWAYS_SHOW = 0x8000,
  notify = function(_, t) table.insert(eventos.notificacoes, t) end })
mod("ui/widget/container/widgetcontainer", { extend = function(_, o)
  o.__index = o
  o.new = function(cls, inst) return setmetatable(inst or {}, cls) end
  return o end })
mod("gettext", function(s) return s end)
-- lfs.attributes(p, "mode" | "size"), como no KOReader; nil se não existe.
mod("libs/libkoreader-lfs", { attributes = function(p, campo)
    local ok = os.execute('test -d "' .. p .. '"')
    local eh_pasta = ok == 0 or ok == true
    local f = not eh_pasta and io.open(p, "r")
    if not eh_pasta and not f then return nil end
    if campo == "size" then
      if eh_pasta then return 4096 end
      local tamanho = f:seek("end"); f:close(); return tamanho
    end
    if f then f:close() end
    return eh_pasta and "directory" or "file"
  end,
  mkdir = function(p) os.execute('mkdir -p "' .. p .. '"') end })
return eventos
"""


def novo_ambiente(tmp_path, com_api=True):
    lua = luajit.LuaRuntime(unpack_returned_tuples=True)
    eventos = lua.execute(STUBS, str(tmp_path))
    modulo = lua.execute(PLUGIN.read_text(encoding="utf-8"))
    estado = lua.eval("{}")
    ui = lua.eval("{}")
    ui.doc_props = lua.table(display_title="Gente pobre")
    ui.menu = lua.eval("{ registerToMainMenu = function() end }")
    ui.highlight = lua.eval(
        '{ getSelectedWordContext = function(_, n) return "os olhos\\tdele", "com ternura" end }'
    )
    if com_api:
        ui.dictionary = lua.eval(
            "function(e) return { addToDictButtons = function(_, spec) e.spec = spec end } end"
        )(estado)
    else:
        ui.dictionary = lua.eval("{}")
    plugin = modulo.new(modulo, lua.table(ui=ui))
    plugin.init(plugin)
    return lua, modulo, plugin, estado, eventos


def popup(lua, word, resultados, is_wiki=False):
    botao = lua.eval(
        # Imita o caminho de rótulo truncado do button.lua: setText refaz init(),
        # que roda text_func de novo se ele ainda existir.
        "{ text_func = function() return 'rotulo antigo' end,"
        " setText = function(self, t) self.texto = t;"
        " if self.text_func then self.texto = self.text_func() end end,"
        " disable = function(self) self.desligado = true end }"
    )
    tabela = lua.eval(
        "function(b) return { getButtonById = function(_, id) return b end } end"
    )(botao)
    res = lua.table(*[lua.table(dict=d, no_result=nr) for d, nr in resultados])
    return lua.table(
        word=word, lookupword=word, results=res, is_wiki=is_wiki, button_table=tabela
    ), botao


def linhas(tmp_path):
    return (
        (tmp_path / "maducionario" / "pendentes.tsv")
        .read_text(encoding="utf-8")
        .splitlines()
    )


def test_falta_grava_linha_com_contexto_e_cabecalho(tmp_path):
    lua, _, plugin, estado, eventos = novo_ambiente(tmp_path)
    plugin.onWordLookedUp(plugin, "fitava-me", "Gente pobre")
    p, botao = popup(lua, "fitava-me", [("DicAberto", False)])
    assert estado.spec.show_func(p) is True
    assert estado.spec.text_func() == "Falta no Maducionário"
    estado.spec.callback(p)
    ls = linhas(tmp_path)
    assert ls[0].split("\t") == [
        "quando",
        "consulta",
        "lema_popup",
        "motivo",
        "livro",
        "antes",
        "depois",
        "nota",
    ]
    campos = ls[1].split("\t")
    assert len(campos) == 8
    assert campos[1:8] == [
        "fitava-me",
        "fitava-me",
        "falta",
        "Gente pobre",
        "os olhos dele",
        "com ternura",
        "",
    ]
    assert botao.texto == "Salva ✓" and botao.desligado is True
    assert list(eventos.notificacoes.values()) == ["Salva para o Maducionário"]


def test_segundo_toque_nao_duplica_e_cabecalho_uma_vez(tmp_path):
    lua, _, _plugin, estado, _ = novo_ambiente(tmp_path)
    p, _ = popup(lua, "garbo", [])
    estado.spec.show_func(p)
    estado.spec.callback(p)
    estado.spec.callback(p)
    p2, _ = popup(lua, "estólido", [])
    estado.spec.show_func(p2)
    estado.spec.callback(p2)
    ls = linhas(tmp_path)
    assert len(ls) == 3 and ls[0].startswith("quando\t")


def test_verbete_fraco_quando_maducionario_respondeu(tmp_path):
    lua, _, _, estado, _ = novo_ambiente(tmp_path)
    p, _ = popup(lua, "garboso", [("DicAberto", False), ("Maducionário", False)])
    estado.spec.show_func(p)
    assert estado.spec.text_func() == "Verbete fraco"
    estado.spec.callback(p)
    assert linhas(tmp_path)[1].split("\t")[3] == "fraco"


def test_resultado_vazio_do_maducionario_conta_como_falta(tmp_path):
    lua, _, _, estado, _ = novo_ambiente(tmp_path)
    p, _ = popup(lua, "versta", [("Maducionário", True)])
    estado.spec.show_func(p)
    assert estado.spec.text_func() == "Falta no Maducionário"


def test_wikipedia_esconde_o_botao(tmp_path):
    lua, _, _, estado, _ = novo_ambiente(tmp_path)
    p, _ = popup(lua, "Gógol", [], is_wiki=True)
    assert estado.spec.show_func(p) is False


def test_toque_longo_grava_nota_limpa(tmp_path):
    lua, _, _, estado, eventos = novo_ambiente(tmp_path)
    p, _ = popup(lua, "versta", [])
    estado.spec.show_func(p)
    estado.spec.hold_callback(p)
    dialogo = eventos.dialogos[1]
    salvar = dialogo.buttons[1][2]
    salvar.callback()
    assert linhas(tmp_path)[1].split("\t")[7] == "parece medida de distância"


def test_contexto_de_outra_palavra_nao_vaza(tmp_path):
    lua, _, plugin, estado, _ = novo_ambiente(tmp_path)
    plugin.onWordLookedUp(plugin, "outra", "Livro X")
    p, _ = popup(lua, "tílburi", [])
    estado.spec.show_func(p)
    estado.spec.callback(p)
    campos = linhas(tmp_path)[1].split("\t")
    assert campos[4] == "" and campos[5] == "" and campos[6] == ""


def test_menu_conta_e_lista_mais_recente_primeiro(tmp_path):
    lua, _, plugin, estado, eventos = novo_ambiente(tmp_path)
    for w in ["alvíssaras", "tílburi"]:
        p, _ = popup(lua, w, [])
        estado.spec.show_func(p)
        estado.spec.callback(p)
    menu = lua.eval("{}")
    plugin.addToMainMenu(plugin, menu)
    item = menu.maducionario.sub_item_table[1]
    assert item.text_func() == "Palavras salvas (2)"
    item.callback()
    viewer = eventos.viewers[1]
    assert viewer.title == "Palavras salvas (2)"
    assert viewer.text.splitlines()[0].startswith("tílburi (falta) · ")


def test_sem_api_nao_registra_botao_e_avisa_no_menu(tmp_path):
    lua, _, plugin, estado, eventos = novo_ambiente(tmp_path, com_api=False)
    assert estado.spec is None
    menu = lua.eval("{}")
    plugin.addToMainMenu(plugin, menu)
    menu.maducionario.sub_item_table[1].callback()
    assert "Atualize" in eventos.infos[1]


def test_arquivo_vazio_recebe_cabecalho_e_contagem_certa(tmp_path):
    (tmp_path / "maducionario").mkdir()
    (tmp_path / "maducionario" / "pendentes.tsv").write_text("", encoding="utf-8")
    lua, _, plugin, estado, _ = novo_ambiente(tmp_path)
    p, _ = popup(lua, "sege", [])
    estado.spec.show_func(p)
    estado.spec.callback(p)
    assert linhas(tmp_path)[0].startswith("quando\t")
    menu = lua.eval("{}")
    plugin.addToMainMenu(plugin, menu)
    assert menu.maducionario.sub_item_table[1].text_func() == "Palavras salvas (1)"


def test_arquivo_sem_cabecalho_nao_perde_a_primeira_palavra(tmp_path):
    (tmp_path / "maducionario").mkdir()
    (tmp_path / "maducionario" / "pendentes.tsv").write_text(
        "2026-11-29T10:00:00\tliteira\tliteira\tfalta\tLivro\t\t\t\n", encoding="utf-8"
    )
    lua, _, plugin, _, _ = novo_ambiente(tmp_path)
    menu = lua.eval("{}")
    plugin.addToMainMenu(plugin, menu)
    assert menu.maducionario.sub_item_table[1].text_func() == "Palavras salvas (1)"
