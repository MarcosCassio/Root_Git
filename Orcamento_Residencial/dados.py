from contextlib import closing, contextmanager
from hashlib import pbkdf2_hmac, sha256
from pathlib import Path
import secrets
import sqlite3
import time

from tipos_conta import cadastrar_tipo, inicializar_catalogo
from contas_financeiras import cadastrar_conta_financeira, nome_destino_anterior


PASTA = Path(__file__).resolve().parent / 'dados'
SCHEMA = '''
CREATE TABLE IF NOT EXISTS casa (id INTEGER PRIMARY KEY, nome TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS tipo_conta (
    id INTEGER PRIMARY KEY, casa_id INTEGER NOT NULL REFERENCES casa(id),
    natureza TEXT NOT NULL CHECK(natureza IN ('receita','despesa')), nome TEXT NOT NULL, chave TEXT NOT NULL,
    UNIQUE(casa_id,natureza,chave)
);
CREATE TABLE IF NOT EXISTS conta_financeira (
    id INTEGER PRIMARY KEY, casa_id INTEGER NOT NULL REFERENCES casa(id),
    nome TEXT NOT NULL, chave TEXT NOT NULL, UNIQUE(casa_id,chave)
);
CREATE TABLE IF NOT EXISTS acesso (id INTEGER PRIMARY KEY CHECK(id=1), casa_id INTEGER NOT NULL REFERENCES casa(id), sal BLOB NOT NULL, segredo BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS sessao (chave TEXT PRIMARY KEY, acesso_id INTEGER NOT NULL REFERENCES acesso(id), expira INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS conta (
    id INTEGER PRIMARY KEY, casa_id INTEGER NOT NULL REFERENCES casa(id),
    tipo TEXT NOT NULL CHECK(tipo IN ('receita','despesa')), descricao TEXT NOT NULL,
    categoria TEXT NOT NULL, pessoa TEXT NOT NULL, meio TEXT NOT NULL, vencimento TEXT NOT NULL,
    previsto INTEGER NOT NULL CHECK(previsto>=0), confirmado INTEGER CHECK(confirmado>=0),
    variavel INTEGER NOT NULL CHECK(variavel IN (0,1)), pontual INTEGER NOT NULL CHECK(pontual IN (0,1))
);
CREATE TABLE IF NOT EXISTS pagamento (
    id INTEGER PRIMARY KEY, conta_id INTEGER NOT NULL REFERENCES conta(id),
    data TEXT NOT NULL, valor INTEGER NOT NULL CHECK(valor>0)
);
CREATE TABLE IF NOT EXISTS mes_encerrado (casa_id INTEGER REFERENCES casa(id), mes TEXT, PRIMARY KEY(casa_id,mes));
CREATE TABLE IF NOT EXISTS estimativa (casa_id INTEGER REFERENCES casa(id), mes TEXT, categoria TEXT COLLATE NOCASE, valor INTEGER NOT NULL CHECK(valor>=0), PRIMARY KEY(casa_id,mes,categoria));
CREATE TABLE IF NOT EXISTS importacao (casa_id INTEGER REFERENCES casa(id), origem TEXT, celula TEXT, conta_id INTEGER NOT NULL REFERENCES conta(id), PRIMARY KEY(casa_id,origem,celula));
CREATE TABLE IF NOT EXISTS padrao (
    id INTEGER PRIMARY KEY, casa_id INTEGER NOT NULL REFERENCES casa(id),
    tipo TEXT NOT NULL CHECK(tipo IN ('receita','despesa')),
    descricao TEXT NOT NULL COLLATE NOCASE, categoria TEXT NOT NULL, pessoa TEXT NOT NULL COLLATE NOCASE, meio TEXT NOT NULL,
    dia INTEGER NOT NULL CHECK(dia BETWEEN 1 AND 31), inicio TEXT NOT NULL, fim TEXT,
    CHECK(fim IS NULL OR fim >= inicio), UNIQUE(casa_id,tipo,descricao,pessoa)
);
CREATE TABLE IF NOT EXISTS padrao_valor (
    id INTEGER PRIMARY KEY, padrao_id INTEGER NOT NULL REFERENCES padrao(id),
    vigencia TEXT NOT NULL, valor INTEGER NOT NULL CHECK(valor>=0)
);
CREATE TABLE IF NOT EXISTS padrao_lancamento (
    padrao_id INTEGER NOT NULL REFERENCES padrao(id), mes TEXT NOT NULL,
    conta_id INTEGER NOT NULL UNIQUE REFERENCES conta(id), PRIMARY KEY(padrao_id,mes)
);
CREATE TABLE IF NOT EXISTS conciliacao_conta (
    id INTEGER PRIMARY KEY, conta_id INTEGER NOT NULL REFERENCES conta(id), data TEXT NOT NULL,
    situacao TEXT NOT NULL CHECK(situacao IN ('a_conciliar','em_aberto','sem_pendencia')), motivo TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS estorno_pagamento (
    pagamento_id INTEGER PRIMARY KEY REFERENCES pagamento(id), data TEXT NOT NULL, motivo TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS saldo_inicial (
    conta_financeira_id INTEGER PRIMARY KEY REFERENCES conta_financeira(id), data TEXT NOT NULL, valor INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS transferencia (
    id INTEGER PRIMARY KEY, casa_id INTEGER NOT NULL REFERENCES casa(id),
    origem_id INTEGER NOT NULL REFERENCES conta_financeira(id), destino_id INTEGER NOT NULL REFERENCES conta_financeira(id),
    data TEXT NOT NULL, valor INTEGER NOT NULL CHECK(valor>0), descricao TEXT NOT NULL, operacao TEXT NOT NULL,
    estornada_em TEXT, motivo_estorno TEXT, CHECK(origem_id<>destino_id),
    CHECK((estornada_em IS NULL AND motivo_estorno IS NULL) OR (estornada_em IS NOT NULL AND motivo_estorno IS NOT NULL)),
    UNIQUE(casa_id,operacao)
);
CREATE TABLE IF NOT EXISTS revisao_lancamento (
    id INTEGER PRIMARY KEY, conta_id INTEGER NOT NULL REFERENCES conta(id),
    evento TEXT NOT NULL CHECK(evento IN ('edicao','cancelamento','restauracao')),
    registrado_em TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    motivo TEXT NOT NULL, antes TEXT NOT NULL, depois TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS contralancamento (
    conta_id INTEGER PRIMARY KEY REFERENCES conta(id), original_id INTEGER NOT NULL REFERENCES conta(id),
    operacao TEXT NOT NULL, CHECK(conta_id<>original_id), UNIQUE(original_id,operacao)
);
CREATE TABLE IF NOT EXISTS correcao_baixa (
    original_id INTEGER PRIMARY KEY REFERENCES pagamento(id), substituta_id INTEGER NOT NULL UNIQUE REFERENCES pagamento(id),
    CHECK(original_id<>substituta_id)
);
CREATE VIEW IF NOT EXISTS pagamento_ativo AS
    SELECT p.* FROM pagamento p WHERE NOT EXISTS (
        SELECT 1 FROM estorno_pagamento e WHERE e.pagamento_id=p.id
    );
CREATE INDEX IF NOT EXISTS conta_casa_data ON conta(casa_id,vencimento);
CREATE INDEX IF NOT EXISTS pagamento_conta ON pagamento(conta_id);
CREATE INDEX IF NOT EXISTS padrao_valor_vigencia ON padrao_valor(padrao_id,vigencia DESC,id DESC);
CREATE INDEX IF NOT EXISTS conciliacao_conta_data ON conciliacao_conta(conta_id,data DESC,id DESC);
'''


@contextmanager
def conectar(arquivo):
    with closing(sqlite3.connect(arquivo)) as db, db:
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys=ON')
        yield db


def derivar(senha, sal):
    return pbkdf2_hmac('sha256', senha.encode(), sal, 600_000)


def acesso_configurado(db):
    return bool(db.execute('SELECT 1 FROM acesso WHERE id=1').fetchone())


def migrar_tipos_conta(db):
    db.execute('BEGIN IMMEDIATE')
    if db.execute('PRAGMA user_version').fetchone()[0] >= 1:
        return
    db.execute('ALTER TABLE conta ADD COLUMN programada INTEGER CHECK(programada IN (0,1))')
    db.execute('ALTER TABLE padrao ADD COLUMN variavel INTEGER NOT NULL DEFAULT 0 CHECK(variavel IN (0,1))')
    for tabela in ('conta', 'padrao'):
        db.execute(f'ALTER TABLE {tabela} ADD COLUMN tipo_conta_id INTEGER REFERENCES tipo_conta(id)')
        # Os textos anteriores continuam disponíveis nos registros e nos cálculos de estimativas existentes.
        categorias = db.execute(f'SELECT DISTINCT casa_id,tipo,categoria FROM {tabela}').fetchall()
        for casa, natureza, nome in categorias:
            if nome.strip():
                tipo = cadastrar_tipo(db, casa, natureza, nome, aceitar_existente=True)
                db.execute(f'UPDATE {tabela} SET tipo_conta_id=? WHERE casa_id=? AND tipo=? AND categoria=?',
                           (tipo['id'], casa, natureza, nome))
        db.execute(f'CREATE INDEX {tabela}_tipo_conta ON {tabela}(tipo_conta_id)')
        for evento, sufixo in (('INSERT', 'novo'), ('UPDATE OF casa_id,tipo,tipo_conta_id', 'alterado')):
            db.execute(f'''CREATE TRIGGER {tabela}_tipo_conta_{sufixo} BEFORE {evento} ON {tabela}
                          WHEN NEW.tipo_conta_id IS NOT NULL AND NOT EXISTS (
                              SELECT 1 FROM tipo_conta t WHERE t.id=NEW.tipo_conta_id
                                AND t.casa_id=NEW.casa_id AND t.natureza=NEW.tipo
                          ) BEGIN SELECT RAISE(ABORT,'Tipo de conta incompatível'); END''')
    for casa, nome in db.execute('SELECT DISTINCT casa_id,categoria FROM estimativa WHERE casa_id IS NOT NULL'):
        if nome.strip():
            cadastrar_tipo(db, casa, 'despesa', nome, aceitar_existente=True)
    for (casa,) in db.execute('SELECT id FROM casa'):
        inicializar_catalogo(db, casa)
    db.execute('PRAGMA user_version=1')


def migrar_conciliacao(db):
    if db.execute('PRAGMA user_version').fetchone()[0] >= 2:
        return
    db.execute('ALTER TABLE pagamento ADD COLUMN operacao TEXT')
    db.execute('CREATE UNIQUE INDEX pagamento_operacao ON pagamento(conta_id,operacao)')
    db.execute('CREATE INDEX pagamento_data ON pagamento(data)')
    # Fatura importada comprova cobrança. Uma baixa exige evidência separada.
    db.execute('''INSERT INTO conciliacao_conta(conta_id,data,situacao,motivo)
                  SELECT c.id,c.vencimento,'a_conciliar','Fatura importada sem baixa integral registrada.'
                  FROM conta c WHERE c.tipo='despesa' AND c.confirmado>0
                    AND EXISTS (SELECT 1 FROM importacao i WHERE i.conta_id=c.id AND i.casa_id=c.casa_id)
                    AND c.confirmado > COALESCE((SELECT SUM(p.valor) FROM pagamento_ativo p WHERE p.conta_id=c.id),0)''')
    db.execute('PRAGMA user_version=2')


def migrar_contas_financeiras(db):
    if db.execute('PRAGMA user_version').fetchone()[0] >= 3:
        return
    for tabela in ('conta', 'padrao'):
        db.execute(f'ALTER TABLE {tabela} ADD COLUMN conta_financeira_id INTEGER REFERENCES conta_financeira(id)')
        anteriores = db.execute(f"SELECT DISTINCT casa_id,meio FROM {tabela} WHERE tipo='receita'").fetchall()
        for casa, meio in anteriores:
            nome = nome_destino_anterior(meio)
            if nome:
                vinculada = cadastrar_conta_financeira(db, casa, nome, aceitar_existente=True)
                db.execute(f"UPDATE {tabela} SET conta_financeira_id=? WHERE casa_id=? AND tipo='receita' AND meio=?",
                           (vinculada, casa, meio))
        db.execute(f'CREATE INDEX {tabela}_conta_financeira ON {tabela}(conta_financeira_id)')
        for evento, sufixo in (('INSERT', 'novo'), ('UPDATE OF casa_id,conta_financeira_id', 'alterado')):
            db.execute(f'''CREATE TRIGGER {tabela}_conta_financeira_{sufixo} BEFORE {evento} ON {tabela}
                          WHEN NEW.conta_financeira_id IS NOT NULL AND NOT EXISTS (
                              SELECT 1 FROM conta_financeira f WHERE f.id=NEW.conta_financeira_id AND f.casa_id=NEW.casa_id
                          ) BEGIN SELECT RAISE(ABORT,'Conta financeira de outro orçamento'); END''')
    db.execute('PRAGMA user_version=3')


def migrar_saldos(db):
    if db.execute('PRAGMA user_version').fetchone()[0] >= 4:
        return
    db.execute('ALTER TABLE pagamento ADD COLUMN conta_financeira_id INTEGER REFERENCES conta_financeira(id)')
    db.execute('CREATE INDEX pagamento_financeira_data ON pagamento(conta_financeira_id,data)')
    db.execute('CREATE INDEX transferencia_origem_data ON transferencia(origem_id,data)')
    db.execute('CREATE INDEX transferencia_destino_data ON transferencia(destino_id,data)')
    for evento, sufixo in (('INSERT', 'novo'), ('UPDATE OF conta_id,conta_financeira_id', 'alterado')):
        db.execute(f'''CREATE TRIGGER pagamento_financeira_{sufixo} BEFORE {evento} ON pagamento
                      WHEN NEW.conta_financeira_id IS NOT NULL AND NOT EXISTS (
                          SELECT 1 FROM conta_financeira f JOIN conta c ON c.casa_id=f.casa_id
                          WHERE f.id=NEW.conta_financeira_id AND c.id=NEW.conta_id
                      ) BEGIN SELECT RAISE(ABORT,'Conta financeira de outro orçamento'); END''')
    for evento, sufixo in (('INSERT', 'nova'), ('UPDATE OF casa_id,origem_id,destino_id', 'alterada')):
        db.execute(f'''CREATE TRIGGER transferencia_{sufixo} BEFORE {evento} ON transferencia
                      WHEN (SELECT COUNT(*) FROM conta_financeira
                            WHERE casa_id=NEW.casa_id AND id IN (NEW.origem_id,NEW.destino_id))<>2
                      BEGIN SELECT RAISE(ABORT,'Contas de transferência incompatíveis'); END''')
    db.execute('''CREATE VIEW movimento_financeiro AS
                  SELECT p.conta_financeira_id, p.data, CASE c.tipo WHEN 'receita' THEN p.valor ELSE -p.valor END valor,
                         c.descricao,c.id lancamento_id,NULL transferencia_id
                  FROM pagamento_ativo p JOIN conta c ON c.id=p.conta_id WHERE p.conta_financeira_id IS NOT NULL
                  UNION ALL
                  SELECT t.origem_id,t.data,-t.valor,t.descricao,NULL,t.id FROM transferencia t WHERE t.estornada_em IS NULL
                  UNION ALL
                  SELECT t.destino_id,t.data,t.valor,t.descricao,NULL,t.id FROM transferencia t WHERE t.estornada_em IS NULL''')
    db.execute('PRAGMA user_version=4')


def migrar_revisoes(db):
    if db.execute('PRAGMA user_version').fetchone()[0] >= 5:
        return
    db.execute('ALTER TABLE conta ADD COLUMN cancelada_em TEXT')
    db.execute('ALTER TABLE conta_financeira ADD COLUMN arquivada_em TEXT')
    db.execute('CREATE INDEX revisao_lancamento_conta ON revisao_lancamento(conta_id,id DESC)')
    db.execute('''CREATE TRIGGER impedir_baixa_cancelada BEFORE INSERT ON pagamento
                  WHEN EXISTS(SELECT 1 FROM conta WHERE id=NEW.conta_id AND cancelada_em IS NOT NULL)
                  BEGIN SELECT RAISE(ABORT,'Lançamento cancelado'); END''')
    db.execute('''CREATE TRIGGER impedir_cancelar_com_baixa BEFORE UPDATE OF cancelada_em ON conta
                  WHEN NEW.cancelada_em IS NOT NULL AND EXISTS(SELECT 1 FROM pagamento_ativo WHERE conta_id=NEW.id)
                  BEGIN SELECT RAISE(ABORT,'Lançamento com baixa ativa'); END''')
    db.execute('''CREATE TRIGGER validar_contralancamento BEFORE INSERT ON contralancamento
                  WHEN NOT EXISTS(SELECT 1 FROM conta a JOIN conta b ON a.casa_id=b.casa_id
                                  WHERE a.id=NEW.original_id AND b.id=NEW.conta_id AND a.tipo<>b.tipo)
                  BEGIN SELECT RAISE(ABORT,'Contralançamento incompatível'); END''')
    db.execute('PRAGMA user_version=5')


def primeiro_acesso(db, senha):
    sal = secrets.token_bytes(16)
    segredo = derivar(senha, sal)
    db.execute('BEGIN IMMEDIATE')
    if acesso_configurado(db):
        return False
    db.execute("INSERT OR IGNORE INTO casa VALUES (1,'Orçamento familiar')")
    inicializar_catalogo(db, 1)
    db.execute('INSERT INTO acesso VALUES (1,1,?,?)', (sal, segredo))
    return True


def preparar(arquivo, senha=None):
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    with conectar(arquivo) as db:
        db.executescript(SCHEMA)
        migrar_tipos_conta(db)
        migrar_conciliacao(db)
        migrar_contas_financeiras(db)
        migrar_saldos(db)
        migrar_revisoes(db)
        if senha is None:
            return acesso_configurado(db)
        if len(senha) < 12:
            raise ValueError('Use uma senha de pelo menos 12 caracteres.')
        sal = secrets.token_bytes(16)
        db.execute("INSERT OR IGNORE INTO casa VALUES (1,'Orçamento familiar')")
        inicializar_catalogo(db, 1)
        db.execute('''INSERT INTO acesso VALUES (1,1,?,?)
                      ON CONFLICT(id) DO UPDATE SET sal=excluded.sal,segredo=excluded.segredo''', (sal, derivar(senha, sal)))
        db.execute('DELETE FROM sessao')


def chave(token):
    return sha256(token.encode()).hexdigest()


def criar_sessao(db, senha):
    acesso = db.execute('SELECT * FROM acesso WHERE id=1').fetchone()
    if not acesso or not secrets.compare_digest(acesso['segredo'], derivar(senha, acesso['sal'])):
        return None
    token = secrets.token_urlsafe(32)
    agora = int(time.time())
    db.execute('DELETE FROM sessao WHERE expira<=?', (agora,))
    db.execute('INSERT INTO sessao VALUES (?,?,?)', (chave(token), acesso['id'], agora + 43_200))
    return token
