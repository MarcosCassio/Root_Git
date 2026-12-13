from html import escape

from financeiro import dinheiro
from conciliacao import SITUACOES, falta_liquidar, valor_considerado
from padroes import CICLOS_LANCAMENTO
from tipos_conta import grupo_despesa


MESES = ('Janeiro', 'Fevereiro', 'Março', 'Abril', 'Maio', 'Junho', 'Julho', 'Agosto', 'Setembro', 'Outubro', 'Novembro', 'Dezembro')


def pagina(titulo, corpo, classe=''):
    return f'''<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <title>{escape(titulo)} | Orçamento Residencial</title><link rel="stylesheet" href="/estilo.css">
    <script src="/calendario.js" defer></script>
    <script src="/tipos-conta.js" defer></script>
    </head><body class="{classe}"><main>{corpo}</main></body></html>'''


def contexto(mes, csrf):
    return f'<input type="hidden" name="csrf" value="{csrf}"><input type="hidden" name="mes" value="{mes}">'


def marca():
    return '<a class="marca" href="/"><span class="selo" aria-hidden="true">OR</span>Orçamento Residencial</a>'


def login(erro=''):
    alerta = f'<p role="alert" class="erro">{escape(erro)}</p>' if erro else ''
    return pagina('Entrar', f'''<section class="login">{marca()}<h1>Seu orçamento familiar</h1>
    <p>Entre com a senha compartilhada da casa.</p>{alerta}
    <form method="post" action="/login"><label>Senha<input name="senha" type="password" required
    autocomplete="current-password" maxlength="256" autofocus></label><button>Entrar</button></form></section>''', 'entrada')


def configurar_senha(token, erro=''):
    alerta = f'<p role="alert" class="erro">{escape(erro)}</p>' if erro else ''
    return pagina('Criar senha', f'''<section class="login">{marca()}<h1>Criar senha familiar</h1>
    <p>Use de 12 a 256 caracteres. Esta será a senha compartilhada da casa.</p>{alerta}
    <form method="post" action="/configurar"><input type="hidden" name="token" value="{token}">
    <label>Senha<input name="senha" type="password" required minlength="12" maxlength="256" autocomplete="new-password"></label>
    <label>Confirmar senha<input name="repetir" type="password" required minlength="12" maxlength="256" autocomplete="new-password"></label>
    <button>Criar senha e entrar</button></form></section>''', 'entrada')


def tabela(cabecalhos, linhas, vazio, ampla=False):
    if not linhas:
        return f'<p class="vazio">{escape(vazio)}</p>'
    cabecalho = ''.join(f'<th scope="col">{h}</th>' for h in cabecalhos)
    corpo = ''.join('<tr>' + (f'<th scope="row">{linha[0]}</th>' if ampla else '')
                    + ''.join(f'<td>{c}</td>' for c in (linha[1:] if ampla else linha)) + '</tr>' for linha in linhas)
    classe = ' tabela-ampla' if ampla else ''
    return f'<div class="tabela{classe}" tabindex="0"><table><thead><tr>{cabecalho}</tr></thead><tbody>{corpo}</tbody></table></div>'


def data_br(data):
    return '/'.join(reversed(data.split('-')))


def campo_data(nome, rotulo, inicial, periodo=False, requerido=True, digitada=None, *, identificador=None):
    formato = 'MM/AAAA' if periodo else 'DD/MM/AAAA'
    padrao = '[0-9]{2}/[0-9]{4}|[0-9]{6}' if periodo else '[0-9]{2}/[0-9]{2}/[0-9]{4}|[0-9]{8}'
    tipo = 'month' if periodo else 'date'
    acao = 'Escolher mês' if periodo else 'Abrir calendário'
    required = ' required' if requerido else ''
    identificador = identificador or f'campo-{nome}'
    return (f'<div class="campo-data" data-calendario="{tipo}"><label for="{identificador}">{rotulo} ({formato})</label>'
            f'<div class="controle-data"><input id="{identificador}" name="{nome}" value="{escape(digitada if digitada is not None else data_br(inicial))}" '
            f'placeholder="{formato}" inputmode="numeric" autocomplete="off" '
            f'maxlength="{len(formato)}" pattern="{padrao}" title="Formato {formato}"{required}>'
            f'<button class="secundario botao-calendario" type="button" aria-label="{acao}" title="{acao}" hidden>'
            '<span class="icone-calendario" aria-hidden="true"></span></button>'
            f'<input class="seletor-calendario" type="{tipo}" aria-label="{acao}" hidden></div></div>')


def campo_texto(nome, rotulo, exemplo, requerido=False, inicial=''):
    required = ' required' if requerido else ''
    return (f'<label>{rotulo}<input name="{nome}" maxlength="100" placeholder="{exemplo}" value="{escape(inicial)}" '
            f'lang="pt-BR" spellcheck="true"{required}></label>')


def seletor_tipos(tipos, natureza=None, selecionado=None):
    grupos = []
    for chave, rotulo in (('receita', 'Receitas'), ('despesa', 'Despesas')):
        if natureza and natureza != chave:
            continue
        opcoes = ''.join(f'<option value="{t["id"]}" data-natureza="{chave}"{" selected" if t["id"] == selecionado else ""}>'
                         f'{escape(t["nome"])}</option>' for t in tipos if t['natureza'] == chave)
        grupos.append(f'<optgroup label="{rotulo}">{opcoes}</optgroup>')
    return '<label>Tipo de conta<select name="tipo_conta" data-tipo-conta required><option value="">Selecione</option>' + ''.join(grupos) + '</select></label>'


def seletor_conta_financeira(contas, mes, rotulo, selecionada=None, *, nome='conta_financeira', obrigatoria=False, link=True, historica=False):
    opcoes = ''.join(f'<option value="{c["id"]}"{" selected" if str(c["id"]) == str(selecionada) else ""}>'
                     f'{escape(c["nome"])}{" (arquivada)" if c["arquivada_em"] else ""}</option>'
                     for c in contas if not c['arquivada_em'] or historica or str(c['id']) == str(selecionada))
    vazio = 'Selecione' if obrigatoria else 'Sem conta definida'
    required = ' required' if obrigatoria else ''
    gerenciar = f'<small><a href="/contas-financeiras?mes={mes}">Gerenciar contas financeiras</a></small>' if link else ''
    return f'<div><label>{rotulo}<select name="{nome}"{required}><option value="">{vazio}</option>{opcoes}</select></label>{gerenciar}</div>'


def campos_despesa(programada=1, variavel=0, pontual=0, padrao=False):
    escolha_programada = ''
    if not padrao:
        opcoes = ''.join(f'<option value="{chave}"{" selected" if programada == indice else ""}>{rotulo}</option>'
                         for indice, chave, rotulo in ((None, '', 'Selecione'), (1, '1', 'Programada'), (0, '0', 'Não programada')))
        escolha_programada = f'<label>Programação da despesa<select name="programada" required>{opcoes}</select></label>'
    valor = (f'<label>Valor da despesa<select name="variavel"><option value="0">Fixo</option>'
             f'<option value="1"{" selected" if variavel else ""}>Variável</option></select></label>')
    excluir_media = (f'<label class="check"><input type="checkbox" name="pontual" value="1"{" checked" if pontual else ""}>'
                     'Excluir da média de variáveis</label>') if not padrao else ''
    return f'<div class="campos-despesa" data-campos-despesa>{escolha_programada}{valor}{excluir_media}</div>'


def valor(dados):
    return dinheiro(dados) if dados is not None else '—'


def campo_valor(nome, rotulo, requerido=True, inicial='', permitir_negativo=False):
    required = ' required' if requerido else ''
    modo = 'text' if permitir_negativo else 'decimal'
    return f'<label>{rotulo}<input name="{nome}" value="{escape(inicial)}" inputmode="{modo}" placeholder="0,00" maxlength="18"{required}></label>'


def cartao(label, total, detalhe='', destaque=False):
    classe = ' destaque' if destaque else ''
    return f'<article class="cartao{classe}"><span>{label}</span><strong>{dinheiro(total)}</strong><small>{detalhe}</small></article>'


def formulario_lancamento(natureza, mes, data_padrao, tipos, financeiras, csrf):
    entrada = natureza == 'receita'
    titulo = 'Previsão de receita' if entrada else 'Cadastro de despesa'
    nota = ('Informe o que espera receber. Depois de salvar, registre o recebimento quando o dinheiro entrar.' if entrada
            else 'Informe o que espera pagar. Se já tiver a fatura, informe também o valor cobrado.')
    data = 'Quando espera receber?' if entrada else 'Quando vence?'
    rotulo_valor = 'Valor esperado da entrada' if entrada else 'Valor previsto da despesa'
    rotulo_conta = 'Conta de destino (opcional)' if entrada else 'Conta de saída prevista (opcional)'
    opcoes = ''.join(f'<option value="{chave}">{rotulo}</option>' for chave, rotulo in CICLOS_LANCAMENTO.items())
    confirmado = '' if entrada else campo_valor('confirmado','Valor cobrado, se já souber',False)
    campos = '' if entrada else campo_texto('meio','Meio de pagamento (opcional)','Ex.: Pix') + campos_despesa()
    botao = 'Salvar previsão' if entrada else 'Salvar despesa'
    return f'''<section class="formulario-lancamento"><h3>{titulo}</h3><p>{nota}</p>
    <form class="grade" method="post" action="/conta">{contexto(mes, csrf)}
    <input type="hidden" name="natureza" value="{natureza}">
    {campo_texto('descricao','Descrição','Ex.: Salário líquido' if entrada else 'Ex.: Conta de energia',True)}
    {seletor_tipos(tipos,natureza)}
    {campo_data('vencimento',data,data_padrao)}
    <label>Este lançamento se repete?<select name="ciclo" data-ciclo-lancamento>{opcoes}</select></label>
    <div data-limite-ciclo>{campo_data('limite','Repetir até','',requerido=False)}
    <small>O app repete o dia escolhido até esta data, inclusive.</small></div>
    {campo_valor('previsto',rotulo_valor)}{confirmado}
    {campo_texto('pessoa','A quem se refere? (opcional)','Casa se ficar em branco')}
    {seletor_conta_financeira(financeiras,mes,rotulo_conta)}{campos}
    <div><button>{botao}</button></div></form></section>'''


def painel(mes, d, anual, csrf, hoje, fechado, tipos, financeiras, erro='', pessoas=(), pessoa='', novo=''):
    ano, numero = mes.split('-')
    periodo = f'{MESES[int(numero)-1]} de {ano}'
    data_padrao = hoje if mes == hoje[:7] else mes + '-01'
    ctx = contexto(mes, csrf)
    alerta = f'<p role="alert" class="erro">{escape(erro)}</p>' if erro else ''
    linhas = []
    for c in d['contas']:
        resto = falta_liquidar(c)
        pendencia = dinheiro(resto)
        entrada = c['tipo'] == 'receita'
        if entrada:
            estado = ('Recebimento pendente' if c['vencimento'] < d['corte'] else 'A receber') if resto else 'Recebido'
        else:
            estado = ('Em atraso' if c['vencimento'] < d['corte'] else 'Em aberto') if resto else 'Quitado'
        if c['situacao'] == 'sem_pendencia':
            estado, pendencia = 'Sem pendência', '—'
        elif c['situacao'] == 'a_conciliar' and resto:
            estado, pendencia = 'A conciliar', '—'
        if c['id'] is None:
            estado = 'Projeção recorrente'
            acao = (f'<form method="post" action="/padrao/usar">{ctx}<input type="hidden" name="padrao" '
                    f'value="{c["padrao_id"]}"><button class="secundario">Abrir lançamento</button></form>')
            nome = f'<a href="/padrao/{c["padrao_id"]}?mes={mes}"><b>{escape(c["descricao"])}</b></a>'
        else:
            acao = ''
            nome = f'<a href="/conta/{c["id"]}"><b>{escape(c["descricao"])}</b></a>'
        if resto and c['pago'] and c['situacao'] in ('normal', 'em_aberto'):
            estado += ' · parcial'
        classificacao = f'{c["tipo"].capitalize()}<small>{grupo_despesa(c)}</small>' if c['tipo'] == 'despesa' else 'Receita'
        financeira = f' · {escape(c["conta_financeira_nome"])}' if c['conta_financeira_nome'] else ''
        linhas.append((f'{nome}<small>{escape(c["categoria"])} · {escape(c["pessoa"])}{financeira}</small>',
                       data_br(c['vencimento']), classificacao, dinheiro(c['previsto']),
                       valor(c['confirmado']), dinheiro(c['pago']), f'{pendencia}<small>{estado}</small>{acao}'))
    avisos = []
    for pendencia in d['revisar_padroes']:
        p = pendencia['padrao']
        avisos.append(f'<li><a href="/padrao/{p["id"]}?mes={mes}#vinculo">{escape(p["descricao"])} · {escape(p["pessoa"])}</a></li>')
    revisao = ('<div class="aviso"><strong>Padrões para vincular</strong><p>Já há lançamentos com os mesmos nomes neste mês. '
               'O painel usa os lançamentos existentes. Abra o padrão para confirmar o vínculo.</p><ul>'
               + ''.join(avisos) + '</ul></div>') if avisos else ''
    previsoes = []
    for nome, estimado, comprometido, restante, media, manual in d['projecoes']:
        fonte = 'Ajuste manual' if manual else 'Média do histórico' if media is not None else 'Sem estimativa'
        previsoes.append((escape(nome), f'{valor(estimado)}<small>{fonte}</small>', dinheiro(comprometido), dinheiro(restante)))
    anos = []
    for m, r in anual:
        anos.append((f'<a href="/?mes={m}">{MESES[int(m[5:])-1]}</a>', dinheiro(r['previsto']['receita']),
                     dinheiro(r['previsto']['despesa']), dinheiro(r['confirmado']['despesa']), dinheiro(r['caixa']), dinheiro(r['projetado'])))
    base = ', '.join(m[5:] + '/' + m[:4] for m in d['meses']) or 'Nenhum mês encerrado disponível'
    filtro = ''
    if pessoas:
        opcoes = ['<option value="">Todas</option>']
        for nome in pessoas:
            selecionado = ' selected' if nome == pessoa else ''
            opcoes.append(f'<option{selecionado}>{escape(nome)}</option>')
        filtro = f'<form class="linha filtro" method="get" action="/#contas"><input type="hidden" name="mes" value="{mes}"><label>Pessoa<select name="pessoa">{"".join(opcoes)}</select></label><button class="secundario">Filtrar lançamentos</button></form>'
    botao_fechamento = ''
    if mes < hoje[:7]:
        acao = 'Reabrir mês' if fechado else 'Marcar mês como completo'
        botao_fechamento = f'<form method="post" action="/encerrar">{ctx}<input type="hidden" name="fechado" value="{0 if fechado else 1}"><button class="secundario">{acao}</button></form>'
    cards = ''.join((cartao('Recebido', d['realizado'].get('receita', 0), f'{dinheiro(d["pendente"]["receita"])} a receber'),
                     cartao('Pago', d['realizado'].get('despesa', 0), f'{dinheiro(d["pendente"]["despesa"])} a pagar no mês'),
                     cartao('Fluxo em caixa do mês', d['caixa'], 'Recebido menos pago no período'),
                     cartao('Resultado projetado do mês', d['projetado'], f'{dinheiro(d["reserva"])} de reserva para variáveis', True)))
    recortes = ''
    if d['atrasos']:
        recortes += f'<li>{dinheiro(d["atrasos"])} em despesas de meses anteriores incluídas na projeção deste mês.</li>'
    if d['incerto']:
        recortes += (f'<li>{dinheiro(d["incerto"])} de faturas <a href="/conciliacao?mes={mes}">a conciliar</a> '
                     'fora das pendências projetadas.</li>')
    recortes = f'<ul class="aviso recortes">{recortes}</ul>' if recortes else ''
    formulario = formulario_lancamento(novo, mes, data_padrao, tipos, financeiras, csrf) if novo in ('receita','despesa') else ''
    return pagina(periodo, f'''<header>{marca()}<form method="post" action="/sair">{ctx}<button class="secundario">Sair</button></form></header>
    <div class="hero"><div><p class="rotulo">VISÃO MENSAL</p><h1>{periodo}</h1></div>
    <form class="linha" method="get">{campo_data('mes','Período',mes,True)}<button class="secundario">Ver mês</button></form></div>
    {alerta}<div class="cards">{cards}</div>{recortes}
    <nav aria-label="Seções"><a href="#contas">Lançamentos</a><a href="/padroes?mes={mes}">Padrões mensais</a>
    <a href="/tipos?mes={mes}">Tipos de conta</a><a href="/contas-financeiras?mes={mes}">Contas financeiras</a><a href="/historico?mes={mes}">Visão ampla</a>
    <a href="/graficos?mes={mes}">Gráficos</a>
    <a href="#projecao">Projeção variável</a><a href="#ano">Visão anual</a></nav>
    <section class="bloco" id="contas"><div class="titulo" id="novo-lancamento"><div><h2>Lançamentos</h2>
    <p>Receitas pela data esperada. Despesas pelo vencimento. Baixas até {data_br(d['corte'])}.</p></div>
    <div class="linha"><a class="link-acao" href="/?mes={mes}&amp;novo=receita#novo-lancamento">Prever receita</a>
    <a class="link-acao" href="/?mes={mes}&amp;novo=despesa#novo-lancamento">Cadastrar despesa</a>
    <a class="link-acao" href="/conciliacao?mes={mes}">A conciliar</a><a href="/cancelados?mes={mes}">Ver cancelados</a>{botao_fechamento}</div></div>
    {formulario}
    {revisao}{filtro}
    {tabela(('Lançamento','Data prevista','Tipo','Previsto','Confirmado','Realizado','Pendente'), linhas, 'Nenhum lançamento neste mês.')}</section>
    <section class="bloco" id="projecao"><h2>Projeção variável</h2><p>Meses completos usados na média · {base}</p>
    {tabela(('Categoria','Estimativa','Já comprometido','Reserva adicional'), previsoes, 'Adicione uma estimativa ou encerre meses com gastos variáveis registrados.')}
    <details><summary>Ajustar estimativa</summary><form class="grade" method="post" action="/estimativa">{ctx}
    {seletor_tipos(tipos, 'despesa')}
    {campo_valor('valor','Valor manual (vazio para voltar à média)',False)}<div><button>Salvar estimativa</button></div></form></details></section>
    <section class="bloco" id="ano"><h2>Visão anual · {ano}</h2>
    {tabela(('Mês','Receita prevista','Despesa prevista','Despesa confirmada','Fluxo em caixa','Resultado projetado'), anos, '')}</section>''')


def detalhe(conta, pagamentos, csrf, hoje, tipos, historico, operacao, financeiras, devolucao, erro='', form=None):
    nome = escape(conta['descricao'])
    mes = conta['vencimento'][:7]
    ctx = contexto(mes, csrf) + f'<input type="hidden" name="conta" value="{conta["id"]}">'
    revisao = f'/revisar-lancamento?conta={conta["id"]}'
    if conta['cancelada_em']:
        return pagina(conta['descricao'], f'''<header>{marca()}<a href="/?mes={mes}">Voltar ao mês</a></header>
        <div class="hero"><div><h1>{nome}</h1><p>Cancelado em {data_br(conta['cancelada_em'])}.</p></div></div>
        <section class="bloco"><p>O lançamento está preservado no histórico.</p><a href="{revisao}">Ver histórico e opções</a></section>''')
    recebido = conta['tipo'] == 'receita'
    efetivado = sum(p['valor'] for p in pagamentos if not p['estornado_em'])
    total = valor_considerado(conta)
    pendente = max(0, total - efetivado)
    situacao = historico[0]['situacao'] if historico else 'normal'
    linhas = []
    for p in pagamentos:
        if p['estornado_em']:
            estado = f'Estornada em {data_br(p["estornado_em"])}<small>{escape(p["motivo_estorno"])}</small>'
            if p['substituta_id']:
                estado += f'<small><a href="#baixa-{p["substituta_id"]}">Ver baixa substituta</a></small>'
            acao = '—'
        else:
            estado = 'Registrada'
            if p['original_id']:
                estado += f'<small>Corrige a <a href="#baixa-{p["original_id"]}">baixa original</a></small>'
            acao = (f'<details><summary>Estornar baixa</summary><form class="estorno" method="post" action="/pagamento/estornar">{ctx}'
                    f'<input type="hidden" name="pagamento" value="{p["id"]}">'
                    '<label>Motivo<input name="motivo" required maxlength="300"></label><button>Confirmar estorno</button></form></details>')
            acao += (f'<details><summary>Informar conta</summary><form class="estorno" method="post" action="/pagamento/financeira">{ctx}'
                     f'<input type="hidden" name="pagamento" value="{p["id"]}">'
                     f'{seletor_conta_financeira(financeiras,mes,"Conta usada",p["conta_financeira_id"],link=False,historica=True)}'
                     '<button>Salvar conta</button></form></details>')
            if not devolucao:
                acao += f'<a href="{revisao}#corrigir-baixa-{p["id"]}">Corrigir baixa</a>'
        linhas.append((f'<span id="baixa-{p["id"]}">{data_br(p["data"])}</span>', dinheiro(p['valor']),
                       escape(p['conta_financeira_nome'] or 'Sem conta definida'), estado, acao))
    titulo_pendencia = 'A receber' if recebido else 'A pagar'
    if situacao == 'sem_pendencia':
        titulo_pendencia, pendente = 'Sem pendência', 0
    elif situacao == 'a_conciliar' and pendente:
        titulo_pendencia = 'A conciliar'
    cards = ''.join((cartao('Previsto', conta['previsto']), cartao('Valor considerado', total),
                     cartao('Recebido' if recebido else 'Pago', efetivado),
                     cartao(titulo_pendencia, pendente, destaque=True)))
    registro = 'recebimento' if recebido else 'pagamento'
    data_esperada = 'Recebimento esperado em' if recebido else 'Vence em'
    financeira = next((c['nome'] for c in financeiras if c['id'] == conta['conta_financeira_id']), 'Sem conta definida')
    rotulo_financeira = 'Conta de destino' if recebido else 'Conta de saída prevista'
    meio = ''
    if conta['meio'] and conta['meio'] != 'A definir':
        if not recebido:
            meio = f' · Meio de pagamento: {escape(conta["meio"])}'
        elif conta['conta_financeira_id'] is None:
            meio = f' · Referência anterior: {escape(conta["meio"])}'
    grupo = '' if recebido else f' · {grupo_despesa(conta)}'
    campos = '' if recebido else campos_despesa(conta['programada'], conta['variavel'], conta['pontual'])
    alerta = f'<p role="alert" class="erro">{escape(erro)}</p>' if erro else ''
    conciliacao = ''
    if not recebido:
        opcoes = ''.join(f'<option value="{chave}"{" selected" if situacao == chave else ""}>{rotulo}</option>' for chave, rotulo in SITUACOES.items())
        revisoes = [(data_br(e['data']), SITUACOES[e['situacao']], escape(e['motivo'])) for e in historico]
        conciliacao = f'''<section class="bloco" id="conciliacao"><h2>Conciliação</h2>
        <p>Confirme o que descobriu ao conferir a conta. Se tiver o valor e a data do pagamento, <a href="#baixas">registre a baixa</a>.</p>
        <form class="grade" method="post" action="/conta/conciliar">{ctx}
        <label>Situação<select name="situacao" required><option value="">Selecione</option>{opcoes}</select></label>
        <label>Motivo da decisão<input name="motivo" maxlength="300" required></label>
        <div><button>Salvar situação</button></div></form>
        {tabela(('Data','Situação','Motivo'), revisoes, 'Nenhuma revisão registrada.')}</section>'''
    entrada = form or {}
    rotulo_baixa = 'Em qual conta recebeu?' if recebido else 'De qual conta saiu?'
    dados_origem = (f'<p>Devolução vinculada ao <a href="/conta/{devolucao["original_id"]}">lançamento original</a>.</p>' if devolucao else '')
    form_baixa = f'''<form class="grade" method="post" action="/pagamento">{ctx}
    <input type="hidden" name="operacao" value="{operacao}">{campo_data('data','Data',hoje,digitada=entrada.get('data'))}
    {campo_valor('valor','Valor',inicial=entrada.get('valor',''))}
    {seletor_conta_financeira(financeiras,mes,rotulo_baixa,entrada.get('conta_financeira'))}<div><button>Registrar</button></div></form>''' if not devolucao else ''
    titulo_baixas = 'Movimentação da devolução' if devolucao else f'Registrar {registro}'
    confirmacao = '' if devolucao else f'''<section class="bloco"><h2>Atualizar valor confirmado</h2>
    <p>A previsão original continua disponível para comparação.</p>
    <form class="grade" method="post" action="/confirmado">{ctx}{campo_valor('valor','Valor confirmado')}
    <div><button>Confirmar valor</button></div></form></section>'''
    return pagina(conta['descricao'], f'''<header>{marca()}<nav aria-label="Orçamento">
    <a href="/?mes={mes}">Voltar ao mês</a><a href="/conciliacao?mes={mes}">A conciliar</a></nav></header>
    <div class="hero"><div><p class="rotulo">{conta['tipo'].upper()}</p><h1>{nome}</h1>
    <p>{escape(conta['categoria'])}{grupo} · {escape(conta['pessoa'])} · {data_esperada} {data_br(conta['vencimento'])}</p>
    <p>{rotulo_financeira}: {escape(financeira)}{meio}</p>{dados_origem}</div>
    <a class="link-acao" href="{revisao}">Revisar lançamento</a></div>
    {alerta}<div class="cards">{cards}</div>
    <section class="bloco" id="baixas"><h2>{titulo_baixas}</h2>{form_baixa}
    <p>Use o estorno para desfazer uma baixa lançada por engano. O caixa é recalculado na data original e a baixa fica no histórico.</p>
    {tabela(('Data','Valor','Conta usada','Situação','Ação'), linhas, 'Nenhum movimento registrado.')}</section>{conciliacao}{confirmacao}
    <section class="bloco"><h2>Classificação do lançamento</h2>
    <form class="grade" method="post" action="/conta/classificar">{ctx}
    {seletor_tipos(tipos, conta['tipo'], conta['tipo_conta_id'])}{campos}
    <div><button>Salvar classificação</button></div></form></section>
    <section class="bloco"><h2>{rotulo_financeira}</h2><form class="grade" method="post" action="/conta/financeira">{ctx}
    {seletor_conta_financeira(financeiras,mes,rotulo_financeira,conta['conta_financeira_id'])}
    <div><button>Salvar conta</button></div></form></section>''')
