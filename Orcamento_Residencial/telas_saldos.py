from html import escape

from financeiro import dinheiro
from telas import MESES, campo_data, campo_texto, campo_valor, cartao, contexto, data_br, pagina, seletor_conta_financeira, tabela, valor
from telas_planejamento import topo


def alerta_erro(erro):
    return f'<p role="alert" class="erro">{escape(erro)}</p>' if erro else ''


def pagina_contas_financeiras(mes, contas, transferencias, sem_conta, hoje, csrf, operacao, erro=''):
    ctx = contexto(mes, csrf)
    conhecidas = [c for c in contas if c['saldo'] is not None]
    resumo_contas = cartao('Total das contas com saldo inicial', sum(c['saldo'] for c in conhecidas),
                           f'{len(conhecidas)} de {len(contas)} contas com saldo inicial', True) if conhecidas else ''
    linhas = [(f'<a href="/conta-financeira/{c["id"]}?mes={mes}"><strong>{escape(c["nome"])}</strong></a>'
               + ('<small>Arquivada</small>' if c['arquivada_em'] else ''),
               data_br(c['data_inicial']) if c['data_inicial'] else 'A configurar', valor(c['saldo'])) for c in contas]
    linhas_transferencias = []
    for t in transferencias:
        if t['estornada_em']:
            acao = f'Estornada em {data_br(t["estornada_em"])}<small>{escape(t["motivo_estorno"])}</small>'
        else:
            acao = f'''<details><summary>Estornar</summary><form class="estorno" method="post" action="/transferencia/estornar">{ctx}
            <input type="hidden" name="transferencia" value="{t['id']}"><label>Motivo<input name="motivo" required maxlength="300"></label>
            <button>Confirmar estorno</button></form></details>'''
        linhas_transferencias.append((data_br(t['data']), escape(t['origem']), escape(t['destino']), dinheiro(t['valor']), escape(t['descricao']), acao))
    form_transferencia = '<p>É preciso ter duas contas ativas para registrar uma transferência.</p>'
    if sum(not c['arquivada_em'] for c in contas) >= 2:
        form_transferencia = f'''<form class="grade" method="post" action="/transferencia">{ctx}
        <input type="hidden" name="operacao" value="{operacao}">
        {seletor_conta_financeira(contas,mes,'Conta de origem',nome='origem',obrigatoria=True,link=False)}
        {seletor_conta_financeira(contas,mes,'Conta de destino',nome='destino',obrigatoria=True,link=False)}
        {campo_data('data','Data da transferência',hoje)}{campo_valor('valor','Valor')}
        {campo_texto('descricao','Descrição (opcional)','Ex.: Mover para a conta da casa')}
        <div><button>Registrar transferência</button></div></form>'''
    ultimas = [(f'<a href="/conta/{p["lancamento_id"]}#baixa-{p["id"]}">{escape(p["descricao"])}</a>',
                data_br(p['data']), 'Recebimento' if p['tipo'] == 'receita' else 'Pagamento', dinheiro(p['valor'])) for p in sem_conta]
    return pagina('Contas financeiras', f'''{topo(mes)}<div class="hero"><div><h1>Contas financeiras</h1>
    <p>Saldos calculados até {data_br(hoje)}, a partir do saldo inicial e das baixas vinculadas.</p></div></div>
    {alerta_erro(erro)}<section class="bloco"><h2>Saldos por conta</h2>{resumo_contas}
    {tabela(('Conta','Data do saldo inicial','Saldo calculado'),linhas,'Cadastre uma conta para acompanhar seu saldo.')}
    <p>Abra uma conta para informar o saldo inicial e consultar o extrato.</p>
    <form class="grade" method="post" action="/conta-financeira">{ctx}
    {campo_texto('nome','Nome da conta','Ex.: Conta principal ou Dinheiro',True)}
    <div><button>Cadastrar conta</button></div></form>
    <nav aria-label="Registrar previsão ou despesa"><a href="/?mes={mes}&amp;novo=receita#novo-lancamento">Prever receita</a>
    <a href="/?mes={mes}&amp;novo=despesa#novo-lancamento">Cadastrar despesa</a></nav></section>
    <section class="bloco" id="transferencias"><h2>Transferências</h2>
    <p>Uma transferência reduz o saldo da origem e aumenta o do destino pelo mesmo valor.</p>{form_transferencia}
    {tabela(('Data','Origem','Destino','Valor','Descrição','Ação'), linhas_transferencias, 'Nenhuma transferência registrada.')}</section>
    <section class="bloco" id="baixas-sem-conta"><h2>Baixas sem conta vinculada · {len(sem_conta)}</h2>
    <p>Essas baixas entram no fluxo da casa. Se souber qual conta foi usada, selecione-a no lançamento para incluir o movimento no saldo daquela conta.</p>
    {tabela(('Lançamento','Data','Movimento','Valor'), ultimas, 'Todas as baixas têm conta vinculada.')}</section>''')


def pagina_extrato(mes, conta, movimentos, hoje, csrf, erro=''):
    ctx = contexto(mes, csrf)
    saldo = conta['saldo_inicial']
    inicial = dinheiro(saldo).replace('R$ ', '').replace('- ', '-') if saldo is not None else ''
    linhas = []
    for m in movimentos:
        descricao = escape(m['descricao'])
        if m['lancamento_id']:
            descricao = f'<a href="/conta/{m["lancamento_id"]}">{descricao}</a>'
        else:
            descricao = f'<a href="/contas-financeiras?mes={mes}#transferencias">{descricao}</a>'
        entra_no_saldo = '—' if not conta['data_inicial'] else ('Sim' if m['data'] >= conta['data_inicial'] else 'Anterior ao saldo inicial')
        linhas.append((data_br(m['data']), descricao, dinheiro(m['valor']), entra_no_saldo))
    resultado = cartao('Saldo calculado', conta['saldo'], f'Até {data_br(hoje)}', True) if conta['saldo'] is not None else ''
    arquivada = conta['arquivada_em']
    acao = 'Reativar conta' if arquivada else 'Arquivar conta'
    efeito = (f'Arquivada em {data_br(arquivada)}. Ao reativar, a conta volta às listas de seleção.' if arquivada
              else 'A conta deixa de aparecer nas novas movimentações. O saldo e o extrato ficam disponíveis nesta página.')
    arquivo = f'''<section class="bloco"><details><summary>{acao}</summary><p>{efeito}</p>
    <form method="post" action="/conta-financeira/arquivar">{ctx}
    <input type="hidden" name="conta_financeira" value="{conta['id']}">
    <input type="hidden" name="restaurar" value="{int(bool(arquivada))}"><button>{acao}</button></form></details></section>'''
    return pagina(conta['nome'], f'''{topo(mes)}<div class="hero"><div><h1>{escape(conta['nome'])}</h1><p>Extrato das baixas e transferências vinculadas.</p></div></div>
    {alerta_erro(erro)}{resultado}<section class="bloco"><h2>Saldo inicial</h2>
    <p>Informe o valor que a conta tinha no início do dia escolhido. As movimentações desse dia em diante entram no cálculo. Pode ser zero ou negativo.</p>
    <form class="grade" method="post" action="/saldo-inicial">{ctx}
    <input type="hidden" name="conta_financeira" value="{conta['id']}">
    {campo_data('data','Data do saldo inicial',conta['data_inicial'] or hoje)}
    {campo_valor('valor','Valor no início do dia',inicial=inicial,permitir_negativo=True)}<div><button>Salvar saldo inicial</button></div></form></section>
    <section class="bloco"><h2>Extrato · últimos 100 movimentos</h2>
    {tabela(('Data','Descrição','Valor','Considerado no saldo'),linhas,'Nenhum movimento vinculado a esta conta.')}</section>{arquivo}''')


def grafico_de_linhas(chave, titulo, series):
    observados = [v for _, _, pontos in series for v in pontos if v is not None]
    if not observados:
        return '<p>Sem valores disponíveis neste ano.</p>'
    minimo, maximo = min(0, min(observados)), max(0, max(observados))
    if maximo == minimo:
        maximo += 100
    esquerda, direita, topo_y, base = 135, 790, 14, 180

    def posicao_x(indice):
        return esquerda + (direita - esquerda) * indice / 11

    def posicao_y(v):
        return base - (base - topo_y) * (v - minimo) / (maximo - minimo)

    grade, marcas, legenda = [], [], []
    niveis = range(5)
    for i in niveis:
        v = minimo + (maximo - minimo) * i // (len(niveis) - 1)
        y = posicao_y(v)
        grade.append(f'<line class="grade-grafico" x1="{esquerda}" x2="{direita}" y1="{y:.1f}" y2="{y:.1f}"/>'
                     f'<text x="{esquerda - 10}" y="{y + 4:.1f}" text-anchor="end">{dinheiro(v)}</text>')
    for i, mes in enumerate(MESES):
        grade.append(f'<text x="{posicao_x(i):.1f}" y="206" text-anchor="middle">{mes[:3]}</text>')
    for rotulo, estilo, pontos in series:
        legenda.append(f'<li><span class="amostra {estilo}" aria-hidden="true"></span>{rotulo}</li>')
        segmento = []
        for i, v in enumerate([*pontos, None]):
            if v is None:
                if segmento:
                    caminho = ' '.join(f'{x:.1f},{y:.1f}' for x, y in segmento)
                    marcas.append(f'<polyline class="curva {estilo}" points="{caminho}"/>')
                segmento = []
                continue
            x, y = posicao_x(i), posicao_y(v)
            marcas.append(f'<circle class="ponto {estilo}" cx="{x:.1f}" cy="{y:.1f}" r="2.7"/>')
            segmento.append((x, y))
    return (f'<ul class="legenda-grafico">{"".join(legenda)}</ul><div class="tabela grafico-scroll" tabindex="0">'
            f'<svg class="grafico" role="img" aria-labelledby="grafico-{chave}" viewBox="0 0 830 218">'
            f'<title id="grafico-{chave}">{titulo}. Valores mensais na tabela abaixo.</title>{"".join(grade)}{"".join(marcas)}</svg></div>')


def pagina_graficos(mes, ano, serie):
    blocos = []
    for chave, titulo in (('receitas','Receitas'),('despesas','Despesas')):
        nomes = ('Previsto','Confirmado','Realizado')
        estilos = ('previsto','confirmado','realizado')
        dados = [(nome, estilo, [r[chave][i] for r in serie]) for i, (nome, estilo) in enumerate(zip(nomes, estilos))]
        blocos.append(f'<section class="bloco"><h2>{titulo} por mês</h2>{grafico_de_linhas(chave,titulo,dados)}</section>')
    saldos = grafico_de_linhas('saldo','Saldo das contas',[('Saldo calculado','realizado',[r['saldo'] for r in serie])])
    linhas = [(f'<a href="/?mes={r["mes"]}">{mes_nome}</a>', *(valor(v) for v in (*r['receitas'], *r['despesas'], r['saldo'])))
              for mes_nome, r in zip(MESES, serie)]
    return pagina('Gráficos anuais', f'''{topo(mes)}<div class="hero"><div><h1>Gráficos anuais</h1>
    <p>Janeiro a dezembro de {ano}. Previsto e confirmado seguem o mês do lançamento. O realizado segue a data do recebimento ou pagamento.</p></div>
    <form class="linha" method="get"><label>Ano<input name="ano" value="{ano}" inputmode="numeric" maxlength="4" pattern="[0-9]{{4}}" required></label>
    <button class="secundario">Ver ano</button></form></div>{''.join(blocos)}
    <section class="bloco"><h2>Saldo das contas por mês</h2><p>O saldo aparece quando todas as contas têm base para o período. Considera as baixas vinculadas e as transferências.</p>{saldos}</section>
    <section class="bloco"><h2>Valores por mês</h2>{tabela(('Mês','Receita prevista','Receita confirmada','Receita realizada',
    'Despesa prevista','Despesa confirmada','Despesa realizada','Saldo das contas'),linhas,'',ampla=True)}</section>''')
