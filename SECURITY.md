# Segurança

## Relatar uma vulnerabilidade

Use o [relato privado do GitHub](https://github.com/thinkmadu/maducionario/security/advisories/new). Não abra issue pública com os detalhes.

Só a versão mais recente recebe correção.

## O que conta como vulnerabilidade aqui

O projeto baixa dados da internet, gera um dicionário e instala um plugin no aparelho. Importa o que permite:

- executar código no computador ou no aparelho por meio de um arquivo de dados;
- gravar fora das pastas do projeto ou fora de `koreader/maducionario/`;
- trocar o conteúdo de uma fonte de versão fixa sem a conferência acusar;
- fazer o plugin enviar para fora o que a pessoa lê.

## O que não é vulnerabilidade

- **O Wikcionário ser baixado mesmo com a soma diferente.** Ele é regerado no mesmo endereço, então a mudança é esperada e gera aviso.
- **O plugin gravar título e trecho da frase.** É a função dele, e o arquivo não sai do aparelho.
