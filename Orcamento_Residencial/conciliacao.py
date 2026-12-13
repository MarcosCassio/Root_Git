import re


SITUACOES = {
    'a_conciliar': 'A conciliar',
    'em_aberto': 'Em aberto confirmado',
    'sem_pendencia': 'Sem pendência',
}


def valor_considerado(conta):
    return conta['confirmado'] if conta['confirmado'] is not None else conta['previsto']


def falta_liquidar(conta):
    return max(0, valor_considerado(conta) - conta['pago'])


def contas_no_corte(db, casa, corte, fim, inicio=None):
    periodo = 'c.vencimento<=?' if inicio is None else 'c.vencimento BETWEEN ? AND ?'
    datas = (fim,) if inicio is None else (inicio, fim)
    return db.execute(f'''
        SELECT c.*, l.padrao_id, f.nome conta_financeira_nome,
            COALESCE((SELECT SUM(p.valor) FROM pagamento_ativo p WHERE p.conta_id=c.id AND p.data<=?),0) pago,
            COALESCE((SELECT r.situacao FROM conciliacao_conta r WHERE r.conta_id=c.id AND r.data<=?
                      ORDER BY r.data DESC,r.id DESC LIMIT 1),'normal') situacao
        FROM conta c LEFT JOIN padrao_lancamento l ON l.conta_id=c.id
        LEFT JOIN conta_financeira f ON f.id=c.conta_financeira_id
        WHERE c.casa_id=? AND c.cancelada_em IS NULL AND {periodo}
        ORDER BY c.vencimento,c.id
    ''', (corte, corte, casa, *datas)).fetchall()


def fila(db, casa, corte):
    contas = contas_no_corte(db, casa, corte, '9999-12-31')
    return [c for c in contas if c['situacao'] == 'a_conciliar' and falta_liquidar(c) > 0]


def buscar_lancamento(db, casa, identificador):
    if not re.fullmatch(r'[0-9]{1,19}', str(identificador or '')) or int(identificador) > 2**63 - 1:
        return None
    return db.execute('SELECT * FROM conta WHERE id=? AND casa_id=?', (int(identificador), casa)).fetchone()


def historico_conciliacao(db, conta):
    return db.execute('''SELECT * FROM conciliacao_conta WHERE conta_id=? ORDER BY data DESC,id DESC''',
                      (conta,)).fetchall()


def movimentos(db, conta):
    return db.execute('''SELECT p.*,e.data estornado_em,e.motivo motivo_estorno,f.nome conta_financeira_nome,
                                r.substituta_id,s.original_id
                         FROM pagamento p LEFT JOIN estorno_pagamento e ON e.pagamento_id=p.id
                         LEFT JOIN conta_financeira f ON f.id=p.conta_financeira_id
                         LEFT JOIN correcao_baixa r ON r.original_id=p.id
                         LEFT JOIN correcao_baixa s ON s.substituta_id=p.id
                         WHERE p.conta_id=? ORDER BY p.data,p.id''', (conta,)).fetchall()


def registrar_baixa(db, conta, data, valor, operacao, financeira=None):
    if not re.fullmatch(r'[A-Za-z0-9_-]{32,64}', operacao or ''):
        raise ValueError('Atualize o lançamento antes de registrar a baixa.')
    nova = db.execute('''INSERT INTO pagamento(conta_id,data,valor,operacao,conta_financeira_id) VALUES(?,?,?,?,?)
                         ON CONFLICT(conta_id,operacao) DO NOTHING RETURNING id''', (conta, data, valor, operacao, financeira)).fetchone()
    if nova:
        return nova['id']
    existente = db.execute('SELECT id,data,valor,conta_financeira_id FROM pagamento WHERE conta_id=? AND operacao=?', (conta, operacao)).fetchone()
    if tuple(existente)[1:] != (data, valor, financeira):
        raise ValueError('Esta operação já foi enviada. Confira o histórico e atualize a página.')
    return existente['id']


def vincular_conta_da_baixa(db, lancamento, pagamento, financeira):
    atualizado = db.execute('''UPDATE pagamento SET conta_financeira_id=? WHERE id=? AND conta_id=?
                                AND NOT EXISTS (SELECT 1 FROM estorno_pagamento e WHERE e.pagamento_id=pagamento.id)''',
                            (financeira, pagamento, lancamento))
    if atualizado.rowcount == 0:
        raise ValueError('Movimentação ausente ou estornada.')


def motivo_revisao(motivo):
    motivo = ' '.join(motivo.split())
    if not 1 <= len(motivo) <= 300:
        raise ValueError('Informe um motivo com até 300 caracteres.')
    return motivo


def estornar(db, conta, pagamento, data, motivo):
    motivo = motivo_revisao(motivo)
    if not db.execute('SELECT 1 FROM pagamento WHERE id=? AND conta_id=?', (pagamento, conta)).fetchone():
        raise ValueError('Movimentação não encontrada neste lançamento.')
    db.execute('''INSERT INTO estorno_pagamento(pagamento_id,data,motivo) VALUES(?,?,?)
                  ON CONFLICT(pagamento_id) DO NOTHING''', (pagamento, data, motivo))


def registrar_conciliacao(db, conta, data, situacao, motivo):
    if situacao not in SITUACOES:
        raise ValueError('Selecione uma situação válida.')
    motivo = motivo_revisao(motivo)
    if not db.in_transaction:
        db.execute('BEGIN IMMEDIATE')
    anterior = db.execute('''SELECT situacao FROM conciliacao_conta WHERE conta_id=?
                             ORDER BY data DESC,id DESC LIMIT 1''', (conta,)).fetchone()
    if anterior and anterior['situacao'] == situacao:
        return
    db.execute('INSERT INTO conciliacao_conta(conta_id,data,situacao,motivo) VALUES(?,?,?,?)',
               (conta, data, situacao, motivo))
