# Teoria: o preço anda na direção do modelo até o jogo

Se um modelo sabe algo antes do mercado, o preço deve ir atrás dele até o jogo começar. Isso aparece com menos jogos do
que o lucro, porque não depende de quem ganhou. A ideia é de
[freshtoastman](https://github.com/freshtoastman/NBA-Machine-Learning-Sports-Betting), que mediu o modelo dele contra o
fechamento e não achou movimento a favor.

## Parte 1: Elo (decidido em 01/01/2027, não passa)

As regras abaixo foram escritas antes de cruzar modelo e preço, com uma diferença: não havia número mínimo de jogos, só os
que existiam. O começo 4 h antes foi acrescentado depois e é só descritivo.

| Elo, capturas de 21/11/2026 a 01/01/2027 | Jogos | Movimento a favor do modelo, em centavos (IC95) |
|---|---|---|
| **Principal: 12 h antes até perto do jogo** | 229 | **−0,11 (−0,65 a +0,46), z −0,4** |
| Discordância de 3 pontos ou mais | 156 | −0,04 (−0,66 a +0,64) |
| Discordância de 10 pontos ou mais | 35 | −1,00 (−2,40 a +0,47) |
| Começando 24 h antes | 213 | 0,00 (−0,80 a +0,81) |
| Valor final menos o custo, regra de 3 pontos | 114 | −1,86 (−2,63 a −0,96) |

- O Elo não antecipa o preço. Quem apostasse 12 h antes terminaria com algo que vale quase 2 centavos menos do que pagou,
  perto do custo de entrar (taxa mais meio spread).
- **O teste enxerga informação quando ela existe:** a P3 do estudo moneyball, que já conhece as lesões publicadas até
  90 min antes, deu +0,65 centavo (IC95 +0,19 a +1,09; z 2,8) em 214 jogos. Não é vantagem: 12 h antes, essa notícia ainda
  não existia.
- Para repetir, com os dados do `paper_log.csv`: `python estudos/preco_anda.py --elo`.

## Parte 2: fórmula com preço dos jogadores (pré-registro de 01/01/2027)

Escrito antes de cruzar qualquer previsão da sombra com a mudança do preço.

**Pergunta:** a previsão da sombra moneyball, gravada na hora em `data/sombra_moneyball.csv`, antecipa o preço?

- **Versão:** só `f897d71971`. Se os pesos mudarem, a contagem recomeça em outro registro.
- **Jogos:** os **400 primeiros** com preço inicial capturado a partir de 02/01/2027 00:00 UTC e com os dois preços abaixo.
- **Preço inicial:** captura mais próxima de 12 h antes do jogo, entre 8 e 16 h. Vale a previsão gravada nessa captura.
- **Preço final:** última captura entre 30 e 90 min antes. Preço é o meio do livro do mandante.
- **Medida principal:** mudança do preço com sinal positivo quando vai na direção do modelo, média por jogo. IC95 e z por
  bootstrap de dias inteiros (5.000).

**Antecipa o preço** se as três valerem: média acima de zero, **z ≥ 3**, e média positiva nas duas metades dos dias.

**Vale dinheiro** se, além disso, o valor final menos o custo de entrar 12 h antes (ask mais taxa) tiver IC95 todo acima de
zero nas apostas da regra de 3 pontos, com pelo menos 30 apostas.

**Só descritivo, não muda o veredito:** discordâncias de 3 e de 10 pontos, e começar 24 h ou 4 h antes.

**Uma decisão só:** antes dos 400 jogos o script mostra apenas a contagem. No ritmo atual, de 5 a 6 jogos por dia, isso
deve acontecer na segunda metade de março. Se a temporada regular acabar antes, continua na seguinte com a mesma versão.

### Limites conhecidos antes de rodar

- Com 400 jogos, z = 3 pede um movimento de cerca de 0,5 centavo. Um efeito real bem menor que 0,65 pode passar despercebido:
  reprovar quer dizer "não apareceu", não "é zero".
- Passar na primeira pergunta ainda não dá lucro. O custo de entrar fica perto de 1,8 centavo.
- A captura depende do PC ligado. Jogos sem preço de manhã ou perto do início ficam de fora.
- Este teste não muda o Elo, a sombra nem as contagens do `PROTOCOLO.md`.

## Resultado da parte 2

Ainda não rodado.
