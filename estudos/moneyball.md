# Teoria: precificar jogadores (moneyball) e variantes de fórmula

## Pré-registro (escrito em 31/12/2026, antes de medir qualquer log loss)

**Pergunta:** somar o preço de cada jogador que deve jogar, ou trocar a fórmula do time, melhora
o log loss do Elo atual? E sobra alguma informação além do preço da Polymarket?

Estas regras foram escritas antes do resultado, mas entraram no git no mesmo commit que ele.

De onde vieram as ideias:

- preço por jogador: "Estimated RAPTOR", de [Neil Paine](https://github.com/Neil-Paine-1/NBA-elo);
- minutos esperados e relatório de lesões: medidos em
  [Legit-NBA-Predictions](https://github.com/wippa-studios/Legit-NBA-Predictions/blob/master/docs/availability_block.md);
- camada logística sobre o Elo: [peterliu973/nba-sportsbet](https://github.com/peterliu973/nba-sportsbet);
- ridge com peso recente: [kshreyan](https://github.com/kshreyan/epl-2026-27-predictor/pull/17).

### Dados

- Box score por jogador: releases públicos `espn_nba_player_boxscores` do
  [sportsdataverse-data](https://github.com/sportsdataverse/sportsdataverse-data) (CC-BY-4.0),
  de 2017-18 até hoje, com playoffs.
- Relatório oficial de lesões com horário de cada versão: `nba_stats_injury_report`, mesma origem.
- Nada disso vai para o repositório: fica em `data/cache/players/`. Os
  [termos da NBA](https://www.nba.com/termsofuse) restringem o uso das estatísticas em apostas; isto é só estudo.

### Como um jogador é precificado

1. **Taxas por 100 posses** (pontos, tentativas, assistências, perdas, rebotes, roubos, tocos, faltas) só com
   jogos de dias anteriores, com meia-vida de 40 jogos do próprio jogador.
2. **Preço** = "Estimated RAPTOR" só de box score (Neil Paine, coeficientes publicados), em pontos por 100 posses.
3. **Amostra pequena:** mistura com 400 minutos de um jogador de reposição (−2,5).
4. **Minutos esperados:** 60% da média dos últimos 5 jogos em que jogou + 40% da média longa.
5. **Chance de jogar, sem lesões:** fração dos últimos 5 jogos do time em que ele entrou.
6. **Chance de jogar, com lesões:** última versão do relatório oficial publicada até **90 min antes** do jogo.
   Out 0, Doubtful 0,05, Questionable 0,5, Probable 0,9, Available 0,9. Fora da lista: igual ao item 5.
7. **Time** = soma de preço × minutos, com os minutos ajustados para 240 (teto de 40 por jogador; o que faltar é
   de jogador de reposição).

Nunca entra quem de fato jogou nem os minutos de fato jogados naquele jogo.

### Variantes (família fechada; todas aparecem no resultado)

Toda variante, menos a V0, é uma regressão logística treinada só nas 3 temporadas anteriores à avaliada.

| Nome | O que entra |
|---|---|
| V0 | Elo atual, sem mudança (referência) |
| V1 | Elo recalibrado + back-to-back de cada lado separado |
| V2 | Rating de margem por ridge com peso recente (meia-vida 60 dias, lambda 7,7) + back-to-back |
| V3 | V1 + V2 |
| C1 | V3 + minutos perdidos por lesão, sem preço (controle: conta minutos, não qualidade) |
| P1 | Só jogadores, sem lesões, + back-to-back |
| P2 | Só jogadores, com lesões, + back-to-back |
| P3 | V3 + jogadores (nível) + efeito das lesões em preço |
| P4 | P3 + saldo (+/-) por 100 posses de cada jogador, encolhido com 3.000 minutos |

### Medida e critério

- **Principal:** log loss pareado contra a V0, nos jogos de temporada regular de 2021-22 até hoje, cada temporada
  prevista só com as anteriores. IC95 e z por bootstrap (2.000).
- **Passa** se: |z| > 3 (acima do Bonferroni de 8 comparações, 2,73) **e** a melhora tem o mesmo sinal em
  2025-26 + 2026-27 somadas.
- **Preço vale mais que contar minutos?** P3 contra C1, mesmo critério.
- **Contra o mercado (o que importa para dinheiro):** nos jogos com preço da Polymarket, a melhor variante aprovada
  entra numa mistura logística com o preço. O peso é ajustado em 2025-26 e avaliado em 2026-27. Só há vantagem se a
  mistura ganhar do preço com o IC95 todo do lado bom.

### Limites conhecidos antes de rodar

- Os parâmetros do Elo atual foram ajustados em 2019-2024, o que **favorece a V0** em parte da amostra.
- Os coeficientes do Estimated RAPTOR usaram 2014-2023: teste limpo da cadeia inteira só de 2023-24 em diante.
- 2025-26 e 2026-27 já foram vistas em estudos anteriores (Elo, jetlag), nunca com jogadores.
- Uma variante aprovada **não** entra no teste em papel atual: seria versão nova, com contagem do zero (`PROTOCOLO.md`).

## Resultado

Rodado em 31/12/2026, uma vez, com as regras acima.

**Contra o Elo: P3 PASSA.** Precificar os jogadores melhora o log loss. **Contra a Polymarket: não há vantagem.**

6.642 jogos de 2021-22 até hoje, cada temporada prevista só com as anteriores. Diferença contra a V0 em
milésimos de log loss (negativo = melhor):

| Variante | Log loss | Diferença [IC95] | z | 2025-26 + 2026-27 (1.722 jogos) | Veredito |
|---|---|---|---|---|---|
| V0 Elo atual | 0,6165 | | | | |
| V1 Elo recalibrado | 0,6180 | +1,5 [+0,7; +2,4] | +3,6 | +1,6 | não passa (piora) |
| V2 ridge | 0,6174 | +1,0 [−1,1; +3,2] | +0,9 | −0,2 | não passa |
| V3 Elo + ridge | 0,6169 | +0,4 [−0,9; +1,8] | +0,6 | −0,6 | não passa |
| C1 V3 + minutos perdidos | 0,6118 | −4,6 [−7,2; −1,9] | −3,4 | −4,0 | passa |
| P1 só jogadores | 0,6255 | +9,0 [+3,4; +14,6] | +3,0 | +14,6 | não passa (piora) |
| P2 só jogadores, com lesões | 0,6172 | +0,7 [−5,6; +7,1] | +0,2 | +7,4 | não passa |
| **P3 time + jogadores + lesões** | **0,6047** | **−11,8 [−15,7; −7,5]** | **−5,5** | **−12,3 [−20,3; −4,6]** | **passa** |
| P4 P3 + saldo (+/-) | 0,6053 | −11,2 [−15,6; −6,7] | −4,9 | −8,1 | passa, mas não é melhor que P3 |

- P3 melhora nas **seis** temporadas (−8,7 a −14,1).
- **O preço do jogador vale mais que contar minutos:** P3 contra C1, −7,1 [−11,1; −3,2], z −3,5; em 2025-27, −8,2.
- P3 está calibrada: em nenhuma faixa com 50 jogos ou mais o erro passa de 3 pontos.

**Contra o mercado (1.686 jogos com preço):** log loss do mercado 0,5771, P3 0,5897, Elo atual 0,6015. O modelo
fechou quase metade da distância, mas ainda perde por 12,6 [+6,1; +19,2]. Na mistura, o peso do modelo sai −0,09
(zero, na prática), e a mistura não ganha do preço em 2026-27: +0,3 [−1,2; +1,8], n = 456.

### Auditoria de vazamento

- Estraguei todos os placares, estatísticas e escalações a partir de um dia, em três datas: as features daquele dia
  mudaram 0,0. As dos jogos seguintes mudaram, como deviam. Virou teste em `tests/test_moneyball.py`.
- Com o relatório de lesões de 24 h antes, o ganho continua: −9,4 [−13,0; −5,8]. Com 6 h, −10,9. Com 15 min, −12,5.

### Exploratório (feito depois do resultado, não decide nada)

- De onde vem o ganho: sem as lesões, −4,7; sem o nível dos jogadores, −5,6. As duas partes juntas, −11,8.
- Com o ridge e os jogadores, o Elo fica sem peso: tirá-lo dá −11,9.
- Regra de aposta de 3 pontos nos jogos com preço: P3 dá ROI −11,7% [−20,7; −1,9] em 776 apostas; o Elo, −14,8%.

### Leitura

A teoria moneyball está certa para **prever melhor**. Ela não dá dinheiro contra a Polymarket porque o mercado também
sabe quem joga e quanto cada um vale. P3 não substitui o modelo do teste em papel.
