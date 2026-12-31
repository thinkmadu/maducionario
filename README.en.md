<h1 align="center">Maducionário</h1>

<p align="center"><strong>Free Portuguese dictionary for reading classics in KOReader, with inflections and old spelling.</strong></p>

<p align="center">
  <a href="https://github.com/thinkmadu/maducionario/actions/workflows/ci.yml"><img alt="CI" src="https://img.shields.io/github/actions/workflow/status/thinkmadu/maducionario/ci.yml?branch=main&style=flat&label=CI"></a>
  <a href="https://github.com/koreader/koreader"><img alt="KOReader v2026.07.1 or newer" src="https://img.shields.io/badge/KOReader-v2026.07.1%2B-2E7D32?style=flat"></a>
  <a href="CREDITOS.md"><img alt="Dictionary: CC BY-SA 4.0" src="https://img.shields.io/badge/dictionary-CC%20BY--SA%204.0-blue?style=flat"></a>
  <a href="LICENSE"><img alt="Code: MITNC-1.0" src="https://img.shields.io/badge/code-MITNC--1.0-blue?style=flat"></a>
</p>

<p align="center">
  <a href="README.md" title="Ler em português" aria-label="Ler em português">Português</a> · <strong>English</strong>
</p>

<p align="center">
  <a href="#-installation">Installation</a> ·
  <a href="#-what-it-does">What it does</a> ·
  <a href="#-build-the-dictionary">Build it</a> ·
  <a href="#-limits">Limits</a> ·
  <a href="#-license">License</a>
</p>

---

You tap "garboso" and the dictionary says "Que tem garbo" (having *garbo*). Maducionário also tells you what *garbo* means:

| You tap | Answer (definitions are in Portuguese) |
|---|---|
| garboso | que apresenta garbo, elegância → **garbo**: elegância nos gestos ou nos modos, na apresentação |
| fitava-me | **fitar**: fixar a vista em |
| versta | Antiga medida itinerária russa, equivalente a 500 sájens, cerca de 1,07 km. |

It has about 173,000 entries from the Portuguese Wiktionary, Dicionário Aberto (Cândido de Figueiredo, 1913) and its own glossary.

**Status on 2026-12-31:** the dictionary is ready and passes its tests on a computer, but it has not been tested on a Kindle yet. Downloads will appear on the [releases page](https://github.com/thinkmadu/maducionario/releases) after that test. Until then, you can [build the dictionary](#-build-the-dictionary) yourself.

## 🚀 Installation

Maducionário works in [KOReader](https://koreader.rocks), a free book reader for Kindle, Kobo, PocketBook and Android. It does **not** work in the Kindle's own reader.

### 1. Get KOReader

If you already use KOReader, check that it is v2026.07.1 or newer and go to step 2.

If you don't, follow the [official installation guide](https://github.com/koreader/koreader/wiki) for your device.

> [!WARNING]
> On a Kindle, KOReader requires a jailbreak, which is an unofficial unlock. Not every model and firmware accepts it. Read the whole guide before you start.

### 2. Download the files

From the [releases page](https://github.com/thinkmadu/maducionario/releases), download:

| File | What it is | Required? |
|---|---|---|
| `maducionario.zip` | The dictionary | Yes |
| `maducionario.koplugin.zip` | Button that saves missing words | Optional |

Unzip both. You will get the folders `maducionario` and `maducionario.koplugin`.

### 3. Copy them to the device

1. Exit KOReader. On a Kindle, the computer only sees the files when it is closed.
2. Connect the device to the computer with a USB cable.
3. Open the device's `koreader` folder. On a Kindle, it is at the top level.
4. Copy the **whole** `maducionario` folder to `koreader/data/dict/`. Create the `dict` folder if it does not exist.
5. If you want the button, copy `maducionario.koplugin` to `koreader/plugins/`.
6. Eject the device before unplugging it.

It should end up like this:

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

The dictionary takes about 121 MB.

### 4. Turn it on and test it

1. Open KOReader and a book.
2. Tap the top of the screen and open the search menu (magnifying glass).
3. Go to **Dictionary settings > Manage dictionaries**, tick **Maducionário** and keep it at the top of the list.
4. Go back to the book and hold your finger on a word. The definition opens in a window.

### If something goes wrong

| What happens | What to do |
|---|---|
| Maducionário is not in the list | Check that the four files are in `koreader/data/dict/maducionario/`, with no second `maducionario` folder inside, and reopen KOReader |
| The plugin button does not show | Open **Dictionary settings > Customize buttons** and turn on **Maducionário** |
| The plugin asks for an update | Update KOReader to v2026.07.1 or newer |
| The computer does not show the Kindle | Exit KOReader completely and reconnect the cable |

## ✨ What it does

- **Explains instead of redirecting.** When an entry only points to another word, that word's definition comes along.
- **Finds the form printed in the book.** Conjugations, plurals and attached pronouns (*fê-lo*, *dir-se-ia*) lead to the right entry.
- **Accepts old and European spelling.** *Idéia*, *enlêvo* and *económico* work too.
- **Knows the vocabulary of the classics.** The glossary has 50 terms from Russia, 19th-century Brazil and the French of the time.
- **Learns from your reading.** The **Falta no Maducionário** (missing) or **Verbete fraco** (weak entry) button saves the word to `koreader/maducionario/pendentes.tsv`.

The plugin also saves the book title and a piece of the sentence. Everything stays on the device: it does not use the internet.

## 🔧 Build the dictionary

Only needed if you want to change the dictionary. You need [Git](https://git-scm.com), [uv](https://docs.astral.sh/uv/), `make` and about 2 GB of free memory:

```bash
git clone https://github.com/thinkmadu/maducionario.git
cd maducionario
make tudo      # downloads the sources (104 MB), builds, checks and packages
```

The result is in `dist/`, with the same two `.zip` files used in the installation. Wiktionary changes over time, so the number of entries may vary slightly.

How the sources are merged, and why, is in [Como funciona](docs/como-funciona.md) (in Portuguese).

## 🚧 Limits

- **Lookup time on a Kindle has not been measured yet.**
- **The automatic check uses 201 hand-picked words.** All of them pass, but that does not predict accuracy in any given book.
- **Some definitions are from 1913.** They may sound dated or reflect the prejudices of the time.
- **1.3% of the definitions still only point to another word**, because the sources offer nothing better.
- **The glossary was written with AI assistance.** Everything else comes from the open sources, with no AI in the build. Found a mistake? [Open an issue](https://github.com/thinkmadu/maducionario/issues/new/choose).

## 🤝 Contributing

Missing word, wrong definition or code: see the [contribution guide](CONTRIBUTING.md). For security problems, follow [SECURITY.md](SECURITY.md). Both are in Portuguese.

## 🙏 Credits

This dictionary exists thanks to the [Portuguese Wiktionary](https://pt.wiktionary.org), [Dicionário Aberto](https://dicionario-aberto.net), [MorphoBr](https://github.com/LR-POR/MorphoBr) and [OpenWordnet-PT](https://github.com/own-pt/openWordnet-PT). Authors, versions and licenses are in [CREDITOS.md](CREDITOS.md).

## 📄 License

- **Dictionary and `data/` folder:** [CC BY-SA 4.0](LICENSES/CC-BY-SA-4.0.txt). You may copy and adapt it, with credit and under the same license.
- **Code and plugin:** [MITNC-1.0](LICENSE) (MIT + NO CLAUDE), source-available, not open source. It grants MIT-style rights to everyone except Anthropic and those acting for it.
