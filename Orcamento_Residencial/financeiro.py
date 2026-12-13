from collections import defaultdict
from calendar import monthrange
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import re

from padroes import agrupar_previsoes
from conciliacao import contas_no_corte, falta_liquidar, valor_considerado


def dinheiro(valor):
    return ('- ' if valor < 0 else '') + 'R$ ' + f'{abs(valor) // 100:,}'.replace(',', '.') + f',{abs(valor) % 100:02d}'


def centavos(texto):
    texto = str(texto).strip()
    if ',' in texto:
        if not re.fullmatch(r'(\d+|\d{1,3}(\.\d{3})+),\d{1,2}', texto):
            raise ValueError('Informe um valor válido com até duas casas decimais.')
        texto = texto.replace('.', '').replace(',', '.')
    if not re.fullmatch(r'\d{1,10}(\.\d{1,2})?', texto):
        raise ValueError('Informe um valor válido com até duas casas decimais.')
    try:
        return int(Decimal(texto) * 100)
    except InvalidOperation as exc:
        raise ValueError('Valor inválido.') from exc


def mes_valido(mes):
    mes = mes.strip()
    mes_br = re.fullmatch(r'([0-9]{2})/?([0-9]{4})', mes)
    if mes_br:
        mes = f'{mes_br[2]}-{mes_br[1]}'
    if not re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])', mes):
        raise ValueError('Informe um período válido no formato MM/AAAA.')
    try:
        date.fromisoformat(mes + '-01')
    except ValueError as exc:
        raise ValueError('Informe um período válido no formato MM/AAAA.') from exc
    return mes


def data_valida(texto):
    texto = texto.strip()
    brasileira = re.fullmatch(r'[0-9]{8}|[0-9]{2}/[0-9]{2}/[0-9]{4}', texto)
    if brasileira:
        digitos = texto.replace('/', '')
        texto = f'{digitos[4:]}-{digitos[2:4]}-{digitos[:2]}'
    try:
        data = date.fromisoformat(texto).isoformat()
        if texto == data:
            return data
    except ValueError:
        pass
    raise ValueError('Informe uma data válida no formato DD/MM/AAAA.')


def hoje():
    return datetime.now(timezone(timedelta(hours=-3))).date().isoformat()


def fim_do_mes(mes):
    ano, numero = map(int, mes.split('-'))
    return f'{mes}-{monthrange(ano, numero)[1]:02d}'


def lancamentos_mes(db, casa, mes, referencia=None):
    fim = fim_do_mes(mes)
    contas = contas_no_corte(db, casa, min(fim, referencia or hoje()), fim, mes + '-01')
    previsoes, revisar = agrupar_previsoes(db, casa, mes, contas)
    return sorted([*contas, *previsoes], key=lambda c: (c['vencimento'], c['id'] or 0)), revisar


def participa_da_media(conta):
    return conta['tipo'] == 'despesa' and conta['programada'] != 0 and conta['variavel'] and not conta['pontual']


def resumo(db, casa, mes, referencia=None):
    referencia = referencia or hoje()
    corte = min(fim_do_mes(mes), referencia)
    contas, revisar = lancamentos_mes(db, casa, mes, referencia)
    fluxo = db.execute('''
        SELECT c.tipo, SUM(p.valor) valor FROM pagamento_ativo p JOIN conta c ON c.id=p.conta_id
        WHERE c.casa_id=? AND p.data BETWEEN ? AND ? GROUP BY c.tipo
    ''', (casa, mes + '-01', corte)).fetchall()
    realizado = {f['tipo']: f['valor'] for f in fluxo}
    previsto = defaultdict(int)
    confirmado = defaultdict(int)
    pendente = defaultdict(int)
    incerto = 0
    variavel_comprometido = defaultdict(int)
    for c in contas:
        previsto[c['tipo']] += c['previsto']
        confirmado[c['tipo']] += c['confirmado'] or 0
        falta = falta_liquidar(c)
        if c['situacao'] == 'a_conciliar':
            incerto += falta
        elif c['situacao'] != 'sem_pendencia':
            pendente[c['tipo']] += falta
        if participa_da_media(c):
            incluido = valor_considerado(c) if c['situacao'] in ('normal', 'em_aberto') else 0
            variavel_comprometido[c['categoria']] += max(incluido, c['pago'])

    # A projeção do mês corrente absorve as contas antigas uma vez. Meses futuros
    # estimam o próprio fluxo, sem repetir o mesmo atraso em todas as colunas.
    atrasos = 0
    if mes == referencia[:7]:
        anteriores = contas_no_corte(db, casa, corte, (date.fromisoformat(mes + '-01') - timedelta(days=1)).isoformat())
        for c in anteriores:
            if c['tipo'] == 'despesa' and c['situacao'] in ('normal', 'em_aberto'):
                atrasos += falta_liquidar(c)
            elif c['situacao'] == 'a_conciliar':
                incerto += falta_liquidar(c)

    meses = [r['mes'] for r in db.execute('''
        SELECT mes FROM mes_encerrado WHERE casa_id=? AND mes<? ORDER BY mes DESC LIMIT 3
    ''', (casa, mes))]
    historico = defaultdict(lambda: defaultdict(int))
    for anterior in meses:
        for r in contas_no_corte(db, casa, corte, fim_do_mes(anterior), anterior + '-01'):
            if participa_da_media(r):
                observado = r['confirmado'] if r['situacao'] != 'sem_pendencia' else None
                if observado is not None or r['pago']:
                    historico[r['categoria']][anterior] += observado if observado is not None else r['pago']
    ajustes = dict(db.execute('SELECT categoria,valor FROM estimativa WHERE casa_id=? AND mes=?', (casa, mes)))
    projecoes = []
    for categoria in sorted(historico.keys() | ajustes.keys() | variavel_comprometido.keys()):
        total = sum(historico[categoria].values())
        media = (total + len(meses) // 2) // len(meses) if meses and categoria in historico else None
        estimado = ajustes.get(categoria, media)
        comprometido = variavel_comprometido[categoria]
        projecoes.append((categoria, estimado, comprometido, max(0, (estimado or 0) - comprometido), media, categoria in ajustes))
    reserva = sum(p[3] for p in projecoes)
    caixa = realizado.get('receita', 0) - realizado.get('despesa', 0)
    return dict(contas=contas, revisar_padroes=revisar, realizado=realizado, previsto=previsto, confirmado=confirmado,
                pendente=pendente, atrasos=atrasos, incerto=incerto, corte=corte,
                projecoes=projecoes, meses=meses, reserva=reserva, caixa=caixa,
                projetado=caixa + pendente['receita'] - pendente['despesa'] - atrasos - reserva)
