--[[--
Maducionário: botão no popup do dicionário que grava a palavra consultada
em koreader/maducionario/pendentes.tsv, com motivo, livro e contexto.

Requer KOReader com ReaderDictionary:addToDictButtons (v2026.07.1 ou mais nova).

@module koplugin.maducionario
--]]--

local DataStorage = require("datastorage")
local InfoMessage = require("ui/widget/infomessage")
local InputDialog = require("ui/widget/inputdialog")
local Notification = require("ui/widget/notification")
local TextViewer = require("ui/widget/textviewer")
local UIManager = require("ui/uimanager")
local WidgetContainer = require("ui/widget/container/widgetcontainer")
local lfs = require("libs/libkoreader-lfs")

local NOME_DICIONARIO = "Maducionário"
local BOTAO_ID = "maducionario"
local CABECALHO = "quando\tconsulta\tlema_popup\tmotivo\tlivro\tantes\tdepois\tnota\n"
local N_CAMPOS = 8

local Maducionario = WidgetContainer:extend{
    name = "maducionario",
}

Maducionario.pasta = DataStorage:getDataDir() .. "/maducionario"
Maducionario.arquivo = Maducionario.pasta .. "/pendentes.tsv"

-- Tabulação, quebra de linha e outros caracteres de controle quebrariam o TSV: viram espaço.
function Maducionario.limpar(texto)
    if texto == nil then return "" end
    texto = tostring(texto):gsub("%c+", " ")
    return (texto:gsub("^%s+", ""):gsub("%s+$", ""))
end

-- "falta" quando nenhum resultado veio do Maducionário; "fraco" quando veio.
function Maducionario.motivo(dict_popup)
    for _, r in ipairs(dict_popup.results or {}) do
        if r.dict == NOME_DICIONARIO and not r.no_result then
            return "fraco"
        end
    end
    return "falta"
end

function Maducionario.rotulo(motivo)
    return motivo == "fraco" and "Verbete fraco" or "Falta no Maducionário"
end

function Maducionario:init()
    if self.ui.menu then
        self.ui.menu:registerToMainMenu(self)
    end
    if not (self.ui.dictionary and self.ui.dictionary.addToDictButtons) then
        self.sem_api = true
        return
    end
    self:registrarBotao()
end

-- O contexto da seleção pode sumir antes do toque no botão: guardo na consulta.
function Maducionario:onWordLookedUp(word, title)
    local antes, depois
    if self.ui.highlight and self.ui.highlight.getSelectedWordContext then
        antes, depois = self.ui.highlight:getSelectedWordContext(15)
    end
    self.ultima = { word = word, livro = title, antes = antes, depois = depois }
end

function Maducionario:registrarBotao()
    self.ui.dictionary:addToDictButtons({
        id = BOTAO_ID,
        menu_text = NOME_DICIONARIO,
        font_bold = false,
        auto_row_style_width_min_row_size = 2,
        auto_row_style_width_ratio = 0.7,
        show_func = function(dict_popup)
            if dict_popup.is_wiki then return false end
            -- O KOReader chama text_func sem argumento (button.lua): o rótulo
            -- é calculado aqui, logo antes de o botão ser montado.
            dict_popup._maducionario_motivo = self.motivo(dict_popup)
            self._rotulo_atual = self.rotulo(dict_popup._maducionario_motivo)
            return true
        end,
        text_func = function()
            return self._rotulo_atual or self.rotulo("falta")
        end,
        callback = function(dict_popup)
            self:salvarDoPopup(dict_popup, nil)
        end,
        hold_callback = function(dict_popup)
            self:pedirNota(dict_popup)
        end,
    })
end

function Maducionario:montarLinha(dict_popup, nota)
    local consulta = dict_popup.word or dict_popup.lookupword
    local ctx = (self.ultima and self.ultima.word == consulta) and self.ultima or {}
    local livro = ctx.livro
        or (dict_popup.ui and dict_popup.ui.doc_props and dict_popup.ui.doc_props.display_title)
    local campos = {
        os.date("%Y-%m-%dT%H:%M:%S"),
        consulta,
        dict_popup.lookupword,
        dict_popup._maducionario_motivo or self.motivo(dict_popup),
        livro,
        ctx.antes,
        ctx.depois,
        nota,
    }
    for i = 1, N_CAMPOS do
        campos[i] = self.limpar(campos[i])
    end
    return table.concat(campos, "\t") .. "\n"
end

-- Só acrescenta e fecha a cada linha: desligar o Kindle não corrompe o que já existe.
function Maducionario:gravar(linha)
    if lfs.attributes(self.pasta, "mode") ~= "directory" then
        lfs.mkdir(self.pasta)
    end
    -- Arquivo vazio (bateria acabou entre abrir e escrever) também recebe cabeçalho.
    local novo = (lfs.attributes(self.arquivo, "size") or 0) == 0
    local f, erro = io.open(self.arquivo, "a")
    if not f then return false, erro end
    if novo then f:write(CABECALHO) end
    f:write(linha)
    f:close()
    return true
end

function Maducionario:salvarDoPopup(dict_popup, nota)
    if dict_popup._maducionario_salva then return end
    local ok, erro = self:gravar(self:montarLinha(dict_popup, nota))
    if not ok then
        UIManager:show(InfoMessage:new{ text = "Não consegui salvar: " .. tostring(erro) })
        return
    end
    dict_popup._maducionario_salva = true
    Notification:notify("Salva para o Maducionário", Notification.SOURCE_ALWAYS_SHOW)
    local botao = dict_popup.button_table and dict_popup.button_table:getButtonById(BOTAO_ID)
    if botao then
        -- Com rótulo truncado, setText refaz init() e rodaria text_func de novo.
        botao.text_func = nil
        botao:setText("Salva ✓", botao.width)
        botao:disable()
        UIManager:setDirty(dict_popup, function() return "ui", botao.dimen end)
    end
end

function Maducionario:pedirNota(dict_popup)
    if dict_popup._maducionario_salva then return end
    local dialogo
    dialogo = InputDialog:new{
        title = "Nota para " .. tostring(dict_popup.word or dict_popup.lookupword),
        input_hint = "ex.: parece medida de distância",
        buttons = {{
            { text = "Cancelar", id = "close", callback = function() UIManager:close(dialogo) end },
            { text = "Salvar", is_enter_default = true, callback = function()
                local nota = dialogo:getInputText()
                UIManager:close(dialogo)
                self:salvarDoPopup(dict_popup, nota)
            end },
        }},
    }
    UIManager:show(dialogo)
    dialogo:onShowKeyboard()
end

function Maducionario:lerPendentes()
    local f = io.open(self.arquivo, "r")
    if not f then return {} end
    local linhas = {}
    for linha in f:lines() do
        table.insert(linhas, linha)
    end
    f:close()
    if linhas[1] and linhas[1]:sub(1, 7) == "quando\t" then
        table.remove(linhas, 1) -- cabeçalho
    end
    return linhas
end

function Maducionario:mostrarPendentes()
    local linhas = self:lerPendentes()
    local itens = {}
    for i = #linhas, 1, -1 do -- mais recente primeiro
        local quando, consulta, _, motivo, livro = linhas[i]:match("^([^\t]*)\t([^\t]*)\t([^\t]*)\t([^\t]*)\t([^\t]*)")
        if consulta then
            table.insert(itens, string.format("%s (%s) · %s · %s", consulta, motivo, livro, quando:sub(1, 10)))
        end
    end
    UIManager:show(TextViewer:new{
        title = string.format("Palavras salvas (%d)", #itens),
        text = #itens > 0 and table.concat(itens, "\n") or "Nenhuma palavra salva ainda.",
    })
end

function Maducionario:addToMainMenu(menu_items)
    menu_items.maducionario = {
        text = NOME_DICIONARIO,
        sorting_hint = "more_tools", -- Ferramentas > Mais ferramentas
        sub_item_table = {
            {
                text_func = function()
                    return string.format("Palavras salvas (%d)", #self:lerPendentes())
                end,
                keep_menu_open = true,
                callback = function()
                    if self.sem_api then
                        UIManager:show(InfoMessage:new{
                            text = "Este KOReader não tem a API de botões do dicionário. Atualize para a v2026.07.1 ou mais nova.",
                        })
                        return
                    end
                    self:mostrarPendentes()
                end,
            },
        },
    }
end

return Maducionario
