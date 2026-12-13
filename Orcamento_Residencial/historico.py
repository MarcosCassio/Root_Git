from datetime import date

from financeiro import lancamentos_mes


def deslocar_mes(mes, deslocamento):
    ano, numero = map(int, mes.split('-'))
    ano, indice = divmod(ano * 12 + numero - 1 + deslocamento, 12)
    return date(ano, indice + 1, 1).isoformat()[:7]


def movimentos_mes(db, casa, mes):
    return db.execute('''SELECT c.*, l.padrao_id, p.data AS data_movimento, p.valor AS valor_movimento
                          FROM pagamento_ativo p JOIN conta c ON c.id=p.conta_id
                          LEFT JOIN padrao_lancamento l ON l.conta_id=c.id
                         WHERE c.casa_id=? AND p.data BETWEEN ? AND ? ORDER BY p.data,p.id''',
                      (casa, mes + '-01', mes + '-31')).fetchall()


def grade_mensal(db, casa, fim, tamanho, modo, referencia=None):
    meses = [deslocar_mes(fim, n) for n in range(1 - tamanho, 1)]
    grupos = {}
    revisar = 0
    for mes in meses:
        if modo == 'caixa':
            registros = movimentos_mes(db, casa, mes)
        else:
            registros, conflitos = lancamentos_mes(db, casa, mes, referencia)
            revisar += len(conflitos)
        for r in registros:
            nome = r['descricao']
            if r['padrao_id'] is not None:
                chave = ('padrao', r['padrao_id'])
            else:
                chave = (r['tipo'], nome.casefold(), r['categoria'].casefold(), r['pessoa'].casefold())
            if chave not in grupos:
                grupos[chave] = dict(nome=nome, tipo=r['tipo'], categoria=r['categoria'], pessoa=r['pessoa'], meses={})
            grupos[chave]['meses'].setdefault(mes, []).append(r)
    ordenados = sorted(grupos.values(), key=lambda g: (g['tipo'] != 'receita', g['nome'].casefold(), g['pessoa'].casefold()))
    return meses, ordenados, revisar
