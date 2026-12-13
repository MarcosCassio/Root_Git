import json
import secrets
from html import escape

from conciliacao import valor_considerado
from financeiro import dinheiro
from telas import campo_data, campo_texto, campo_valor, contexto, data_br, pagina, seletor_conta_financeira, seletor_tipos, tabela
from telas_planejamento import topo


ROTULOS = {
    'descricao': 'Descrição', 'pessoa': 'Pessoa', 'meio': 'Referência', 'categoria': 'Tipo de conta',
    'conta_financeira_id': 'Conta financeira', 'vencimento': 'Data prevista', 'previsto': 'Valor previsto',
    'confirmado': 'Valor confirmado', 'variavel': 'Valor variável', 'pontual': 'Excluída da média',
    'programada': 'Despesa programada', 'cancelada_em': 'Cancelado em',
}
MOTIVO = '<label>Motivo da alteração<input name="motivo" required maxlength="300"></label>'


def valor_no_campo(valor):
    return dinheiro(valor).removeprefix('R$ ') if valor is not None else ''


def campo_historico(campo, valor, nomes):
    if valor is None:
        return '—'
    if campo in ('previsto', 'confirmado'):
        return dinheiro(valor)
    if campo in ('vencimento', 'cancelada_em'):
        return data_br(valor)
    if campo == 'conta_financeira_id':
        return nomes.get(valor, 'Conta financeira')
    if campo in ('variavel', 'pontual', 'programada'):
        return 'Sim' if valor else 'Não'
    return str(valor)


def tabela_revisoes(historico, financeiras):
    nomes = {c['id']: c['nome'] for c in financeiras}
    linhas = []
    eventos = {'edicao': 'Edição', 'cancelamento': 'Cancelamento', 'restauracao': 'Restauração'}
    for r in historico:
        antes, depois = json.loads(r['antes']), json.loads(r['depois'])
        mudancas = '<br>'.join(escape(f'{ROTULOS[c]} · {campo_historico(c, antes.get(c), nomes)} → '
                                      f'{campo_historico(c, v, nomes)}') for c, v in depois.items() if c in ROTULOS)
        linhas.append((data_br(r['registrado_em'][:10]), eventos[r['evento']], escape(r['motivo']), mudancas or '—'))
    return tabela(('Data', 'Revisão', 'Motivo', 'Alterações'), linhas, 'Nenhuma revisão registrada.')


def formulario_edicao(conta, ativos, original, tipos, financeiras, ctx):
    mes = conta['vencimento'][:7]
    receita = conta['tipo'] == 'receita'
    rotulo = 'Data prevista do recebimento' if receita else 'Vencimento'
    valores = '<p>Você pode atualizar os dados do lançamento. Para mudar valor, data ou conta de uma baixa, abra a movimentação abaixo.</p>'
    if original:
        valores = '<p>Para revisar o valor ou a data da devolução, estorne a baixa no detalhe e registre a devolução correta no lançamento original.</p>'
    elif not ativos:
        valores = f'''<p>Previsão atual de {dinheiro(valor_considerado(conta))} em {data_br(conta['vencimento'])}.
        Ao salvar, os novos dados passam a compor o orçamento.</p>{campo_data('vencimento',rotulo,conta['vencimento'])}
        {campo_valor('previsto','Valor previsto',inicial=valor_no_campo(conta['previsto']))}
        {campo_valor('confirmado','Valor confirmado (opcional)',False,valor_no_campo(conta['confirmado']))}'''
    return f'''<section class="bloco"><h2>Editar lançamento</h2><form class="grade" method="post" action="/conta/editar">{ctx}
    {campo_texto('descricao','Descrição','',True,conta['descricao'])}{seletor_tipos(tipos,conta['tipo'],conta['tipo_conta_id'])}
    {campo_texto('pessoa','Pessoa','Ex.: Casa',inicial=conta['pessoa'])}
    {campo_texto('meio','Referência (opcional)','',inicial=conta['meio'])}
    {seletor_conta_financeira(financeiras,mes,'Conta prevista',conta['conta_financeira_id'])}
    {valores}{MOTIVO}<div><button>Salvar alterações</button></div></form></section>'''


def formulario_cancelamento(conta, ativos, original, ctx):
    if conta['cancelada_em'] and original:
        return ''
    if conta['cancelada_em']:
        return f'''<section class="bloco"><h2>Restaurar lançamento</h2>
        <p>A previsão de {dinheiro(valor_considerado(conta))} volta ao orçamento na data {data_br(conta['vencimento'])}.</p>
        <form class="grade" method="post" action="/conta/restaurar">{ctx}{MOTIVO}<div><button>Restaurar lançamento</button></div></form></section>'''
    if ativos:
        return ''
    return f'''<section class="bloco"><details><summary>Cancelar lançamento</summary>
    <p>A previsão de {dinheiro(valor_considerado(conta))} em {data_br(conta['vencimento'])} sai do orçamento e continua no histórico.</p>
    <form class="grade" method="post" action="/conta/cancelar">{ctx}{MOTIVO}<div><button>Confirmar cancelamento</button></div></form>
    </details></section>'''


def formulario_correcao(baixa, mes, financeiras, ctx):
    id_baixa = baixa['id']
    data = data_br(baixa['data'])
    antigo = dinheiro(baixa['valor'])
    conta = escape(baixa['conta_financeira_nome'] or 'Sem conta definida')
    return f'''<details id="corrigir-baixa-{id_baixa}"><summary>{data} · {antigo} · {conta}</summary>
    <form class="grade" method="post" action="/pagamento/corrigir" data-prever="correcao">{ctx}
    <input type="hidden" name="pagamento" value="{id_baixa}">
    <input type="hidden" name="operacao" value="{secrets.token_urlsafe(24)}">
    {campo_data('data','Data correta',baixa['data'],identificador=f'data-baixa-{id_baixa}')}
    {campo_valor('valor','Valor correto',inicial=valor_no_campo(baixa['valor']))}
    {seletor_conta_financeira(financeiras,mes,'Conta usada',baixa['conta_financeira_id'],link=False,historica=True)}
    {MOTIVO}<p><output>O saldo será recalculado com os dados informados.</output></p>
    <div><button>Confirmar correção</button></div></form></details>'''


def secao_devolucoes(conta, devolucoes, limite, hoje, financeiras, ctx):
    receita = conta['tipo'] == 'receita'
    mes = conta['vencimento'][:7]
    efeito = 'Saída' if receita else 'Entrada'
    linhas = [(data_br(d['vencimento']), f'<a href="/conta/{d["id"]}">{escape(d["descricao"])}</a>',
               'Estornada' if d['cancelada_em'] else dinheiro(d['realizado'])) for d in devolucoes]
    lista = tabela(('Data', 'Devolução', 'Valor no caixa'), linhas, 'Nenhuma devolução registrada.') if devolucoes else ''
    formulario = ''
    if limite and not conta['cancelada_em']:
        formulario = f'''<details><summary>Registrar devolução</summary>
        <p>O movimento original permanece no histórico. A devolução entra no caixa na data em que ocorreu.</p>
        <p>Valor disponível para devolução até hoje: <strong>{dinheiro(limite)}</strong>.</p>
        <form class="grade" method="post" action="/conta/devolucao" data-prever="{efeito}">{ctx}
        <input type="hidden" name="operacao" value="{secrets.token_urlsafe(24)}">
        {campo_data('data','Data da devolução',hoje,identificador='data-devolucao')}
        {campo_valor('valor','Valor devolvido')}
        {seletor_conta_financeira(financeiras,mes,'Conta de saída' if receita else 'Conta de entrada',link=False)}
        {campo_texto('descricao','Descrição (opcional)','Ex.: Reembolso da compra')}
        <p><output>{efeito} no caixa na data informada.</output></p><div><button>Registrar devolução</button></div></form></details>'''
    if not (lista or formulario):
        return ''
    return f'<section class="bloco"><h2>Devoluções vinculadas</h2>{lista}{formulario}</section>'


def pagina_revisao(conta, movimentos, historico, devolucoes, original, limite, tipos, financeiras, csrf, hoje, erro=''):
    mes = conta['vencimento'][:7]
    id_conta = conta['id']
    ctx = contexto(mes, csrf) + f'<input type="hidden" name="conta" value="{id_conta}">'
    ativos = [m for m in movimentos if not m['estornado_em']]
    alerta = f'<p role="alert" class="erro">{escape(erro)}</p>' if erro else ''
    estado = f'Cancelado em {data_br(conta["cancelada_em"])}' if conta['cancelada_em'] else f'Previsão de {data_br(conta["vencimento"])}'
    origem = f'<p>Devolução do <a href="/conta/{original["original_id"]}">lançamento original</a>.</p>' if original else ''
    edicao = '' if conta['cancelada_em'] else formulario_edicao(conta, ativos, original, tipos, financeiras, ctx)
    correcao = ''
    if ativos and not original:
        formularios = ''.join(formulario_correcao(m, mes, financeiras, ctx) for m in ativos)
        correcao = f'''<section class="bloco" id="corrigir-baixas"><h2>Corrigir baixa registrada por engano</h2>
        <p>A baixa original ficará estornada no histórico. A substituta será registrada na data correta.</p>{formularios}</section>'''
    devolucao = '' if original else secao_devolucoes(conta, devolucoes, limite, hoje, financeiras, ctx)
    linhas_baixas = [(data_br(m['data']), dinheiro(m['valor']), escape(m['conta_financeira_nome'] or 'Sem conta definida'),
                     'Registrada' if not m['estornado_em'] else f'Estornada em {data_br(m["estornado_em"])}<small>{escape(m["motivo_estorno"])}</small>')
                    for m in movimentos]
    baixas = f'''<section class="bloco"><h2>Histórico de baixas</h2>
    {tabela(('Data', 'Valor', 'Conta usada', 'Situação'), linhas_baixas, '')}</section>''' if linhas_baixas else ''
    return pagina('Revisar lançamento', f'''{topo(mes)}<div class="hero"><div><h1>{escape(conta['descricao'])}</h1>
    <p>{estado}</p>{origem}</div><nav aria-label="Lançamento"><a href="/conta/{id_conta}">Ver lançamento</a>
    <a href="/cancelados?mes={mes}">Ver cancelados</a></nav></div>{alerta}{edicao}
    {formulario_cancelamento(conta,ativos,original,ctx)}{correcao}{devolucao}{baixas}
    <section class="bloco"><h2>Histórico de revisões</h2>{tabela_revisoes(historico,financeiras)}</section>
    <script src="/revisoes.js" defer></script>''')


def pagina_cancelados(mes, contas):
    linhas = [(f'<a href="/revisar-lancamento?conta={c["id"]}">{escape(c["descricao"])}</a>',
               'Receita' if c['tipo'] == 'receita' else 'Despesa', data_br(c['vencimento']),
               dinheiro(valor_considerado(c)), data_br(c['cancelada_em'])) for c in contas]
    return pagina('Lançamentos cancelados', f'''{topo(mes)}<div class="hero"><div><h1>Lançamentos cancelados</h1>
    <p>Consulte o motivo do cancelamento e restaure a previsão, se necessário.</p></div></div>
    <section class="bloco">{tabela(('Lançamento','Tipo','Data prevista','Valor','Cancelado em'),linhas,'Nenhum lançamento cancelado.')}</section>''')
