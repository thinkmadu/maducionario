# Como contribuir

## Sugerir uma palavra ou correção

Não precisa saber programar. [Abra uma issue](https://github.com/thinkmadu/maducionario/issues/new/choose) com a palavra, a frase em que ela aparece e o que o dicionário respondeu. Cite só a frase, nunca um trecho longo do livro.

Erro que também está na fonte rende mais corrigido lá: o [Wikcionário](https://pt.wiktionary.org) aceita edição de qualquer pessoa.

## Mudar o código ou o glossário

### 1. Preparar

Você precisa de [uv](https://docs.astral.sh/uv/) e `make`.

```bash
uv sync --dev      # instala as dependências
make teste         # roda os testes
```

Sem o dicionário gerado, parte dos testes é pulada com aviso. Rode `make fontes dicionario` para rodar todos.

### 2. Fluxo

1. **Issue primeiro**, com um assunto só.
2. **Branch** a partir da `develop` atualizada, com o número da issue: `feat/12-termos-de-teatro`.
3. **Pull request para a `develop`**, com a CI verde.
4. **Merge** por quem mantém o projeto.

Nunca faça commit direto na `main` ou na `develop`.

### 3. Antes de enviar

```bash
make lint teste
```

Mudou uma regra ou o glossário? Rode também `make dicionario validar`.

### 4. Regras que não são estilo

| Regra | Por quê |
|---|---|
| Só entra texto de fonte com licença compatível com a CC BY-SA 4.0 | Copiar de dicionário comercial, como Houaiss, Aurélio, Michaelis ou Priberam, viola direito autoral |
| Verbete novo começa como `status: rascunho` e só vira `pronto` com definição conferida | Rascunho nunca chega ao leitor |
| Nenhum trecho do livro que você está lendo no commit | Pode ter direito autoral e revela a sua leitura |
| O nome do dicionário continua "Maducionário" no `.ifo` | O plugin procura esse nome |
| Contribuição ao glossário e a `data/` sai sob CC BY-SA 4.0; ao código, sob MITNC-1.0 | São as licenças do projeto |

### 5. Commits

Seguem o [Conventional Commits](https://www.conventionalcommits.org/pt-br/), com tipo em minúsculo e descrição em português:

```text
fix: encontra o plural de palavra terminada em "ão"

Closes #12
```

Mudou o `README.md`? Atualize o `README.en.md` no mesmo commit.

### 6. Uso de IA

Pode usar. Quem abre o pull request revisa tudo e responde pelo conteúdo. Definição escrita com IA precisa ser conferida em uma fonte citada no pull request. Commit, issue e pull request não levam assinatura de IA.
