TIPOS_INICIAIS = {
    'receita': (
        'Salário líquido', 'Auxílios e benefícios', '13º salário', 'Férias',
        'Retroativo salarial', 'Renda extra', 'Rendimentos financeiros', 'Restituições e reembolsos', 'Outras receitas',
    ),
    'despesa': (
        'Aluguel', 'Condomínio', 'Imóvel', 'Energia Residencial - Concessionária', 'Água e saneamento',
        'Internet e telefonia', 'Alimentação', 'Transporte', 'Saúde', 'Educação', 'Tributos', 'Dívidas e acordos',
        'Fatura de cartão', 'Seguros', 'Serviços domésticos', 'Lazer', 'Outras despesas',
    ),
}


def listar_tipos(db, casa):
    return db.execute('''SELECT id,natureza,nome FROM tipo_conta WHERE casa_id=?
                         ORDER BY natureza DESC, nome COLLATE NOCASE,id''', (casa,)).fetchall()


def buscar_tipo(db, casa, identificador, natureza=None):
    if not isinstance(identificador, (int, str)) or not str(identificador).isascii() or not str(identificador).isdigit():
        raise ValueError('Selecione um tipo de conta cadastrado.')
    chave = int(identificador)
    if not 0 < chave <= 2**63 - 1:
        raise ValueError('Selecione um tipo de conta cadastrado.')
    tipo = db.execute('SELECT id,natureza,nome FROM tipo_conta WHERE casa_id=? AND id=?', (casa, chave)).fetchone()
    if not tipo or (natureza and tipo['natureza'] != natureza):
        raise ValueError('Selecione um tipo de conta compatível com o lançamento.')
    return tipo


def cadastrar_tipo(db, casa, natureza, nome, *, aceitar_existente=False):
    if natureza not in TIPOS_INICIAIS:
        raise ValueError('Selecione receita ou despesa.')
    nome = ' '.join(nome.split())
    if not 1 <= len(nome) <= 100:
        raise ValueError('Informe um nome de tipo de conta com até 100 caracteres.')
    chave = nome.casefold()
    novo = db.execute('''INSERT INTO tipo_conta(casa_id,natureza,nome,chave) VALUES(?,?,?,?)
                         ON CONFLICT(casa_id,natureza,chave) DO NOTHING RETURNING id,nome''',
                      (casa, natureza, nome, chave)).fetchone()
    if novo:
        return novo
    if not aceitar_existente:
        raise ValueError('Esse tipo de conta já existe para a natureza selecionada.')
    return db.execute('SELECT id,nome FROM tipo_conta WHERE casa_id=? AND natureza=? AND chave=?', (casa, natureza, chave)).fetchone()


def inicializar_catalogo(db, casa):
    for natureza, tipos in TIPOS_INICIAIS.items():
        for nome in tipos:
            cadastrar_tipo(db, casa, natureza, nome, aceitar_existente=True)


def grupo_despesa(conta):
    if conta['programada'] is None:
        return 'A revisar'
    if not conta['programada']:
        return 'Não programada'
    return 'Variável' if conta['variavel'] else 'Fixa'
