from financeiro import fim_do_mes, resumo
from saldos import saldos_em


def serie_do_ano(db, casa, ano, hoje):
    serie = []
    for n in range(1, 13):
        mes = f'{ano}-{n:02d}'
        dados = resumo(db, casa, mes, hoje)
        ocorreu = mes <= hoje[:7]
        contas = saldos_em(db, casa, min(fim_do_mes(mes), hoje)) if ocorreu else ()
        completo = bool(contas) and all(c['saldo'] is not None for c in contas)
        serie.append(dict(mes=mes,
            receitas=(dados['previsto']['receita'], dados['confirmado']['receita'], dados['realizado'].get('receita', 0) if ocorreu else None),
            despesas=(dados['previsto']['despesa'], dados['confirmado']['despesa'], dados['realizado'].get('despesa', 0) if ocorreu else None),
            saldo=sum(c['saldo'] for c in contas) if completo else None))
    return serie
