import re


def saldos_em(db, casa, data):
    return db.execute('''SELECT f.id,f.nome,f.arquivada_em,s.data AS data_inicial,s.valor AS saldo_inicial,
        CASE WHEN s.data<=? THEN s.valor + COALESCE((
            SELECT SUM(m.valor) FROM movimento_financeiro m
            WHERE m.conta_financeira_id=f.id AND m.data BETWEEN s.data AND ?
        ),0) END saldo
        FROM conta_financeira f LEFT JOIN saldo_inicial s ON s.conta_financeira_id=f.id
        WHERE f.casa_id=? ORDER BY f.arquivada_em IS NOT NULL,f.nome COLLATE NOCASE,f.id''', (data, data, casa)).fetchall()


def definir_saldo_inicial(db, financeira, data, valor):
    db.execute('''INSERT INTO saldo_inicial(conta_financeira_id,data,valor) VALUES(?,?,?)
                  ON CONFLICT(conta_financeira_id) DO UPDATE SET data=excluded.data,valor=excluded.valor''',
               (financeira, data, valor))


def extrato(db, conta, data):
    return db.execute('''SELECT data,valor,descricao,lancamento_id,transferencia_id FROM movimento_financeiro
                          WHERE conta_financeira_id=? AND data<=? ORDER BY data DESC,lancamento_id DESC,transferencia_id DESC LIMIT 100''',
                      (conta, data)).fetchall()


def baixas_sem_conta(db, casa, data):
    return db.execute('''SELECT p.id,p.data,p.valor,c.id lancamento_id,c.descricao,c.tipo
                          FROM pagamento_ativo p JOIN conta c ON c.id=p.conta_id
                          WHERE c.casa_id=? AND p.conta_financeira_id IS NULL AND p.data<=?
                          ORDER BY p.data DESC,p.id DESC''', (casa, data)).fetchall()


def listar_transferencias(db, casa):
    return db.execute('''SELECT t.*,a.nome origem,b.nome destino FROM transferencia t
                          JOIN conta_financeira a ON a.id=t.origem_id JOIN conta_financeira b ON b.id=t.destino_id
                          WHERE t.casa_id=? ORDER BY t.data DESC,t.id DESC LIMIT 50''', (casa,)).fetchall()


def transferir(db, casa, origem, destino, data, valor, descricao, operacao):
    if origem is None or destino is None or origem == destino:
        raise ValueError('Selecione duas contas diferentes para a transferência.')
    if not re.fullmatch(r'[A-Za-z0-9_-]{32,64}', operacao or ''):
        raise ValueError('Atualize a página antes de registrar a transferência.')
    if valor <= 0:
        raise ValueError('Informe um valor de transferência maior que zero.')
    dados = (origem, destino, data, valor, descricao)
    nova = db.execute('''INSERT INTO transferencia(casa_id,origem_id,destino_id,data,valor,descricao,operacao)
                         VALUES(?,?,?,?,?,?,?) ON CONFLICT(casa_id,operacao) DO NOTHING RETURNING id''',
                      (casa, *dados, operacao)).fetchone()
    if not nova:
        registrada = db.execute('''SELECT origem_id,destino_id,data,valor,descricao FROM transferencia
                                   WHERE casa_id=? AND operacao=?''', (casa, operacao)).fetchone()
        if tuple(registrada) != dados:
            raise ValueError('Esta operação já foi enviada. Atualize a página para registrar outra transferência.')


def estornar_transferencia(db, casa, transferencia, data, motivo):
    existente = db.execute('SELECT estornada_em FROM transferencia WHERE id=? AND casa_id=?', (transferencia, casa)).fetchone()
    if existente is None:
        raise ValueError('Transferência não encontrada.')
    db.execute('''UPDATE transferencia SET estornada_em=?,motivo_estorno=?
                  WHERE id=? AND casa_id=? AND estornada_em IS NULL''', (data, motivo, transferencia, casa))
