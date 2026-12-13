from html import escape

from financeiro import dinheiro
from conciliacao import falta_liquidar, valor_considerado
from historico import deslocar_mes
from telas import MESES, campo_data, campo_texto, campo_valor, campos_despesa, contexto, data_br, marca, pagina, seletor_conta_financeira, seletor_tipos, tabela, valor
from tipos_conta import grupo_despesa


def mes_nome(mes):
    return f'{MESES[int(mes[5:])-1]} de {mes[:4]}'


def topo(mes):
    return (f'<header>{marca()}<nav aria-label="Orçamento"><a href="/?mes={mes}">Painel</a>'
            f'<a href="/padroes?mes={mes}">Padrões mensais</a><a href="/tipos?mes={mes}">Tipos de conta</a>'
            f'<a href="/contas-financeiras?mes={mes}">Contas financeiras</a>'
            f'<a href="/historico?mes={mes}">Visão ampla</a><a href="/conciliacao?mes={mes}">A conciliar</a></nav></header>')


def pagina_conciliacao(mes, contas, ano):
    anos = sorted({c['vencimento'][:4] for c in contas}, reverse=True)
    visiveis = [c for c in contas if c['vencimento'][:4] == ano] if ano in anos else contas
    opcoes = ''.join(f'<option value="{a}"{" selected" if ano == a else ""}>{a}</option>' for a in anos)
    linhas = [(f'<a href="/conta/{c["id"]}#conciliacao"><strong>{escape(c["descricao"])}</strong></a>'
               f'<small>{escape(c["categoria"])} · {escape(c["pessoa"])}</small>',
               data_br(c['vencimento']), dinheiro(valor_considerado(c)), dinheiro(c['pago']),
               dinheiro(falta_liquidar(c))) for c in visiveis]
    return pagina('A conciliar', f'''{topo(mes)}<div class="hero"><div><h1>A conciliar</h1>
    <p>Confira as faturas cujo pagamento ou situação ainda não está claro.</p></div></div>
    <section class="bloco"><div class="titulo"><div><h2>{len(visiveis)} faturas para conferir</h2>
    <p>Diferença ainda sem baixa no período exibido: {dinheiro(sum(falta_liquidar(c) for c in visiveis))}.</p></div>
    <form class="linha" method="get"><input name="mes" type="hidden" value="{mes}">
    <label>Ano de vencimento<select name="ano"><option value="">Todos</option>{opcoes}</select></label>
    <button class="secundario">Filtrar</button></form></div>
    <p>Abra a fatura para informar um pagamento, confirmar que ainda está em aberto ou encerrar a pendência com um motivo.</p>
    {tabela(('Fatura','Vencimento','Valor da conta','Já pago','A conferir'), linhas, 'Nenhuma fatura a conciliar.')}</section>''')


def pagina_tipos(mes, tipos, csrf, erro=''):
    alerta = f'<p role="alert" class="erro">{escape(erro)}</p>' if erro else ''
    secoes = []
    for natureza, rotulo in (('receita', 'Receitas'), ('despesa', 'Despesas')):
        linhas = [(escape(t['nome']),) for t in tipos if t['natureza'] == natureza]
        secoes.append(f'<section class="bloco"><h2>{rotulo}</h2>{tabela(("Tipo de conta",), linhas, "Nenhum tipo cadastrado.")}</section>')
    return pagina('Tipos de conta', f'''{topo(mes)}<div class="hero"><div><h1>Tipos de conta</h1>
    <p>Cadastre opções para selecionar nos lançamentos e nos padrões mensais.</p></div></div>{alerta}
    <section class="bloco"><h2>Novo tipo de conta</h2><form class="grade" method="post" action="/tipo-conta">
    {contexto(mes, csrf)}{campo_texto('nome','Nome do tipo','Ex.: Salário líquido',True)}
    <label>Natureza<select name="natureza"><option value="receita">Receita</option><option value="despesa">Despesa</option></select></label>
    <div><button>Cadastrar tipo</button></div></form></section><div class="catalogo">{''.join(secoes)}</div>''')


def pagina_contas_financeiras(mes, contas, csrf, erro=''):
    alerta = f'<p role="alert" class="erro">{escape(erro)}</p>' if erro else ''
    linhas = [(escape(c['nome']),) for c in contas]
    return pagina('Contas financeiras', f'''{topo(mes)}<div class="hero"><div><h1>Contas financeiras</h1>
    <p>Cadastre nomes para selecionar a conta de destino de uma receita ou a conta prevista para uma despesa.</p></div></div>
    {alerta}<section class="bloco"><h2>Contas cadastradas</h2>
    {tabela(('Conta',), linhas, 'Nenhuma conta financeira cadastrada.')}
    <form class="grade" method="post" action="/conta-financeira">{contexto(mes, csrf)}
    {campo_texto('nome','Nome da conta','Ex.: Conta principal ou Dinheiro',True)}
    <div><button>Cadastrar conta</button></div></form>
    <nav aria-label="Registrar previsão ou despesa"><a href="/?mes={mes}&amp;novo=receita#novo-lancamento">Prever receita</a>
    <a href="/?mes={mes}&amp;novo=despesa#novo-lancamento">Cadastrar despesa</a></nav></section>''')


def lista_padroes(mes, padroes, csrf, tipos, financeiras, erro=''):
    alerta = f'<p role="alert" class="erro">{escape(erro)}</p>' if erro else ''
    linhas = []
    for p in padroes:
        ativo = p['inicio'] <= mes <= (p['fim'] or '9999-12')
        fonte = f'<small>Desde {data_br(p["vigencia"])}</small>' if ativo and p['vigencia'] else ''
        linhas.append((f'<a href="/padrao/{p["id"]}?mes={mes}"><strong>{escape(p["descricao"])}</strong></a>',
                       p['tipo'].capitalize(), escape(p['pessoa']), data_br(p['inicio']),
                       data_br(p['fim']) if p['fim'] else 'Sem fim', f'{valor(p["valor"] if ativo else None)}{fonte}'))
    return pagina('Padrões mensais', f'''{topo(mes)}
    <div class="hero"><div><h1>Padrões mensais</h1><p>Receitas e despesas que se repetem, com valores por vigência.</p></div>
    <form class="linha" method="get">{campo_data('mes','Período',mes,True)}<button class="secundario">Ver mês</button></form></div>
    {alerta}<section class="bloco"><h2>Valor em {mes_nome(mes).lower()}</h2>
    {tabela(('Padrão','Tipo','Pessoa','Início','Último mês','Valor vigente'), linhas, 'Nenhum padrão cadastrado.')}
    <details{' open' if erro or not padroes else ''}><summary>Novo padrão mensal</summary>
    <form class="grade" action="/padrao" method="post">{contexto(mes, csrf)}
    {campo_texto('descricao','Descrição','Ex.: Salário líquido TJMA',True)}
    {seletor_tipos(tipos)}{campos_despesa(padrao=True)}
    {campo_texto('pessoa','A quem se refere? (opcional)','Casa se ficar em branco')}
    {seletor_conta_financeira(financeiras,mes,'Conta prevista (opcional)')}
    <label><span data-dia-padrao>Dia do mês</span><input name="dia" type="number" min="1" max="31" required></label>
    {campo_data('inicio','Primeiro mês',mes,True)}{campo_data('fim','Último mês, se houver','',True,False)}
    {campo_valor('valor','Valor mensal inicial')}<div><button>Salvar padrão</button></div></form></details></section>''')


def detalhe_padrao(mes, p, versoes, lancamentos, vinculo, csrf, financeiras, erro=''):
    ctx = contexto(mes, csrf) + f'<input type="hidden" name="padrao" value="{p["id"]}">'
    alerta = f'<p role="alert" class="erro">{escape(erro)}</p>' if erro else ''
    ativa = p['inicio'] <= mes <= (p['fim'] or '9999-12')
    vigente = next((v['id'] for v in versoes if v['vigencia'] <= mes), None) if ativa else None
    dia = 'Recebimento esperado no dia' if p['tipo'] == 'receita' else 'Vence no dia'
    linhas = [(data_br(v['vigencia']), dinheiro(v['valor']), 'Vigente no mês consultado' if v['id'] == vigente else '') for v in versoes]
    vincular = f'<p>Nenhum lançamento do mesmo tipo disponível para vínculo em {data_br(mes)}.</p>'
    if not ativa:
        vincular = '<p>Este padrão está fora do período de vigência no mês consultado.</p>'
    elif lancamentos:
        opcoes = ''.join(f'<option value="{c["id"]}">{escape(c["descricao"])} · {escape(c["pessoa"])} · '
                         f'{dinheiro(c["confirmado"] if c["confirmado"] is not None else c["previsto"])}</option>' for c in lancamentos)
        vincular = f'''<form class="grade" method="post" action="/padrao/usar">{ctx}
        <label>Lançamento existente<select name="conta" required><option value="">Selecione</option>{opcoes}</select></label>
        <div><button>Vincular ao padrão</button></div></form>'''
    if vinculo:
        vincular = f'<p>Este mês já está associado a um <a href="/conta/{vinculo["conta_id"]}">lançamento</a>.</p>'
    return pagina(p['descricao'], f'''{topo(mes)}
    <div class="hero"><div><h1>{escape(p['descricao'])}</h1><p>{p['tipo'].capitalize()} · {escape(p['pessoa'])} · {escape(p['categoria'])} · {dia} {p['dia']}</p></div>
    <form class="linha" method="get">{campo_data('mes','Período',mes,True)}<button class="secundario">Ver mês</button></form></div>
    {alerta}<section class="bloco"><h2>Histórico de valores</h2><p>O último valor válido a partir da vigência entra nas projeções.</p>
    {tabela(('Vigência a partir de','Valor mensal','Aplicação'), linhas, 'Nenhum reajuste registrado.')}
    <details{' open' if erro else ''}><summary>Registrar reajuste</summary>
    <form class="grade" method="post" action="/padrao/reajuste">{ctx}
    {campo_data('vigencia','Vigência a partir de',max(mes,p['inicio']),True)}{campo_valor('valor','Novo valor mensal')}
    <div><button>Salvar reajuste</button></div></form></details></section>
    <section class="bloco" id="vinculo"><h2>Vincular lançamento de {mes_nome(mes).lower()}</h2>
    <p>Use um registro que já existe para preservar seus valores e pagamentos.</p>{vincular}</section>
    <section class="bloco"><h2>Encerramento do padrão</h2><p>Defina o último mês previsto, por exemplo ao terminar um parcelamento.</p>
    <form class="grade" method="post" action="/padrao/fim">{ctx}
    {campo_data('fim','Último mês, se houver',p['fim'] or '',True,False)}<div><button>Salvar período</button></div></form></section>
    <section class="bloco"><h2>Conta prevista</h2><form class="grade" method="post" action="/padrao/financeira">{ctx}
    {seletor_conta_financeira(financeiras,mes,'Conta prevista (opcional)',p['conta_financeira_id'])}
    <div><button>Salvar conta</button></div></form></section>''')


def celula_historico(registros, mes, modo):
    itens = []
    for r in registros:
        if modo == 'caixa':
            itens.append(f'<div class="registro-historico"><a href="/conta/{r["id"]}">{dinheiro(r["valor_movimento"])}</a>'
                         f'<small>{data_br(r["data_movimento"])}</small></div>')
            continue
        dia = data_br(r['vencimento'])
        if r['id'] is None:
            itens.append(f'<div class="registro-historico"><a href="/padrao/{r["padrao_id"]}?mes={mes}">{dinheiro(r["previsto"])}</a>'
                         f'<small>{dia} · projeção</small></div>')
            continue
        total = r['confirmado'] if r['confirmado'] is not None else r['previsto']
        estado = 'Confirmado' if r['confirmado'] is not None else 'Previsto'
        if r['situacao'] == 'a_conciliar' and falta_liquidar(r):
            estado = 'A conciliar'
        elif r['situacao'] == 'sem_pendencia':
            estado = 'Sem pendência'
        grupo = f' · {grupo_despesa(r).lower()}' if r['tipo'] == 'despesa' else ''
        verbo = 'Recebido' if r['tipo'] == 'receita' else 'Pago'
        mostra_previsao = f'<small>Previsto {dinheiro(r["previsto"])}</small>' if r['previsto'] and total != r['previsto'] else ''
        itens.append(f'<div class="registro-historico"><a href="/conta/{r["id"]}">{dinheiro(total)}</a>'
                     f'<small>{dia} · {estado.lower()}{grupo}</small>{mostra_previsao}'
                     f'<small>{verbo} {dinheiro(r["pago"])}</small></div>')
    return ''.join(itens) or '<span aria-label="Sem registro">—</span>'


def visao_ampla(meses, grupos, tamanho, modo, revisar):
    fim = meses[-1]
    colunas = ['Lançamento', *(f'<a href="/?mes={m}" aria-label="{mes_nome(m)}">{data_br(m)}</a>' for m in meses)]
    linhas = []
    for grupo in grupos:
        nome = (f'<strong>{escape(grupo["nome"])}</strong><small>{grupo["tipo"].capitalize()} · '
                f'{escape(grupo["pessoa"])} · {escape(grupo["categoria"])}</small>')
        linhas.append((nome, *(celula_historico(grupo['meses'].get(m, ()), m, modo) for m in meses)))
    opcoes = ''.join(f'<option value="{n}"{" selected" if tamanho == n else ""}>{n} meses</option>' for n in (3, 6, 12))
    visoes = ''.join(f'<option value="{chave}"{" selected" if modo == chave else ""}>{r}</option>'
                    for chave, r in (('lancamentos','Lançamentos por data prevista'), ('caixa','Movimentações por data')))
    controles = []
    for delta, rotulo in ((-1, 'Recuar um mês'), (1, 'Avançar um mês')):
        try:
            alvo = deslocar_mes(fim, delta)
            deslocar_mes(alvo, 1 - tamanho)
        except ValueError:
            continue
        controles.append(f'<a href="/historico?mes={alvo}&amp;janela={tamanho}&amp;modo={modo}">{rotulo}</a>')
    nota = ('As receitas aparecem no mês esperado e as despesas, no mês do vencimento. As baixas são consideradas até o fim de cada mês.' if modo == 'lancamentos'
            else 'Cada célula mostra cada pagamento ou recebimento no mês em que ocorreu.')
    if revisar:
        nota += ' Possíveis duplicidades permanecem sinalizadas no painel mensal.'
    return pagina('Visão ampla', f'''{topo(fim)}<div class="hero"><div><h1>Visão ampla</h1>
    <p>{mes_nome(meses[0])} a {mes_nome(fim).lower()}</p></div></div>
    <section class="bloco"><form class="grade" method="get">{campo_data('mes','Último mês da janela',fim,True)}
    <label>Janela<select name="janela">{opcoes}</select></label><label>Visualização<select name="modo">{visoes}</select></label>
    <div><button>Atualizar visão</button></div></form><nav aria-label="Navegar entre os meses">{''.join(controles)}</nav>
    <p>{nota}</p>{tabela(colunas, linhas, 'Nenhum registro neste período.', ampla=True)}</section>''', 'historico')
