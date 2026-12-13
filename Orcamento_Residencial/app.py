import argparse
from datetime import date
from getpass import getpass
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import secrets
import ssl
import time
from urllib.parse import parse_qs, urlsplit

from dados import PASTA, acesso_configurado, chave, conectar, criar_sessao, preparar, primeiro_acesso
from conciliacao import buscar_lancamento, fila, historico_conciliacao, motivo_revisao, movimentos, registrar_baixa, registrar_conciliacao, vincular_conta_da_baixa
from contas_financeiras import arquivar_conta_financeira, cadastrar_conta_financeira, listar_contas_financeiras, selecionar_conta_financeira
from financeiro import centavos, data_valida, hoje, mes_valido, resumo
from graficos import serie_do_ano
from historico import grade_mensal
from padroes import buscar, listar, reajustes, vencimento_deslocado, vencimentos_da_serie, vincular_ou_gerar
from revisoes import bloquear_escrita, corrigir_baixa, devolucoes_do_lancamento, devolver, estornar_com_revisao, historico_revisoes, lancamento_ativo, limite_devolucao, listar_cancelados, mudar_cancelamento, registrar_revisao, revisar_lancamento
from saldos import baixas_sem_conta, definir_saldo_inicial, estornar_transferencia, extrato, listar_transferencias, saldos_em, transferir
from telas import configurar_senha, detalhe, login, painel
from telas_planejamento import detalhe_padrao, lista_padroes, pagina_conciliacao, pagina_tipos, visao_ampla
from telas_revisoes import pagina_cancelados, pagina_revisao
from telas_saldos import pagina_contas_financeiras, pagina_extrato, pagina_graficos
from tipos_conta import buscar_tipo, cadastrar_tipo, listar_tipos


def texto_curto(texto):
    texto = ' '.join(texto.split())
    if not texto or len(texto) > 100:
        raise ValueError('Preencha os campos de texto com até 100 caracteres.')
    return texto


def classificacao_despesa(natureza, campos):
    if natureza == 'receita':
        return None, 0, 0
    programada = campos.get('programada', '1')
    variavel = campos.get('variavel', '0')
    if programada not in ('0', '1') or variavel not in ('0', '1'):
        raise ValueError('Selecione a programação e o comportamento do valor da despesa.')
    return int(programada), int(variavel), int(campos.get('pontual') == '1')


def data_realizada(texto):
    data = data_valida(texto)
    if data > hoje():
        raise ValueError('Informe uma data de hoje ou anterior.')
    return data


class Aplicacao(BaseHTTPRequestHandler):
    def responder(self, corpo='', status=200, tipo='text/html; charset=utf-8', **headers):
        corpo = corpo.encode() if isinstance(corpo, str) else corpo
        self.send_response(status)
        self.send_header('Content-Type', tipo)
        self.send_header('Content-Length', str(len(corpo)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('Content-Security-Policy', "default-src 'none'; style-src 'self'; script-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
        for nome, valor in headers.items():
            self.send_header(nome.replace('_', '-'), valor)
        self.end_headers()
        self.wfile.write(corpo)

    def redirecionar(self, url, **headers):
        self.responder(status=303, Location=url, **headers)

    def token(self):
        try:
            cookie = SimpleCookie(self.headers.get('Cookie', ''))
            return cookie['sessao'].value if 'sessao' in cookie else ''
        except CookieError:
            return ''

    def casa(self, db):
        token = self.token()
        if token:
            linha = db.execute('''SELECT a.casa_id FROM sessao s JOIN acesso a ON a.id=s.acesso_id
                                  WHERE s.chave=? AND s.expira>?''', (chave(token), int(time.time()))).fetchone()
            if linha:
                return linha[0]

    def cookie(self, valor, duracao):
        seguro = '; Secure' if self.server.https else ''
        return f'sessao={valor}; Path=/; Max-Age={duracao}; HttpOnly; SameSite=Strict{seguro}'

    def csrf(self):
        return chave('form:' + self.token())

    def configuracao_local(self):
        porta = self.server.server_port
        hosts = {f'127.0.0.1:{porta}', f'localhost:{porta}'}
        if porta == (443 if self.server.https else 80):
            hosts.update(('127.0.0.1', 'localhost'))
        return (self.server.local and self.client_address[0] == '127.0.0.1'
                and self.headers.get('Host', '').casefold() in hosts)

    def do_GET(self):
        url = urlsplit(self.path)
        arquivos = {'/estilo.css': 'text/css', '/calendario.js': 'text/javascript', '/tipos-conta.js': 'text/javascript',
                    '/revisoes.js': 'text/javascript'}
        if url.path in arquivos:
            conteudo = Path(__file__).with_name(url.path[1:]).read_bytes()
            return self.responder(conteudo, tipo=arquivos[url.path] + '; charset=utf-8')
        with conectar(self.server.banco) as db:
            casa = self.casa(db)
            if not casa:
                if self.configuracao_local() and not acesso_configurado(db):
                    return self.responder(configurar_senha(self.server.token_configuracao))
                return self.responder(login())
            if url.path.startswith('/conta/'):
                conta = buscar_lancamento(db, casa, url.path[7:])
                if conta:
                    return self.responder(self.pagina_conta(db, casa, conta))
            filtros = parse_qs(url.query)
            mes = filtros.get('mes', [hoje()[:7]])[0]
            try:
                mes = mes_valido(mes)
            except ValueError as exc:
                return self.responder(self.pagina(db, casa, hoje()[:7], str(exc)), 400)
            if url.path == '/':
                return self.responder(self.pagina(db, casa, mes, pessoa=filtros.get('pessoa', [''])[0],
                                                  novo=filtros.get('novo', [''])[0]))
            if url.path == '/padroes':
                return self.responder(lista_padroes(mes, listar(db, casa, mes), self.csrf(), listar_tipos(db, casa), listar_contas_financeiras(db, casa)))
            if url.path == '/tipos':
                return self.responder(pagina_tipos(mes, listar_tipos(db, casa), self.csrf()))
            if url.path == '/contas-financeiras':
                return self.responder(self.pagina_financeiras(db, casa, mes))
            if url.path == '/revisar-lancamento':
                conta = buscar_lancamento(db, casa, filtros.get('conta', [''])[0])
                if conta:
                    return self.responder(self.pagina_revisao(db, casa, conta))
            if url.path == '/cancelados':
                return self.responder(pagina_cancelados(mes, listar_cancelados(db, casa)))
            if url.path.startswith('/conta-financeira/'):
                try:
                    financeira = selecionar_conta_financeira(db, casa, url.path.rsplit('/', 1)[-1], aceitar_arquivada=True)
                    if financeira is not None:
                        return self.responder(self.pagina_extrato(db, casa, mes, financeira))
                except ValueError:
                    pass
            if url.path == '/graficos':
                ano = filtros.get('ano', [mes[:4]])[0]
                try:
                    mes_valido(ano + '-12')
                except ValueError:
                    return self.responder('Informe um ano válido com quatro dígitos.', 400)
                return self.responder(pagina_graficos(mes, ano, serie_do_ano(db, casa, ano, hoje())))
            if url.path == '/conciliacao':
                ano = filtros.get('ano', [''])[0]
                contas = fila(db, casa, hoje())
                return self.responder(pagina_conciliacao(mes, contas, ano))
            if url.path.startswith('/padrao/') and url.path[8:].isascii() and url.path[8:].isdigit():
                p = buscar(db, casa, int(url.path[8:]))
                if p:
                    return self.responder(self.pagina_padrao(db, casa, mes, p))
            if url.path == '/historico':
                tamanho = filtros.get('janela', ['6'])[0]
                modo = filtros.get('modo', ['lancamentos'])[0]
                if tamanho not in ('3', '6', '12') or modo not in ('lancamentos', 'caixa'):
                    return self.responder('Selecione uma janela ou uma visão válida.', 400)
                try:
                    meses, grupos, revisar = grade_mensal(db, casa, mes, int(tamanho), modo, hoje())
                    return self.responder(visao_ampla(meses, grupos, int(tamanho), modo, revisar))
                except ValueError:
                    return self.responder('A janela ultrapassa os limites do calendário.', 400)
            return self.responder('Página não encontrada.', 404)

    def pagina_padrao(self, db, casa, mes, padrao, erro=''):
        lancamentos = db.execute('''SELECT c.id,c.descricao,c.pessoa,c.previsto,c.confirmado FROM conta c
                                     LEFT JOIN padrao_lancamento l ON l.conta_id=c.id
                                    WHERE c.casa_id=? AND c.tipo=? AND c.vencimento BETWEEN ? AND ?
                                      AND l.conta_id IS NULL AND c.cancelada_em IS NULL ORDER BY c.descricao,c.id''',
                                 (casa, padrao['tipo'], mes + '-01', mes + '-31')).fetchall()
        vinculo = db.execute('SELECT conta_id FROM padrao_lancamento WHERE padrao_id=? AND mes=?',
                             (padrao['id'], mes)).fetchone()
        return detalhe_padrao(mes, padrao, reajustes(db, padrao['id']), lancamentos, vinculo, self.csrf(), listar_contas_financeiras(db, casa), erro)

    def pagina(self, db, casa, mes, erro='', pessoa='', novo=''):
        referencia = hoje()
        dados = resumo(db, casa, mes, referencia)
        fechado = db.execute('SELECT 1 FROM mes_encerrado WHERE casa_id=? AND mes=?', (casa, mes)).fetchone()
        anual = [(m, dados if m == mes else resumo(db, casa, m, referencia)) for m in (f'{mes[:4]}-{n:02d}' for n in range(1, 13))]
        pessoas = sorted({c['pessoa'] for c in dados['contas']}, key=str.casefold)
        if pessoa in pessoas:
            dados['contas'] = [c for c in dados['contas'] if c['pessoa'] == pessoa]
        return painel(mes, dados, anual, self.csrf(), referencia, bool(fechado), listar_tipos(db, casa),
                      listar_contas_financeiras(db, casa), erro, pessoas, pessoa, novo)

    def pagina_conta(self, db, casa, conta, erro='', form=None):
        historico = historico_conciliacao(db, conta['id'])
        devolucao = db.execute('SELECT original_id FROM contralancamento WHERE conta_id=?', (conta['id'],)).fetchone()
        return detalhe(conta, movimentos(db, conta['id']), self.csrf(), hoje(), listar_tipos(db, casa),
                       historico, secrets.token_urlsafe(24), listar_contas_financeiras(db, casa), devolucao, erro, form)

    def pagina_revisao(self, db, casa, conta, erro=''):
        id_conta = conta['id']
        original = db.execute('SELECT original_id FROM contralancamento WHERE conta_id=?', (id_conta,)).fetchone()
        return pagina_revisao(conta, movimentos(db, id_conta), historico_revisoes(db, id_conta),
                              devolucoes_do_lancamento(db, id_conta), original, limite_devolucao(db, id_conta, hoje()),
                              listar_tipos(db, casa), listar_contas_financeiras(db, casa), self.csrf(), hoje(), erro)

    def pagina_financeiras(self, db, casa, mes, erro=''):
        corte = hoje()
        return pagina_contas_financeiras(mes, saldos_em(db, casa, corte), listar_transferencias(db, casa),
                                         baixas_sem_conta(db, casa, corte), corte, self.csrf(), secrets.token_urlsafe(24), erro)

    def pagina_extrato(self, db, casa, mes, financeira, erro=''):
        corte = hoje()
        conta = next(c for c in saldos_em(db, casa, corte) if c['id'] == financeira)
        return pagina_extrato(mes, conta, extrato(db, financeira, corte), corte, self.csrf(), erro)

    def do_POST(self):
        try:
            tamanho = int(self.headers.get('Content-Length', '0'))
            if not 0 < tamanho <= 16_384 or self.headers.get_content_type() != 'application/x-www-form-urlencoded':
                raise ValueError
            form = {k: v[0] for k, v in parse_qs(self.rfile.read(tamanho).decode(), keep_blank_values=True, max_num_fields=25).items()}
        except (ValueError, UnicodeError):
            return self.responder('Formulário inválido.', 400)
        rota = urlsplit(self.path).path
        if self.headers.get('Sec-Fetch-Site') == 'cross-site':
            return self.responder('Solicitação recusada.', 403)
        with conectar(self.server.banco) as db:
            if rota == '/configurar':
                if not self.configuracao_local() or not secrets.compare_digest(
                    form.get('token', '').encode(), self.server.token_configuracao.encode()
                ):
                    return self.responder('Configuração indisponível.', 403)
                if acesso_configurado(db):
                    return self.redirecionar('/')
                senha = form.get('senha', '')
                if not 12 <= len(senha) <= 256 or senha != form.get('repetir'):
                    return self.responder(configurar_senha(self.server.token_configuracao, 'Use de 12 a 256 caracteres e repita a mesma senha.'), 400)
                if not primeiro_acesso(db, senha):
                    return self.redirecionar('/')
                token = criar_sessao(db, senha)
                db.commit()
                return self.redirecionar('/', Set_Cookie=self.cookie(token, 43_200))
            if rota == '/login':
                senha = form.get('senha', '')
                token = criar_sessao(db, senha) if len(senha) <= 256 else None
                if token:
                    db.commit()
                    return self.redirecionar('/', Set_Cookie=self.cookie(token, 43_200))
                return self.responder(login('Senha incorreta.'), 401)
            casa = self.casa(db)
            if not casa or not secrets.compare_digest(form.get('csrf', '').encode(), self.csrf().encode()):
                return self.responder('Sessão inválida. Atualize a página e entre novamente.', 403)
            if rota == '/sair':
                db.execute('DELETE FROM sessao WHERE chave=?', (chave(self.token()),))
                db.commit()
                return self.redirecionar('/', Set_Cookie=self.cookie('', 0))
            mes = hoje()[:7]
            try:
                mes = mes_valido(form.get('mes', mes))
                destino = self.gravar(db, casa, mes, rota, form)
                db.commit()
            except (ValueError, KeyError) as exc:
                db.rollback()
                mensagem = 'Preencha todos os campos obrigatórios.' if isinstance(exc, KeyError) else str(exc)
                if rota == '/tipo-conta':
                    return self.responder(pagina_tipos(mes, listar_tipos(db, casa), self.csrf(), mensagem), 400)
                if rota in ('/conta-financeira','/transferencia','/transferencia/estornar'):
                    return self.responder(self.pagina_financeiras(db, casa, mes, mensagem), 400)
                if rota in ('/saldo-inicial','/conta-financeira/arquivar'):
                    try:
                        financeira = selecionar_conta_financeira(db, casa, form.get('conta_financeira'), aceitar_arquivada=True)
                        if financeira is not None:
                            return self.responder(self.pagina_extrato(db, casa, mes, financeira, mensagem), 400)
                    except ValueError:
                        pass
                if rota in ('/conta/editar','/conta/cancelar','/conta/restaurar','/conta/devolucao','/pagamento/corrigir'):
                    c = buscar_lancamento(db, casa, form.get('conta'))
                    if c:
                        return self.responder(self.pagina_revisao(db, casa, c, mensagem), 400)
                if rota == '/padrao':
                    return self.responder(lista_padroes(mes, listar(db, casa, mes), self.csrf(), listar_tipos(db, casa),
                                                        listar_contas_financeiras(db, casa), mensagem), 400)
                if rota.startswith('/padrao/') and form.get('padrao', '').isascii() and form['padrao'].isdigit():
                    p = buscar(db, casa, int(form['padrao']))
                    if p:
                        return self.responder(self.pagina_padrao(db, casa, mes, p, mensagem), 400)
                if rota in ('/pagamento', '/pagamento/estornar', '/pagamento/financeira', '/conta/conciliar', '/confirmado', '/conta/classificar', '/conta/financeira'):
                    c = buscar_lancamento(db, casa, form.get('conta'))
                    if c:
                        return self.responder(self.pagina_conta(db, casa, c, mensagem, form if rota == '/pagamento' else None), 400)
                return self.responder(self.pagina(db, casa, mes, mensagem, novo=form.get('natureza', '') if rota == '/conta' else ''), 400)
            return self.redirecionar(destino)

    def gravar(self, db, casa, mes, rota, f):
        if rota == '/conta-financeira/arquivar':
            financeira = arquivar_conta_financeira(db, casa, f['conta_financeira'], hoje(), restaurar=f.get('restaurar') == '1')
            return f'/conta-financeira/{financeira}?mes={mes}'
        if rota == '/conta-financeira':
            cadastrar_conta_financeira(db, casa, f['nome'])
            return f'/contas-financeiras?mes={mes}'
        if rota == '/saldo-inicial':
            financeira = selecionar_conta_financeira(db, casa, f.get('conta_financeira'), aceitar_arquivada=True)
            if financeira is None:
                raise ValueError('Selecione uma conta para o saldo inicial.')
            saldo = f['valor'].strip()
            valor = -centavos(saldo[1:]) if saldo.startswith('-') else centavos(saldo)
            definir_saldo_inicial(db, financeira, data_realizada(f['data']), valor)
            return f'/conta-financeira/{financeira}?mes={mes}'
        if rota == '/transferencia':
            bloquear_escrita(db)
            origem = selecionar_conta_financeira(db, casa, f.get('origem'))
            destino = selecionar_conta_financeira(db, casa, f.get('destino'))
            transferir(db, casa, origem, destino, data_realizada(f['data']), centavos(f['valor']),
                       texto_curto(f.get('descricao', '').strip() or 'Transferência'), f.get('operacao'))
            return f'/contas-financeiras?mes={mes}#transferencias'
        if rota == '/transferencia/estornar':
            estornar_transferencia(db, casa, int(f['transferencia']), hoje(), motivo_revisao(f['motivo']))
            return f'/contas-financeiras?mes={mes}#transferencias'
        if rota == '/tipo-conta':
            cadastrar_tipo(db, casa, f['natureza'], f['nome'])
            return f'/tipos?mes={mes}'
        if rota == '/padrao':
            classe = buscar_tipo(db, casa, f.get('tipo_conta'))
            tipo = classe['natureza']
            inicio = mes_valido(f['inicio'])
            fim = mes_valido(f['fim']) if f.get('fim', '').strip() else None
            if fim and fim < inicio:
                raise ValueError('O mês final precisa ser igual ou posterior ao início.')
            dia = int(f['dia'])
            if not 1 <= dia <= 31:
                raise ValueError('Escolha um dia entre 1 e 31.')
            nome, pessoa = texto_curto(f['descricao']), texto_curto(f.get('pessoa') or 'Casa')
            _, variavel, _ = classificacao_despesa(tipo, f)
            meio, valor = texto_curto(f.get('meio') or 'A definir'), centavos(f['valor'])
            db.execute('BEGIN IMMEDIATE')
            financeira = selecionar_conta_financeira(db, casa, f.get('conta_financeira'))
            existentes = db.execute('SELECT descricao,pessoa FROM padrao WHERE casa_id=? AND tipo=?', (casa, tipo))
            if any(r['descricao'].casefold() == nome.casefold() and r['pessoa'].casefold() == pessoa.casefold() for r in existentes):
                raise ValueError('Já existe um padrão com esse nome, tipo e pessoa. Registre o reajuste nele.')
            padrao_id = db.execute('''INSERT INTO padrao(casa_id,tipo,descricao,categoria,pessoa,meio,dia,inicio,fim,tipo_conta_id,variavel,conta_financeira_id)
                                      VALUES(?,?,?,?,?,?,?,?,?,?,?,?)''',
                                   (casa, tipo, nome, classe['nome'], pessoa, meio, dia, inicio, fim, classe['id'], variavel, financeira)).lastrowid
            db.execute('INSERT INTO padrao_valor(padrao_id,vigencia,valor) VALUES(?,?,?)', (padrao_id, inicio, valor))
            return f'/padrao/{padrao_id}?mes={mes}'
        if rota in ('/padrao/reajuste', '/padrao/fim', '/padrao/usar', '/padrao/financeira'):
            padrao_id = int(f['padrao'])
            if rota == '/padrao/usar':
                conta_id = int(f['conta']) if f.get('conta') else None
                return f'/conta/{vincular_ou_gerar(db, casa, mes, padrao_id, conta_id)}'
            db.execute('BEGIN IMMEDIATE')
            p = buscar(db, casa, padrao_id)
            if not p:
                raise ValueError('Padrão não encontrado.')
            if rota == '/padrao/reajuste':
                vigencia = mes_valido(f['vigencia'])
                if not p['inicio'] <= vigencia <= (p['fim'] or '9999-12'):
                    raise ValueError('O reajuste precisa começar dentro do período do padrão.')
                db.execute('INSERT INTO padrao_valor(padrao_id,vigencia,valor) VALUES(?,?,?)',
                           (padrao_id, vigencia, centavos(f['valor'])))
            elif rota == '/padrao/fim':
                fim = mes_valido(f['fim']) if f.get('fim', '').strip() else None
                if fim and fim < p['inicio']:
                    raise ValueError('O mês final precisa ser igual ou posterior ao início.')
                db.execute('UPDATE padrao SET fim=? WHERE id=? AND casa_id=?', (fim, padrao_id, casa))
            else:
                escolha = f.get('conta_financeira')
                financeira = selecionar_conta_financeira(db, casa, escolha, aceitar_arquivada=escolha == str(p['conta_financeira_id']))
                db.execute('UPDATE padrao SET conta_financeira_id=? WHERE id=? AND casa_id=?', (financeira, padrao_id, casa))
            return f'/padrao/{padrao_id}?mes={mes}'
        if rota == '/conta':
            classe = buscar_tipo(db, casa, f.get('tipo_conta'), f.get('natureza') or None)
            tipo = classe['natureza']
            vencimento = date.fromisoformat(data_valida(f['vencimento']))
            if 'ciclo' not in f and f.get('repeticoes'):
                # Formulários que já estavam abertos ainda podem enviar a antiga contagem.
                repeticoes = int(f['repeticoes'])
                if not 1 <= repeticoes <= 120:
                    raise ValueError('Informe de 1 a 120 lançamentos mensais.')
                datas = [vencimento_deslocado(vencimento, n) for n in range(repeticoes)]
            else:
                limite = date.fromisoformat(data_valida(f['limite'])) if f.get('limite', '').strip() else None
                datas = vencimentos_da_serie(vencimento, f.get('ciclo', 'unico'), limite)
            valor = centavos(f['previsto'])
            confirmado = centavos(f['confirmado']) if f.get('confirmado') else None
            identificacao = (casa, tipo, texto_curto(f['descricao']), classe['nome'],
                             texto_curto(f.get('pessoa') or 'Casa'), texto_curto(f.get('meio') or 'A definir'))
            programada, variavel, pontual = classificacao_despesa(tipo, f)
            bloquear_escrita(db)
            financeira = selecionar_conta_financeira(db, casa, f.get('conta_financeira'))
            primeiro_id = None
            for n, data in enumerate(datas):
                cursor = db.execute('''INSERT INTO conta(casa_id,tipo,descricao,categoria,pessoa,meio,vencimento,previsto,confirmado,
                                                            variavel,pontual,tipo_conta_id,programada,conta_financeira_id)
                                       VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                                    (*identificacao, data, valor, confirmado if n == 0 else None, variavel, pontual, classe['id'], programada, financeira))
                if n == 0:
                    primeiro_id = cursor.lastrowid
            return f'/conta/{primeiro_id}'
        if rota == '/conta/classificar':
            conta = lancamento_ativo(db, casa, f.get('conta'))
            id_conta = conta['id']
            classe = buscar_tipo(db, casa, f.get('tipo_conta'), conta['tipo'])
            programada, variavel, pontual = classificacao_despesa(conta['tipo'], f)
            revisar_lancamento(db, casa, id_conta, dict(categoria=classe['nome'], tipo_conta_id=classe['id'],
                               programada=programada, variavel=variavel, pontual=pontual), 'Classificação atualizada')
            return f'/conta/{id_conta}'
        if rota == '/conta/financeira':
            c = lancamento_ativo(db, casa, f.get('conta'))
            escolha = f.get('conta_financeira')
            financeira = selecionar_conta_financeira(db, casa, escolha, aceitar_arquivada=escolha == str(c['conta_financeira_id']))
            revisar_lancamento(db, casa, c['id'], dict(conta_financeira_id=financeira), 'Conta prevista atualizada')
            return f'/conta/{c["id"]}'
        if rota in ('/conta/cancelar','/conta/restaurar'):
            conta = buscar_lancamento(db, casa, f.get('conta'))
            if conta is None:
                raise ValueError('Lançamento não encontrado.')
            mudar_cancelamento(db, casa, conta['id'], hoje(), f['motivo'], restaurar=rota == '/conta/restaurar')
            return f'/revisar-lancamento?conta={conta["id"]}'
        if rota in ('/conta/editar','/conta/devolucao','/pagamento/corrigir'):
            conta = lancamento_ativo(db, casa, f.get('conta'))
            id_conta = conta['id']
            escolha = f.get('conta_financeira')
            manter_arquivada = rota == '/conta/editar' and escolha == str(conta['conta_financeira_id'])
            financeira = selecionar_conta_financeira(db, casa, escolha, aceitar_arquivada=manter_arquivada or rota == '/pagamento/corrigir')
            if rota == '/conta/editar':
                classe = buscar_tipo(db, casa, f.get('tipo_conta'), conta['tipo'])
                alteracoes = dict(descricao=texto_curto(f['descricao']), pessoa=texto_curto(f.get('pessoa') or 'Casa'),
                                  meio=texto_curto(f.get('meio') or 'A definir'), categoria=classe['nome'],
                                  tipo_conta_id=classe['id'], conta_financeira_id=financeira)
                if 'vencimento' in f:
                    alteracoes.update(vencimento=data_valida(f['vencimento']), previsto=centavos(f['previsto']),
                                      confirmado=centavos(f['confirmado']) if f.get('confirmado') else None)
                revisar_lancamento(db, casa, id_conta, alteracoes, f['motivo'])
                return f'/revisar-lancamento?conta={id_conta}'
            if rota == '/conta/devolucao':
                descricao = texto_curto(f.get('descricao') or 'Devolução de ' + conta['descricao'][:87])
                mov = devolver(db, casa, id_conta, data_realizada(f['data']), centavos(f['valor']), financeira, descricao, f.get('operacao'))
                return f'/conta/{mov}'
            corrigir_baixa(db, casa, id_conta, int(f['pagamento']), data_realizada(f['data']), centavos(f['valor']),
                           financeira, f.get('operacao'), hoje(), f['motivo'])
            return f'/revisar-lancamento?conta={id_conta}#corrigir-baixas'
        if rota in ('/pagamento', '/confirmado', '/pagamento/estornar', '/conta/conciliar', '/pagamento/financeira'):
            lancamento = lancamento_ativo(db, casa, f.get('conta'))
            id_conta = lancamento['id']
            if rota == '/confirmado':
                valor = centavos(f['valor'])
                revisar_lancamento(db, casa, id_conta, dict(confirmado=valor), 'Valor confirmado atualizado', permitir_confirmacao=True)
            elif rota == '/pagamento':
                if db.execute('SELECT 1 FROM contralancamento WHERE conta_id=?', (id_conta,)).fetchone():
                    raise ValueError('Para registrar outra devolução, abra o lançamento original.')
                valor = centavos(f['valor'])
                data = data_realizada(f['data'])
                if valor <= 0:
                    raise ValueError('Registre um valor positivo para a baixa.')
                financeira = selecionar_conta_financeira(db, casa, f.get('conta_financeira'))
                registrar_baixa(db, id_conta, data, valor, f.get('operacao'), financeira)
            elif rota == '/pagamento/financeira':
                financeira = selecionar_conta_financeira(db, casa, f.get('conta_financeira'), aceitar_arquivada=True)
                id_baixa = int(f['pagamento'])
                ativo = db.execute('SELECT conta_financeira_id FROM pagamento_ativo WHERE id=? AND conta_id=?', (id_baixa, id_conta)).fetchone()
                vincular_conta_da_baixa(db, id_conta, id_baixa, financeira)
                if ativo and ativo['conta_financeira_id'] != financeira:
                    registrar_revisao(db, id_conta, 'edicao', f'Conta usada na baixa {id_baixa}',
                                      {'conta_financeira_id': ativo['conta_financeira_id']}, {'conta_financeira_id': financeira})
                return f'/conta/{id_conta}#baixa-{id_baixa}'
            elif rota == '/pagamento/estornar':
                estornar_com_revisao(db, casa, id_conta, int(f['pagamento']), hoje(), f['motivo'])
            else:
                if lancamento['tipo'] != 'despesa':
                    raise ValueError('A fila de conciliação destina-se a despesas.')
                registrar_conciliacao(db, id_conta, hoje(), f['situacao'], f['motivo'])
            return f'/conta/{id_conta}'
        if rota == '/estimativa':
            nome = buscar_tipo(db, casa, f.get('tipo_conta'), 'despesa')['nome']
            if f['valor'].strip():
                db.execute('''INSERT INTO estimativa VALUES(?,?,?,?)
                              ON CONFLICT(casa_id,mes,categoria) DO UPDATE SET valor=excluded.valor''',
                           (casa, mes, nome, centavos(f['valor'])))
            else:
                db.execute('DELETE FROM estimativa WHERE casa_id=? AND mes=? AND categoria=?', (casa, mes, nome))
        elif rota == '/encerrar':
            if mes >= hoje()[:7]:
                raise ValueError('Encerre apenas meses anteriores ao atual.')
            if f.get('fechado') == '0':
                db.execute('DELETE FROM mes_encerrado WHERE casa_id=? AND mes=?', (casa, mes))
            else:
                db.execute('INSERT OR IGNORE INTO mes_encerrado VALUES (?,?)', (casa, mes))
        else:
            raise ValueError('Operação não encontrada.')
        return f'/?mes={mes}'


def servidor(banco, host, porta, contexto=None):
    inst = ThreadingHTTPServer((host, porta), Aplicacao)
    inst.banco = banco
    inst.https = bool(contexto)
    inst.local = host in ('127.0.0.1', 'localhost')
    inst.token_configuracao = secrets.token_urlsafe(32)
    if contexto:
        inst.socket = contexto.wrap_socket(inst.socket, server_side=True)
    return inst


def main():
    parser = argparse.ArgumentParser(description='Orçamento Residencial')
    parser.add_argument('--configurar-senha', action='store_true')
    parser.add_argument('--banco', type=Path, default=PASTA / 'orcamento.sqlite3')
    parser.add_argument('--host', default='127.0.0.1')
    parser.add_argument('--porta', type=int, default=8000)
    parser.add_argument('--certificado', type=Path)
    parser.add_argument('--chave', type=Path)
    args = parser.parse_args()
    if args.configurar_senha:
        senha = getpass('Senha familiar (12 a 256 caracteres): ')
        if not 12 <= len(senha) <= 256 or senha != getpass('Repita a senha: '):
            parser.error('As senhas devem coincidir e ter entre 12 e 256 caracteres.')
        preparar(args.banco, senha)
        return
    configurado = preparar(args.banco)
    if not configurado and args.host not in ('127.0.0.1', 'localhost'):
        parser.error('Configure a senha pelo navegador local antes de abrir o acesso pela rede.')
    contexto = None
    if args.certificado and args.chave:
        contexto = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        contexto.load_cert_chain(args.certificado, args.chave)
    elif args.certificado or args.chave or args.host not in ('127.0.0.1', 'localhost'):
        parser.error('Para acesso pela rede, forneça --certificado e --chave TLS.')
    with servidor(args.banco, args.host, args.porta, contexto) as inst:
        print(f"{'https' if contexto else 'http'}://{args.host}:{inst.server_port}", flush=True)
        try:
            inst.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()
