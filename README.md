<h1 align="center">Maducionário</h1>

<p align="center"><strong>Dicionário gratuito de português para ler clássicos no KOReader, com flexões e grafia antiga.</strong></p>

<p align="center">
  <a href="https://github.com/thinkmadu/maducionario/actions/workflows/ci.yml"><img alt="CI" src="https://img.shields.io/github/actions/workflow/status/thinkmadu/maducionario/ci.yml?branch=main&style=flat&label=CI"></a>
  <a href="https://github.com/koreader/koreader"><img alt="KOReader v2026.07.1 ou mais novo" src="https://img.shields.io/badge/KOReader-v2026.07.1%2B-2E7D32?style=flat"></a>
  <a href="CREDITOS.md"><img alt="Dicionário: CC BY-SA 4.0" src="https://img.shields.io/badge/dicion%C3%A1rio-CC%20BY--SA%204.0-blue?style=flat"></a>
  <a href="LICENSE"><img alt="Código: MITNC-1.0" src="https://img.shields.io/badge/c%C3%B3digo-MITNC--1.0-blue?style=flat"></a>
</p>

<p align="center">
  <strong>Português</strong> · <a href="README.en.md" title="Read in English" aria-label="Read in English">English</a>
</p>

<p align="center">
  <a href="#-instalação">Instalação</a> ·
  <a href="#-o-que-ele-faz">O que ele faz</a> ·
  <a href="#-gerar-o-dicionário">Gerar o dicionário</a> ·
  <a href="#-limites">Limites</a> ·
  <a href="#-licença">Licença</a>
</p>

---

Você toca em "garboso" e o dicionário responde "Que tem garbo". O Maducionário responde também o que é garbo:

| Você toca em | Resposta |
|---|---|
| garboso | que apresenta garbo, elegância → **garbo**: elegância nos gestos ou nos modos, na apresentação |
| fitava-me | **fitar**: fixar a vista em |
| versta | Antiga medida itinerária russa, equivalente a 500 sájens, cerca de 1,07 km. |

São cerca de 173 mil verbetes, reunidos do Wikcionário, do Dicionário Aberto (Cândido de Figueiredo, 1913) e de um glossário próprio.

**Situação em 31/12/2026:** o dicionário está pronto e passa nos testes no computador, mas ainda não foi testado em um Kindle. Os arquivos para baixar entram na [página de versões](https://github.com/thinkmadu/maducionario/releases) depois desse teste. Até lá, dá para [gerar o dicionário](#-gerar-o-dicionário) no seu computador.

## 🚀 Instalação

O Maducionário funciona no [KOReader](https://koreader.rocks), um leitor de livros gratuito para Kindle, Kobo, PocketBook e Android. Ele **não** funciona no leitor original do Kindle.

### 1. Tenha o KOReader

Se você já usa o KOReader, confira se a versão é a v2026.07.1 ou mais nova e vá para o passo 2.

Se não usa, siga o [guia oficial de instalação](https://github.com/koreader/koreader/wiki) do seu aparelho.

> [!WARNING]
> No Kindle, o KOReader exige *jailbreak*, um desbloqueio não oficial. Nem todo modelo e versão de sistema aceita. Leia o guia inteiro antes de começar.

### 2. Baixe os arquivos

Na [página de versões](https://github.com/thinkmadu/maducionario/releases), baixe:

| Arquivo | O que é | Precisa? |
|---|---|---|
| `maducionario.zip` | O dicionário | Sim |
| `maducionario.koplugin.zip` | Botão para anotar as palavras que faltam | Opcional |

Descompacte os dois. Você terá as pastas `maducionario` e `maducionario.koplugin`.

### 3. Copie para o aparelho

1. Saia do KOReader. No Kindle, o computador só enxerga os arquivos com ele fechado.
2. Ligue o aparelho ao computador pelo cabo USB.
3. Abra a pasta `koreader` do aparelho. No Kindle, ela fica logo na entrada.
4. Copie a pasta `maducionario` **inteira** para `koreader/data/dict/`. Se a pasta `dict` não existir, crie.
5. Se quiser o botão, copie `maducionario.koplugin` para `koreader/plugins/`.
6. Ejete o aparelho antes de tirar o cabo.

No fim, deve ficar assim:

```text
koreader/
├── data/dict/maducionario/
│   ├── maducionario.dict.dz
│   ├── maducionario.idx
│   ├── maducionario.ifo
│   └── maducionario.syn
└── plugins/maducionario.koplugin/
    ├── _meta.lua
    └── main.lua
```

O dicionário ocupa cerca de 121 MB.

### 4. Ative e teste

1. Abra o KOReader e um livro.
2. Toque no topo da tela e abra o menu de busca (a lupa).
3. Entre em **Configurações do dicionário > Gerenciar dicionários**, marque **Maducionário** e deixe-o no topo da lista.
4. Volte ao livro e segure o dedo sobre uma palavra. A definição aparece numa janela.

### Se algo não funcionar

| O que acontece | O que fazer |
|---|---|
| O Maducionário não está na lista | Confira se os quatro arquivos estão em `koreader/data/dict/maducionario/`, sem outra pasta `maducionario` dentro, e reabra o KOReader |
| O botão do plugin não aparece | Abra **Configurações do dicionário > Personalizar botões** e ligue **Maducionário** |
| O plugin pede atualização | Atualize o KOReader para a v2026.07.1 ou mais nova |
| O computador não mostra o Kindle | Saia do KOReader por completo e ligue o cabo de novo |

## ✨ O que ele faz

- **Explica em vez de remeter.** Quando o verbete só aponta para outra palavra, a definição dela vem junto.
- **Encontra a forma que está no livro.** Conjugação, plural e pronome (*fê-lo*, *dir-se-ia*) levam ao verbete certo.
- **Aceita grafia antiga e de Portugal.** *Idéia*, *enlêvo* e *económico* também funcionam.
- **Conhece o vocabulário dos clássicos.** O glossário tem 50 termos russos, do Brasil do século XIX e do francês da época.
- **Aprende com a leitura.** O botão **Falta no Maducionário** ou **Verbete fraco** grava a palavra em `koreader/maducionario/pendentes.tsv`.

O plugin guarda também o título do livro e um trecho da frase. Tudo fica no aparelho: ele não usa a internet.

## 🔧 Gerar o dicionário

Só é preciso para quem quer mudar o dicionário. Você precisa de [Git](https://git-scm.com), [uv](https://docs.astral.sh/uv/), `make` e cerca de 2 GB de memória livre:

```bash
git clone https://github.com/thinkmadu/maducionario.git
cd maducionario
make tudo      # baixa as fontes (104 MB), gera, confere e empacota
```

O resultado fica em `dist/`, com os mesmos dois `.zip` da instalação. O Wikcionário muda com o tempo, então o número de verbetes pode variar um pouco.

Como as fontes são unidas, e por quê, está em [Como funciona](docs/como-funciona.md).

## 🚧 Limites

- **O tempo de resposta no Kindle ainda não foi medido.**
- **A conferência automática usa 201 palavras escolhidas à mão.** Todas passam, mas isso não prevê o acerto em um livro qualquer.
- **Parte das definições é de 1913.** Algumas soam antigas ou refletem preconceitos da época.
- **1,3% das definições ainda só remetem a outra palavra**, porque as fontes não trazem explicação melhor.
- **O glossário foi escrito com ajuda de IA.** O resto vem das fontes abertas, sem IA na geração. Achou um erro? [Abra uma issue](https://github.com/thinkmadu/maducionario/issues/new/choose).

## 🤝 Contribuir

Palavra que falta, definição errada ou código: veja o [guia de contribuição](CONTRIBUTING.md). Para falha de segurança, siga o [SECURITY.md](SECURITY.md).

## 🙏 Créditos

O dicionário existe graças ao [Wikcionário](https://pt.wiktionary.org), ao [Dicionário Aberto](https://dicionario-aberto.net), ao [MorphoBr](https://github.com/LR-POR/MorphoBr) e à [OpenWordnet-PT](https://github.com/own-pt/openWordnet-PT). Autoria, versões e licenças estão em [CREDITOS.md](CREDITOS.md).

## 📄 Licença

- **Dicionário e pasta `data/`:** [CC BY-SA 4.0](LICENSES/CC-BY-SA-4.0.txt). Pode copiar e adaptar, com crédito e a mesma licença.
- **Código e plugin:** [MITNC-1.0](LICENSE) (MIT + NO CLAUDE), código disponível (*source-available*), não *open source*. Dá direitos no estilo MIT a todos, menos à Anthropic e a quem age por ela.
