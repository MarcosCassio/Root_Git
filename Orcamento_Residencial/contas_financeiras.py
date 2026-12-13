import re


# Estes aliases identificam bancos apenas quando vêm do destino de uma receita.
DESTINOS_CONHECIDOS = {
    'bb': 'Banco do Brasil',
    'conta bb': 'Banco do Brasil',
    'banco do brasil': 'Banco do Brasil',
    'conta banco do brasil': 'Banco do Brasil',
    'caixa': 'Caixa',
    'conta caixa': 'Caixa',
    'cef': 'Caixa',
    'caixa economica federal': 'Caixa',
    'caixa econômica federal': 'Caixa',
}


def nome_destino_anterior(meio):
    chave = ' '.join(meio.replace('_', ' ').split()).casefold()
    return DESTINOS_CONHECIDOS.get(chave)


def listar_contas_financeiras(db, casa):
    return db.execute('SELECT id,nome,arquivada_em FROM conta_financeira WHERE casa_id=? ORDER BY arquivada_em IS NOT NULL,nome COLLATE NOCASE,id', (casa,)).fetchall()


def cadastrar_conta_financeira(db, casa, nome, *, aceitar_existente=False):
    nome = ' '.join(nome.split())
    if not 1 <= len(nome) <= 100:
        raise ValueError('Informe um nome para a conta com até 100 caracteres.')
    chave = nome.casefold()
    nova = db.execute('''INSERT INTO conta_financeira(casa_id,nome,chave) VALUES(?,?,?)
                         ON CONFLICT(casa_id,chave) DO NOTHING RETURNING id''', (casa, nome, chave)).fetchone()
    if nova:
        return nova['id']
    if not aceitar_existente:
        raise ValueError('Já existe uma conta financeira com esse nome.')
    return db.execute('SELECT id FROM conta_financeira WHERE casa_id=? AND chave=?', (casa, chave)).fetchone()['id']


def selecionar_conta_financeira(db, casa, escolha, *, aceitar_arquivada=False):
    if escolha in (None, ''):
        return None
    escolha = str(escolha)
    if not re.fullmatch(r'[0-9]{1,19}', escolha) or not 0 < int(escolha) <= 2**63 - 1:
        raise ValueError('Selecione uma conta financeira válida.')
    conta = db.execute('SELECT id,arquivada_em FROM conta_financeira WHERE casa_id=? AND id=?', (casa, int(escolha))).fetchone()
    if conta is None:
        raise ValueError('Selecione uma conta financeira cadastrada no seu orçamento.')
    if conta['arquivada_em'] and not aceitar_arquivada:
        raise ValueError('Esta conta está arquivada. Escolha uma conta ativa.')
    return conta['id']


def arquivar_conta_financeira(db, casa, escolha, data, *, restaurar=False):
    id_conta = selecionar_conta_financeira(db, casa, escolha, aceitar_arquivada=True)
    if id_conta is None:
        raise ValueError('Selecione uma conta financeira válida.')
    db.execute('UPDATE conta_financeira SET arquivada_em=? WHERE id=? AND casa_id=?',
               (None if restaurar else data, id_conta, casa))
    return id_conta
