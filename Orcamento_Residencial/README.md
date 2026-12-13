# Orçamento Residencial

Aplicação web para planejar receitas e despesas da casa, registrar recebimentos e pagamentos parciais e acompanhar a projeção mensal. O painel anual reúne os doze meses em uma tabela.

## Rodar no Windows

No terminal do VS Code, abra a pasta `Orcamento_Residencial` e execute com Python 3.10 ou superior:

```powershell
python app.py --porta 8001
```

Abra `http://127.0.0.1:8001` no navegador. Na primeira execução, crie e confirme a senha familiar na página. Os dados ficam em `dados/orcamento.sqlite3`, que está excluído do Git. Guarde cópias de segurança do banco com o app parado.

As datas e os períodos usam `DD/MM/AAAA` e `MM/AAAA`, respectivamente. Também é possível digitá-los sem as barras. Os campos de descrição, categoria, pessoa e meio de pagamento indicam português do Brasil para a revisão ortográfica. A revisão depende do dicionário ativado no navegador.

Para trocar a senha e invalidar as sessões anteriores:

```powershell
python app.py --configurar-senha
```

O acesso padrão fica restrito ao computador servidor. Para dois dispositivos na mesma rede, inicie o servidor com `--host` apontando para o IP da máquina e forneça `--certificado` e `--chave` TLS. O certificado deve ser aceito pelo navegador de ambos os dispositivos e identificar o endereço utilizado. Os dois acessam a mesma instância e usam a senha familiar. O servidor embutido se destina a uso local ou em rede doméstica.

Os testes automatizados rodam com `python -m unittest -v` e usam um banco temporário independente.

## Como a projeção funciona

- A previsão original fica registrada. O valor confirmado é usado para calcular a pendência, descontando os movimentos já registrados.
- O fluxo em caixa usa as datas dos recebimentos e pagamentos. A lista de compromissos usa o mês de vencimento e considera as baixas até o fim do mês consultado ou até hoje, o que vier primeiro. Nenhum desses indicadores inclui saldo bancário inicial.
- A reserva variável considera até três meses anteriores marcados como completos. Usa o valor confirmado de cada fatura quando disponível e, nos demais casos, o que já foi pago. Gastos pontuais ficam fora da média. Se uma categoria teve gasto em parte dos meses completos, os demais entram com zero. Ajustes manuais valem para o mês escolhido.
- A reserva adicional cobre apenas a parcela da estimativa que ainda não está representada por despesas variáveis da categoria. A projeção do mês corrente também inclui despesas pendentes de meses anteriores. É uma previsão por mês, com os atrasos acumulados atribuídos uma vez ao mês corrente. Faturas a conciliar ficam fora desse total enquanto são verificadas.
- Use **Prever receita** para informar o que espera receber e em qual data. Use **Cadastrar despesa** para informar o que espera pagar, seu vencimento e, se já souber, o valor cobrado. O movimento de caixa é registrado depois, no lançamento correspondente.
- Se o lançamento se repetir mensalmente ou anualmente, informe em **Repetir até** a data-limite, inclusive. A repetição parte da primeira data informada. Se o dia não existe no mês correspondente, o app usa o último dia daquele mês.
- Em **A quem se refere?**, informe quem recebe a receita ou a quem pertence a despesa. Se ficar em branco, o lançamento é registrado como **Casa**.

## Padrões mensais com reajustes

Use **Padrões mensais** para receitas como um salário líquido ou despesas como telefone e parcelas. Cadastre cada origem ou compromisso uma vez. Informe o mês inicial, o dia esperado e, para um compromisso com prazo, o último mês inclusive. Cadastre reajustes no mesmo padrão com o mês em que passam a valer. O orçamento escolhe o último valor vigente para cada mês, incluindo a revisão mais recente em caso de duas correções para a mesma vigência.

As previsões entram automaticamente no painel dos meses em aberto. Use **Abrir lançamento** para gravar a previsão daquele mês e registrar o recebido ou pago, ou vincule um lançamento já existente na página do padrão. Reajustes posteriores não alteram lançamentos gravados. Quando o app encontra um possível lançamento duplicado pelo nome, tipo e pessoa, sinaliza o caso para vínculo e usa o lançamento existente nos totais até que seja revisado.

Em **Visão ampla**, escolha uma janela móvel de 3, 6 ou 12 meses para comparar lançamentos ou consultar pagamentos e recebimentos pelo mês em que ocorreram. Os dados ficam organizados em colunas mensais, com links para os registros originais.

## Tipos de conta

O catálogo tem tipos de receita e despesa separados. Use **Tipos de conta** para cadastrar opções e selecione uma delas ao criar um lançamento, padrão mensal ou estimativa de despesa. Um padrão como “Salário líquido TJMA” pode usar o mesmo tipo “Salário líquido” que outro padrão de outra pessoa, com valores e vigências independentes.

Para despesas, a programação e o comportamento do valor determinam o grupo exibido: **Fixa** ou **Variável** para gastos programados e **Não programada** para os demais. Gastos não programados entram no resultado do mês e ficam fora da média usada nas projeções. As categorias antigas são aproveitadas no catálogo. Quando a programação não consta no histórico, o grupo é **A revisar**. Para completar essa informação, abra o lançamento e use **Classificação do lançamento**.

## Conciliação e revisão de lançamentos

Em **A conciliar**, confira as faturas importadas que não têm baixa integral registrada. Ao encontrar um comprovante, registre a data e o valor do pagamento. Se confirmar que ainda há um valor a pagar, salve **Em aberto confirmado**. Se verificar que já não existe pendência, selecione **Sem pendência** e informe o motivo. A decisão fica no histórico. O caixa só muda quando uma baixa é registrada ou estornada.

Abra um lançamento e clique em **Revisar lançamento**. Para previsões sem baixa ativa, você pode alterar a data e os valores ou cancelar a ocorrência. Use **Ver cancelados** para consultar o histórico e restaurar uma previsão. O cancelamento de uma ocorrência vinculada a um padrão vale somente para aquele mês.

Se uma baixa foi registrada por engano, use **Corrigir baixa** para estornar a original e gravar a substituta em uma única operação. Use **Estornar baixa** se precisar apenas desfazer o registro incorreto. O movimento original e o motivo ficam no histórico. O caixa é recalculado na data original e, quando houver substituição, na nova data. Reenviar o mesmo formulário de baixa ou de correção não cria outro movimento.

Se houve um reembolso ou uma devolução real, use **Registrar devolução** no lançamento original. O app cria um movimento vinculado na direção inversa, com a data e a conta informadas. O limite considera o total realizado até a data da devolução e as devoluções já registradas.

## Contas financeiras

Cadastre nomes em **Contas financeiras** para selecionar uma conta prevista nas receitas, despesas e padrões mensais. A conta realmente usada é informada separadamente ao registrar o recebimento ou pagamento. Para completar baixas antigas, abra **Baixas sem conta vinculada** em Contas financeiras e selecione a conta que aparece no extrato ou comprovante. A forma de pagamento, como Pix ou boleto, é um campo separado.

Abra a conta e informe o **saldo no início do dia** de referência. O saldo calculado soma as baixas vinculadas e as transferências desse dia em diante. O total da tela soma as contas que já têm saldo inicial; uma conta sem saldo inicial é identificada como **A configurar**. Ao transferir, o valor sai da conta de origem e entra na de destino. A transferência aparece nos extratos, sem compor receitas ou despesas do orçamento.

Use **Arquivar conta** no extrato para retirar uma conta das novas movimentações e preservar o saldo e o histórico. Você pode reativá-la na mesma tela.

Em **Gráficos**, escolha o ano para comparar valores previstos, confirmados e realizados. A curva de saldo consolidado mostra os períodos em que todas as contas têm saldo inicial definido até a data de consulta. Os saldos são calculados com os dados registrados no app.

## Importar o modelo Excel de 2023

A importação usa `openpyxl` apenas para ler o arquivo. Instale a dependência caso ela ainda não esteja disponível:

```powershell
python -m pip install openpyxl
python importar_planilha.py "C:\caminho\ORÇAMENTO ANUAL - 2023.xlsx"
```

A prévia lista a origem de cada valor. Para gravar as previsões após revisar, repita o comando com `--aplicar`. Quando a planilha só informa o mês, o app usa o último dia como vencimento. Há uma opção `--incluir-realizados` para registrar também os pagamentos avulsos como movimentos separados. Revise possíveis sobreposições com as previsões antes de usá-la. A aba de ajuste de dívidas fica fora dessa importação.
