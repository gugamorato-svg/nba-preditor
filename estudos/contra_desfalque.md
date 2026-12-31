# Teoria: apostar no time desfalcado (o mercado exagera a falta da estrela)

## Pré-registro (escrito em 31/12/2026, antes de olhar qualquer resultado)

**Hipótese do dono:** quando falta uma estrela, o mercado se move demais contra o time dela, e o valor fica no time
desfalcado.

**De quem é a ideia:** Tony Bloom, dono do Brighton e da Starlizard, disse ao The Times em 2011 que bons apostadores
costumam exagerar o peso das lesões e que a odd às vezes distorce por um ou dois desfalques
([TheJournal.ie](https://www.thejournal.ie/tony-bloom-starlizard-2597458-Feb2016/)). É uma declaração sobre futebol,
não um estudo com números.

**O que já se mediu:** [Dare e colegas (2015)](https://www.sciencedirect.com/science/article/abs/pii/S1544612315000227),
nove temporadas e 10.555 jogos da NBA: exagero pequeno, que não cobre a comissão da casa e quase some no fechamento.

**Definições:**

- **Desfalque** = `inj_effect` de `estudos/moneyball.py`: quanto o elenco de hoje vale a menos que o dos últimos jogos,
  em pontos por 100 posses, pelo relatório oficial até 90 min antes. Mandante menos visitante. O time desfalcado é o
  lado que perde. Só pega ausência **nova**: quem já faltou nos últimos 5 jogos não conta.
- **Desfalque grande** = 3 pontos ou mais.
- **Preço** = Polymarket perto de 60 min antes do jogo, os mesmos jogos do estudo moneyball.

**Testes:**

1. **O mercado exagera?** Regressão logística do resultado com o preço como base fixa e o desfalque como única variável.
   Exagero = coeficiente que favorece o time desfalcado, com IC95 (bootstrap) fora do zero.
2. **Aposta simples:** comprar o time desfalcado em todo jogo com desfalque grande, pagando taxa e 0,5 centavo.
3. **A tática do dono:** igual ao 2, só quando o preço do time desfalcado **caiu 5 centavos ou mais** entre 24 h e
   60 min antes do jogo.

**Critério:** passa se o teste 1 der exagero **e** o ROI do teste 2 ou do 3 tiver IC95 todo acima de zero. Com menos de
100 apostas, o teste 2 ou o 3 fica **sem poder**, sem veredito.

## Resultado

Rodado em 31/12/2026. **Não passa:** o mercado não exagera de forma mensurável, e a tática do dono fica **sem poder**.

| Teste | Jogos | Resultado |
|---|---|---|
| 1. Desfalque além do preço | 1.684 | −0,0008 [−0,069; +0,068] por ponto: zero |
| 2. Comprar todo desfalque de 3+ pontos | 133 | venceu 40,6% a preço médio de 38,4%; ROI +5,1% [−21,1; +36,1] |
| 3. Só quando o preço caiu 5+ centavos | 58 | venceu 37,9% a preço médio de 32,3%; ROI +8,9% [−34,0; +54,0], sem poder |

- Com desfalque grande, o preço do time cai em média 8,5 centavos entre 24 h e 60 min antes (93 jogos com os dois preços).
- Os testes 2 e 3 apontam para o lado da hipótese, mas zero e prejuízo também cabem no intervalo. Para confirmar a
  diferença vista no teste 3 (5,6 pontos) seriam precisas perto de 550 apostas; aparecem umas 50 por temporada.

### Defeito achado e corrigido durante o estudo

A primeira versão do teste 3 deu **15 acertos em 15**. Era vazamento: em mercado resolvido, o `prices-history` novo da
Polymarket acrescenta o **resultado final** (0 ou 1) como último ponto, com horário dentro da janela pedida. O código agora descarta preço igual a 0
ou 1, que nunca é negociado (`nba_common.price_history`, teste em `tests/test_price_history.py`). Na correção, a busca do
preço "de 24 h antes" também passou a olhar até 48 h antes, porque os blocos são de 3 h ou mais. As regras de aposta não
mudaram.
