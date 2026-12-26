# qa-marca

[English](README.en.md)

Confere uma peça contra o kit da marca e responde: aprovado, ou a lista de erros com o que corrigir.

    qa-marca peca.fig --kit minha-marca.zip          # ou a pasta do kit, ou o brand.yaml
    qa-marca peca.fig --kit minha-marca.zip --json   # relatório para outro sistema

Saída 0: aprovado. 1: há erro. 2: não deu para conferir (nunca trate como aprovado).

## Experimentar

Com o qa-marca instalado, na pasta do repositório:

    qa-marca exemplo/errada.fig --kit exemplo/padaria-aurora    # quatro erros, saída 1
    qa-marca exemplo/certa.fig  --kit exemplo/padaria-aurora    # APROVADO, saída 0

A Padaria Aurora é uma marca fictícia.

## Instalar

Precisa de Python 3.9 ou mais novo e de Node. Testado no macOS e no Linux; no Windows ainda não.

    npm install -g @open-pencil/cli@0.19.0      # o leitor de .fig
    python3 -m venv ~/qa-marca-venv
    ~/qa-marca-venv/bin/pip install .             # ou o qa-marca.zip

Depois: `~/qa-marca-venv/bin/qa-marca peca.fig --kit minha-marca.zip --json`.
Se o `openpencil` não estiver no PATH, aponte com a variável `QA_MARCA_OPENPENCIL`.

## O que confere

- Sempre: cores dentro da paleta, cor proibida (HEX citado numa restrição; se ele também está na paleta e a restrição
  diz "nunca", "não" ou "evitar", sai aviso para conferir o uso), scrim (opacidade, altura, curva),
  bloco sólido sobre a foto, story com foto fora da tela cheia, contraste WCAG AA de cada texto sobre a foto real.
- Só se o kit declarar: tamanho e margem do logo, margem do texto, respiro, foto sangrada, faixa sólida.

As regras da marca são restrições do kit (formato Sotaque) com `check`, `value` e `hint`; a lista está em
`src/qamarca/kit.py` (`CHECKS`). Fração vai de 0 a 1 (24% = `0.24`); valor fora disso ou chave digitada errada
recusa o kit.

```yaml
restrictions:
- {id: qa-logo, name: Logo até 24% da largura, check: logo_max_width, value: "0.24"}
- {id: qa-margem, name: Texto a 48 px da borda, check: text_min_margin, value: "48"}
```

`--descartar _ANTERIOR` deixa fora a versão velha: página, ou camada direto na página (ou numa seção), com a marca
como palavra no começo ou no fim do nome, ou abrindo um parêntese. Camada dentro de uma lâmina é conferida, porque sai na arte.
`--ignorar NOME` tira a camada de todas as conferências. Sem Pillow ou com o export falhando a peça não
passa (saída 2); `--sem-contraste` mede o resto e anota que o contraste não foi medido.

## Relatório para outro sistema

`--json` devolve `peca`, `sha`, `kit`, `ok` e `achados` (cada um com `nivel`, `codigo`, `camada`, `mensagem` e
`corrigir`). Na Torre Studio, envie esse resultado no campo `qa` junto da etapa `peca_pronta`, ou anexe o arquivo no
job, em "Enviar relatório do qa-marca".

## Limites

- Lê peças `.fig` pelo CLI `openpencil`. Outro formato precisa de um leitor que entregue a lista de camadas (`regras.py`).
- Regras de layout valem para lâminas de 1080 px de largura, também em altura fora dos formatos usuais. Submarca é o
  kit `marca-nome` ou o que declara `brand.parent`; no caminho da peça, o nome dela precisa aparecer como palavra.
- Contraste: o fundo é medido onde as letras caem (com 2 px de folga), não na caixa inteira, e cada tinta de um texto
  de várias cores onde as dela caem. O degradê é medido ponto a ponto: reprova quando mais da metade das letras fica
  abaixo do mínimo (uma ponta fraca vira aviso). Letras cobertas ou cortadas saem com aviso. Um `IMAGEM_A_GERAR`
  só rebaixa a aviso o texto que está sobre ele.
- Texto preenchido com imagem sai como aviso: o contraste dele não é medido. Convenções de nome: `LOGO…`, `FOTO…`, `IMAGEM_A_GERAR`,
  página `KIT` para componentes.

Testes: `python3 -m unittest discover tests`

## Licença

Programa sob [AGPL-3.0](LICENSE). Os arquivos de `exemplo/`, sob [MIT](exemplo/LICENSE). O formato do kit é o do
Sotaque. Para contribuir, veja [CONTRIBUTING.md](CONTRIBUTING.md).
