from calendar import monthrange
from datetime import date


CICLOS_LANCAMENTO = {'unico': 'Não, só uma vez', 'mensal': 'Sim, todo mês', 'anual': 'Sim, todo ano'}


def buscar(db, casa, padrao_id):
    return db.execute('SELECT * FROM padrao WHERE casa_id=? AND id=?', (casa, padrao_id)).fetchone()


def reajustes(db, padrao_id):
    return db.execute('''SELECT * FROM padrao_valor WHERE padrao_id=?
                         ORDER BY vigencia DESC,id DESC''', (padrao_id,)).fetchall()


def listar(db, casa, mes):
    return db.execute('''
        SELECT p.*, v.valor, v.vigencia
          FROM padrao p LEFT JOIN padrao_valor v ON v.id=(
              SELECT id FROM padrao_valor WHERE padrao_id=p.id AND vigencia<=?
              ORDER BY vigencia DESC,id DESC LIMIT 1
          )
         WHERE p.casa_id=? ORDER BY p.tipo DESC,p.descricao,p.pessoa,p.id
    ''', (mes, casa)).fetchall()


def vigentes(db, casa, mes):
    return db.execute('''
        SELECT p.*, v.valor, v.vigencia, f.nome conta_financeira_nome, f.id conta_financeira_ativa_id
          FROM padrao p JOIN padrao_valor v ON v.id=(
              SELECT id FROM padrao_valor WHERE padrao_id=p.id AND vigencia<=?
              ORDER BY vigencia DESC,id DESC LIMIT 1
          )
          LEFT JOIN padrao_lancamento l ON l.padrao_id=p.id AND l.mes=?
          LEFT JOIN conta_financeira f ON f.id=p.conta_financeira_id AND f.arquivada_em IS NULL
         WHERE p.casa_id=? AND p.inicio<=? AND (p.fim IS NULL OR p.fim>=?) AND l.conta_id IS NULL
           AND NOT EXISTS (SELECT 1 FROM mes_encerrado WHERE casa_id=p.casa_id AND mes=?)
    ''', (mes, mes, casa, mes, mes, mes)).fetchall()


def vencimento_do_mes(mes, dia):
    ano, numero = map(int, mes.split('-'))
    return f'{mes}-{min(dia, monthrange(ano, numero)[1]):02d}'


def vencimento_deslocado(inicio, meses):
    ano, indice = divmod(inicio.year * 12 + inicio.month - 1 + meses, 12)
    if ano > 9999:
        raise ValueError('O período ultrapassa os limites do calendário.')
    return vencimento_do_mes(f'{ano:04d}-{indice + 1:02d}', inicio.day)


def vencimentos_da_serie(inicio, ciclo, limite=None):
    if ciclo not in CICLOS_LANCAMENTO:
        raise ValueError('Indique se o lançamento se repete todo mês, todo ano ou ocorre só uma vez.')
    if ciclo == 'unico':
        if limite:
            raise ValueError('Para usar a data-limite, escolha repetir todo mês ou todo ano.')
        return [inicio.isoformat()]
    if limite is None:
        raise ValueError('Informe até que data deseja repetir o lançamento.')
    if limite < inicio:
        raise ValueError('A data-limite precisa ser igual ou posterior ao primeiro vencimento.')

    passo = 1 if ciclo == 'mensal' else 12
    intervalo = (limite.year - inicio.year) * 12 + limite.month - inicio.month
    quantidade = intervalo // passo + 1
    ultimo = vencimento_deslocado(inicio, (quantidade - 1) * passo)
    if date.fromisoformat(ultimo) > limite:
        quantidade -= 1
    if quantidade > 120:
        raise ValueError('A série pode ter até 120 lançamentos.')
    return [vencimento_deslocado(inicio, n * passo) for n in range(quantidade)]


def possivelmente_duplicado(padrao, conta):
    pessoas = {padrao['pessoa'].casefold(), conta['pessoa'].casefold()}
    return (conta['tipo'] == padrao['tipo'] and conta['descricao'].casefold() == padrao['descricao'].casefold()
            and (len(pessoas) == 1 or 'casa' in pessoas))


def agrupar_previsoes(db, casa, mes, contas):
    previsoes, revisar = [], []
    for p in vigentes(db, casa, mes):
        candidatos = [c for c in contas if possivelmente_duplicado(p, c) and c['padrao_id'] is None]
        if candidatos:
            revisar.append(dict(padrao=p, contas=candidatos))
        else:
            previsoes.append(dict(p, id=None, padrao_id=p['id'], pago=0, previsto=p['valor'], confirmado=None,
                                  programada=1 if p['tipo'] == 'despesa' else None, pontual=0,
                                  situacao='normal', vencimento=vencimento_do_mes(mes, p['dia'])))
    return previsoes, revisar


def vincular_ou_gerar(db, casa, mes, padrao_id, conta_id=None):
    db.execute('BEGIN IMMEDIATE')
    padrao = buscar(db, casa, padrao_id)
    if not padrao or not padrao['inicio'] <= mes <= (padrao['fim'] or '9999-12'):
        raise ValueError('Padrão indisponível para este mês.')
    vinculo = db.execute('SELECT conta_id FROM padrao_lancamento WHERE padrao_id=? AND mes=?', (padrao_id, mes)).fetchone()
    if vinculo:
        if conta_id is None or conta_id == vinculo['conta_id']:
            return vinculo['conta_id']
        raise ValueError('Este padrão já está vinculado a outro lançamento no mês.')
    if conta_id is not None:
        conta = db.execute('''SELECT c.* FROM conta c LEFT JOIN padrao_lancamento l ON l.conta_id=c.id
                              WHERE c.id=? AND c.casa_id=? AND c.tipo=? AND c.vencimento BETWEEN ? AND ?
                                AND l.conta_id IS NULL AND c.cancelada_em IS NULL''',
                           (conta_id, casa, padrao['tipo'], mes + '-01', mes + '-31')).fetchone()
        if not conta:
            raise ValueError('Selecione um lançamento ainda sem vínculo, do mesmo tipo e mês.')
    else:
        p = next((p for p in vigentes(db, casa, mes) if p['id'] == padrao_id), None)
        if p is None:
            raise ValueError('Este mês está encerrado ou o padrão ainda está sem valor válido.')
        existentes = db.execute('''SELECT c.* FROM conta c LEFT JOIN padrao_lancamento l ON l.conta_id=c.id
                                    WHERE c.casa_id=? AND c.vencimento BETWEEN ? AND ? AND l.conta_id IS NULL AND c.cancelada_em IS NULL''',
                                 (casa, mes + '-01', mes + '-31'))
        if any(possivelmente_duplicado(p, c) for c in existentes):
            raise ValueError('Há um lançamento com o mesmo nome neste mês. Vincule-o ao padrão.')
        conta_id = db.execute('''INSERT INTO conta(casa_id,tipo,descricao,categoria,pessoa,meio,vencimento,
                                                   previsto,confirmado,variavel,pontual,tipo_conta_id,programada,conta_financeira_id)
                                 VALUES(?,?,?,?,?,?,?,?,NULL,?,0,?,?,?)''',
                              (casa, p['tipo'], p['descricao'], p['categoria'], p['pessoa'], p['meio'],
                               vencimento_do_mes(mes, p['dia']), p['valor'], p['variavel'], p['tipo_conta_id'],
                               1 if p['tipo'] == 'despesa' else None, p['conta_financeira_ativa_id'])).lastrowid
    db.execute('INSERT INTO padrao_lancamento(padrao_id,mes,conta_id) VALUES(?,?,?)', (padrao_id, mes, conta_id))
    return conta_id
