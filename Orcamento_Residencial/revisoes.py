import json
import re

from conciliacao import buscar_lancamento, estornar, motivo_revisao, registrar_baixa
from tipos_conta import cadastrar_tipo


CAMPOS_EDITAVEIS = {
    'descricao', 'categoria', 'tipo_conta_id', 'pessoa', 'meio', 'vencimento',
    'previsto', 'confirmado', 'variavel', 'pontual', 'programada', 'conta_financeira_id',
}
CAMPOS_FINANCEIROS = {'vencimento', 'previsto', 'confirmado'}


def bloquear_escrita(db):
    if not db.in_transaction:
        db.execute('BEGIN IMMEDIATE')


def lancamento_ativo(db, casa, identificador):
    bloquear_escrita(db)
    conta = buscar_lancamento(db, casa, identificador)
    if conta is None or conta['cancelada_em']:
        raise ValueError('Este lançamento não está ativo.')
    return conta


def tem_baixa_ativa(db, conta):
    return bool(db.execute('SELECT 1 FROM pagamento_ativo WHERE conta_id=? LIMIT 1', (conta,)).fetchone())


def registrar_revisao(db, conta, evento, motivo, antes, depois):
    db.execute('''INSERT INTO revisao_lancamento(conta_id,evento,motivo,antes,depois) VALUES(?,?,?,?,?)''',
               (conta, evento, motivo_revisao(motivo), json.dumps(antes, ensure_ascii=False), json.dumps(depois, ensure_ascii=False)))


def revisar_lancamento(db, casa, conta, alteracoes, motivo, *, permitir_confirmacao=False):
    original = lancamento_ativo(db, casa, conta)
    if not alteracoes.keys() <= CAMPOS_EDITAVEIS:
        raise ValueError('O lançamento contém campos que não podem ser alterados.')
    mudancas = {k: v for k, v in alteracoes.items() if original[k] != v}
    financeiros = mudancas.keys() & CAMPOS_FINANCEIROS
    if financeiros and db.execute('SELECT 1 FROM contralancamento WHERE conta_id=?', (conta,)).fetchone():
        raise ValueError('Para ajustar uma devolução, estorne a baixa e registre a devolução correta no lançamento original.')
    if permitir_confirmacao:
        financeiros.discard('confirmado')
    if financeiros and tem_baixa_ativa(db, conta):
        raise ValueError('O lançamento tem uma baixa ativa. Corrija a baixa ou mantenha os valores e a data do lançamento.')
    if 'vencimento' in mudancas:
        vinculo = db.execute('SELECT mes FROM padrao_lancamento WHERE conta_id=?', (conta,)).fetchone()
        if vinculo and mudancas['vencimento'][:7] != vinculo['mes']:
            raise ValueError('A data deste lançamento precisa permanecer no mês vinculado ao padrão.')
    if mudancas:
        registrar_revisao(db, conta, 'edicao', motivo, {k: original[k] for k in mudancas}, mudancas)
        campos = ','.join(k+'=?' for k in mudancas)
        db.execute(f'UPDATE conta SET {campos} WHERE id=?', (*mudancas.values(), conta))
    return mudancas.get('vencimento', original['vencimento'])[:7]


def mudar_cancelamento(db, casa, conta, data, motivo, *, restaurar=False):
    bloquear_escrita(db)
    original = buscar_lancamento(db, casa, conta)
    if original is None:
        raise ValueError('Lançamento não encontrado.')
    if restaurar and db.execute('SELECT 1 FROM contralancamento WHERE conta_id=?', (conta,)).fetchone():
        raise ValueError('Registre uma nova devolução no lançamento original, se necessário.')
    novo = None if restaurar else data
    if bool(original['cancelada_em']) == bool(novo):
        return
    if novo and tem_baixa_ativa(db, conta):
        raise ValueError('Existe pagamento ou recebimento ativo. Corrija a baixa equivocada ou registre uma devolução real.')
    registrar_revisao(db, conta, 'restauracao' if restaurar else 'cancelamento', motivo,
                      {'cancelada_em': original['cancelada_em']}, {'cancelada_em': novo})
    db.execute('UPDATE conta SET cancelada_em=? WHERE id=?', (novo, conta))


def listar_cancelados(db, casa):
    return db.execute('''SELECT id,descricao,tipo,vencimento,previsto,confirmado,cancelada_em FROM conta
                         WHERE casa_id=? AND cancelada_em IS NOT NULL ORDER BY cancelada_em DESC,id DESC''', (casa,)).fetchall()


def historico_revisoes(db, conta):
    return db.execute('SELECT * FROM revisao_lancamento WHERE conta_id=? ORDER BY id DESC', (conta,)).fetchall()


def devolucoes_do_lancamento(db, conta):
    return db.execute('''SELECT r.original_id,c.id,c.descricao,c.vencimento,c.cancelada_em,
                                COALESCE((SELECT SUM(p.valor) FROM pagamento_ativo p WHERE p.conta_id=c.id),0) realizado
                          FROM contralancamento r JOIN conta c ON c.id=r.conta_id WHERE r.original_id=? ORDER BY c.vencimento,c.id''',
                      (conta,)).fetchall()


def saldos_para_devolucao(db, conta, ignorar_baixa=None):
    valores = db.execute('''SELECT data,SUM(valor) saldo_do_dia FROM (
                                SELECT data,valor FROM pagamento_ativo WHERE conta_id=? AND id IS NOT ?
                                UNION ALL
                                SELECT p.data,-p.valor FROM pagamento_ativo p
                                JOIN contralancamento r ON r.conta_id=p.conta_id WHERE r.original_id=?
                            ) GROUP BY data ORDER BY data''', (conta, ignorar_baixa, conta))
    saldo = 0
    for dia, valor in valores:
        saldo += valor
        yield dia, saldo


def limite_devolucao(db, conta, data):
    limite = 0
    for dia, saldo in saldos_para_devolucao(db, conta):
        if dia <= data:
            limite = saldo
        else:
            limite = min(limite, saldo)
    return max(0, limite)


def devolver(db, casa, original, data, valor, financeira, descricao, operacao):
    conta = lancamento_ativo(db, casa, original)
    if not re.fullmatch(r'[A-Za-z0-9_-]{32,64}', operacao or ''):
        raise ValueError('Atualize a página antes de registrar uma devolução.')
    anterior = db.execute('''SELECT c.id,c.vencimento,c.confirmado,c.descricao,c.conta_financeira_id FROM contralancamento r
                             JOIN conta c ON c.id=r.conta_id WHERE r.original_id=? AND r.operacao=?''', (original, operacao)).fetchone()
    if anterior:
        if tuple(anterior)[1:] != (data, valor, descricao, financeira):
            raise ValueError('Esta devolução já foi enviada. Confira o histórico antes de tentar novamente.')
        return anterior['id']
    if db.execute('SELECT 1 FROM contralancamento WHERE conta_id=?', (original,)).fetchone():
        raise ValueError('Use o lançamento original para registrar uma devolução.')
    if not 0 < valor <= limite_devolucao(db, original, data):
        raise ValueError('O valor da devolução precisa ser positivo e caber no total realizado até essa data, descontadas as devoluções.')
    tipo = 'receita' if conta['tipo'] == 'despesa' else 'despesa'
    categoria = 'Devolução recebida' if tipo == 'receita' else 'Devolução de receita'
    classe = cadastrar_tipo(db, casa, tipo, categoria, aceitar_existente=True)
    inverso = db.execute('''INSERT INTO conta(casa_id,tipo,descricao,categoria,pessoa,meio,vencimento,previsto,confirmado,
                                             variavel,pontual,tipo_conta_id,programada,conta_financeira_id)
                            VALUES(?,?,?,?,?,'A definir',?,0,?,0,1,?,?,?)''',
                         (casa, tipo, descricao, classe['nome'], conta['pessoa'], data, valor,
                          classe['id'], 0 if tipo == 'despesa' else None, financeira)).lastrowid
    db.execute('INSERT INTO contralancamento(conta_id,original_id,operacao) VALUES(?,?,?)', (inverso, original, operacao))
    registrar_baixa(db, inverso, data, valor, operacao, financeira)
    return inverso


def estornar_com_revisao(db, casa, conta, pagamento, data, motivo):
    lancamento_ativo(db, casa, conta)
    if any(saldo < 0 for _, saldo in saldos_para_devolucao(db, conta, pagamento)):
        raise ValueError('A baixa sustenta uma devolução registrada. Revise a devolução antes de estornar a baixa original.')
    estornar(db, conta, pagamento, data, motivo)
    if db.execute('SELECT 1 FROM contralancamento WHERE conta_id=?', (conta,)).fetchone() and not tem_baixa_ativa(db, conta):
        mudar_cancelamento(db, casa, conta, data, 'Baixa da devolução estornada: ' + motivo[:270])


def corrigir_baixa(db, casa, conta, pagamento, data, valor, financeira, operacao, data_da_correcao, motivo):
    lancamento_ativo(db, casa, conta)
    antes = db.execute('''SELECT p.*, e.pagamento_id estornada FROM pagamento p LEFT JOIN estorno_pagamento e ON e.pagamento_id=p.id
                          WHERE p.id=? AND p.conta_id=?''', (pagamento, conta)).fetchone()
    if antes is None:
        raise ValueError('Baixa não encontrada neste lançamento.')
    if antes['estornada']:
        substituta = db.execute('''SELECT p.operacao,p.data,p.valor,p.conta_financeira_id FROM correcao_baixa r
                                  JOIN pagamento p ON p.id=r.substituta_id WHERE r.original_id=?''', (pagamento,)).fetchone()
        if substituta and tuple(substituta) == (operacao, data, valor, financeira):
            return
        raise ValueError('Esta baixa já foi estornada ou corrigida.')
    if (antes['data'], antes['valor'], antes['conta_financeira_id']) == (data, valor, financeira):
        raise ValueError('Informe o que deve mudar na baixa.')
    if valor <= 0:
        raise ValueError('Informe um valor maior que zero.')
    if db.execute('SELECT 1 FROM contralancamento WHERE conta_id=?', (conta,)).fetchone():
        raise ValueError('Para corrigir valor ou data de uma devolução, estorne a devolução e registre outra no lançamento original.')
    if db.execute('SELECT 1 FROM pagamento WHERE conta_id=? AND operacao=?', (conta, operacao)).fetchone():
        raise ValueError('Atualize a página para gerar uma nova operação de correção.')
    motivo_revisao(motivo)
    db.execute('SAVEPOINT ajuste_baixa')
    try:
        nova = registrar_baixa(db, conta, data, valor, operacao, financeira)
        estornar_com_revisao(db, casa, conta, pagamento, data_da_correcao, motivo)
        db.execute('INSERT INTO correcao_baixa(original_id,substituta_id) VALUES(?,?)', (pagamento, nova))
    except Exception:
        db.execute('ROLLBACK TO ajuste_baixa')
        raise
    finally:
        db.execute('RELEASE ajuste_baixa')
