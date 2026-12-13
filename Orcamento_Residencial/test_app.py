from datetime import date
from http.client import HTTPConnection
from pathlib import Path
import re
import secrets
import sqlite3
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from urllib.parse import urlencode

from app import Aplicacao, servidor
from dados import SCHEMA, conectar, preparar
from conciliacao import fila, movimentos, registrar_baixa, registrar_conciliacao
from contas_financeiras import cadastrar_conta_financeira
from financeiro import data_valida, mes_valido, resumo
from graficos import serie_do_ano
from importar_planilha import salvar
from padroes import vencimentos_da_serie
from revisoes import corrigir_baixa, devolver, estornar_com_revisao, limite_devolucao, mudar_cancelamento
from saldos import baixas_sem_conta, saldos_em


class OrcamentoTest(unittest.TestCase):
    def setUp(self):
        pasta = TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.banco = Path(pasta.name) / 'teste.sqlite3'
        preparar(self.banco, 'senha fictícia de teste')

    def test_fluxo_web_e_projecao(self):
        http = servidor(self.banco, '127.0.0.1', 0)
        self.addCleanup(http.server_close)
        thread = Thread(target=http.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(http.shutdown)
        cliente = HTTPConnection('127.0.0.1', http.server_port, timeout=5)
        self.addCleanup(cliente.close)
        cookie = ''

        def solicitar(rota, form=None):
            headers = {'Cookie': cookie}
            metodo = 'GET' if form is None else 'POST'
            if form is not None:
                headers['Content-Type'] = 'application/x-www-form-urlencoded'
            cliente.request(metodo, rota, body=None if form is None else urlencode(form), headers=headers)
            resposta = cliente.getresponse()
            corpo = resposta.read().decode()
            return resposta, corpo

        self.assertIn('Senha', solicitar('/')[1])
        self.assertEqual(solicitar('/login', dict(senha='errada'))[0].status, 401)
        resposta, _ = solicitar('/login', dict(senha='senha fictícia de teste'))
        self.assertEqual(resposta.status, 303)
        cookie = resposta.getheader('Set-Cookie').split(';')[0]
        painel = solicitar('/?mes=04%2F2020')[1]
        self.assertIn('Visão anual', painel)
        self.assertIn('value="04/2020"', painel)
        self.assertIn('data-calendario="month"', painel)
        self.assertIn('Prever receita', painel)
        self.assertIn('Cadastrar despesa', painel)
        self.assertNotIn('Quantidade de meses', painel)
        receita_form = solicitar('/?mes=2020-04&novo=receita')[1]
        despesa_form = solicitar('/?mes=2020-04&novo=despesa')[1]
        self.assertIn('value="01/04/2020"', receita_form)
        self.assertIn('lang="pt-BR" spellcheck="true"', receita_form)
        self.assertIn('aria-label="Abrir calendário"', receita_form)
        self.assertIn('Este lançamento se repete?', receita_form)
        self.assertIn('A quem se refere? (opcional)', receita_form)
        self.assertIn('Repetir até', receita_form)
        self.assertIn('Quando espera receber?', receita_form)
        self.assertIn('Conta de destino (opcional)', receita_form)
        self.assertNotIn('name="meio"', receita_form)
        self.assertNotIn('Quando vence?', receita_form)
        self.assertNotIn('Programação da despesa', receita_form)
        self.assertNotIn('<optgroup label="Receitas">', despesa_form)
        self.assertIn('Quando vence?', despesa_form)
        self.assertIn('Valor cobrado, se já souber', despesa_form)
        self.assertIn('Conta de saída prevista (opcional)', despesa_form)
        self.assertIn('Meio de pagamento (opcional)', despesa_form)
        self.assertIn('Programação da despesa', despesa_form)
        self.assertEqual(solicitar('/calendario.js')[0].getheader('Content-Type'), 'text/javascript; charset=utf-8')
        self.assertEqual(solicitar('/estilo.css')[0].status, 200)
        csrf = re.search(r'name="csrf" value="(\w+)"', painel)[1]
        self.assertEqual(solicitar('/encerrar', dict(mes='2020-03'))[0].status, 403)

        def postar(rota, mes='2020-04', **campos):
            if rota == '/pagamento':
                campos.setdefault('operacao', secrets.token_urlsafe(24))
            resposta, html = solicitar(rota, dict(csrf=csrf, mes=mes, **campos))
            self.assertEqual(resposta.status, 303, html)
            return resposta.getheader('Location')

        self.assertIn('Salário líquido', solicitar('/tipos?mes=2020-04')[1])
        postar('/tipo-conta', natureza='despesa', nome='Alimento')
        postar('/conta-financeira', nome='Conta de teste')
        postar('/conta-financeira', nome='Outra conta')
        self.assertIn('Conta de teste', solicitar('/contas-financeiras?mes=2020-04')[1])
        with conectar(self.banco) as db:
            alimento = db.execute("SELECT id FROM tipo_conta WHERE nome='Alimento'").fetchone()[0]
            salario = db.execute("SELECT id FROM tipo_conta WHERE nome='Salário líquido'").fetchone()[0]
            financeira = db.execute("SELECT id FROM conta_financeira WHERE nome='Conta de teste'").fetchone()[0]
            outra = db.execute("SELECT id FROM conta_financeira WHERE nome='Outra conta'").fetchone()[0]
        posicao = postar('/saldo-inicial', conta_financeira=financeira, data='01/04/2020', valor='1000')
        self.assertIn('R$ 1.000,00', solicitar(posicao)[1])
        postar('/saldo-inicial', conta_financeira=outra, data='01/04/2020', valor='-50')
        postar('/transferencia', origem=financeira, destino=outra, data='05/04/2020', valor='100', operacao=secrets.token_urlsafe(24))
        self.assertIn('R$ 900,00', solicitar(posicao)[1])
        self.assertIn('Gráficos anuais', solicitar('/graficos?ano=2020')[1])
        self.assertEqual(solicitar('/tipo-conta', dict(csrf=csrf, natureza='despesa', nome=' ALIMENTO '))[0].status, 400)
        resposta_incompativel, erro = solicitar('/conta', dict(csrf=csrf, conta='', mes='2020-04', natureza='receita', tipo_conta=alimento))
        self.assertEqual(resposta_incompativel.status, 400)
        self.assertIn('Quando espera receber?', erro)
        for mes, gasto in (('2020-01', '100'), ('2020-02', '200'), ('2020-03', '300')):
            conta = postar('/conta', mes, tipo_conta=alimento, descricao='Mercado',
                           vencimento=mes + '-05', previsto=gasto, variavel=1).split('/')[-1]
            postar('/pagamento', mes, conta=conta, data=mes + '-05', valor=gasto)
            postar('/encerrar', mes)

        conta = postar('/conta', tipo_conta=alimento, descricao='Mercado de abril',
                       vencimento='30/04/2020', previsto='80', confirmado='', variavel=1, ciclo='mensal', limite='30/05/2020').split('/')[-1]
        postar('/confirmado', conta=conta, valor='100')
        postar('/pagamento', conta=conta, data='29042020', valor='40')
        with conectar(self.banco) as db:
            dados = resumo(db, 1, '2020-04')
            self.assertEqual(dados['pendente']['despesa'], 6_000)
            self.assertEqual(dados['reserva'], 10_000)
            self.assertEqual(dados['projetado'], -20_000)
            self.assertIsNone(db.execute("SELECT confirmado FROM conta WHERE vencimento='2020-05-30'").fetchone()[0])
        postar('/estimativa', tipo_conta=alimento, valor='250')
        self.assertIn('R$ 150,00', solicitar('/?mes=2020-04')[1])
        self.assertEqual(solicitar('/conta/classificar', dict(csrf=csrf, conta=conta, tipo_conta=salario))[0].status, 400)
        postar('/conta/classificar', conta=conta, tipo_conta=alimento, programada=0, variavel=1)
        with conectar(self.banco) as db:
            dados = resumo(db, 1, '2020-04')
            self.assertEqual(dados['reserva'], 25_000)
            lancamento = next(c for c in dados['contas'] if c['id'] == int(conta))
            self.assertEqual((lancamento['programada'], lancamento['variavel'], lancamento['pago']), (0, 1, 4_000))
        self.assertIn('Não programada', solicitar('/?mes=2020-04')[1])

        destino = postar('/padrao', tipo_conta=salario, descricao='Salário líquido',
                         pessoa='Pessoa de teste', dia=31, inicio='04/2020', fim='06/2020', valor='2000', conta_financeira=financeira)
        padrao = destino.split('?')[0].split('/')[-1]
        self.assertIn('Histórico de valores', solicitar(destino)[1])
        postar('/padrao/reajuste', padrao=padrao, vigencia='05/2020', valor='2200')
        postar('/padrao/reajuste', padrao=padrao, vigencia='05/2020', valor='2300')
        self.assertIn('R$ 2.000,00', solicitar('/?mes=2020-04')[1])
        historico = solicitar('/historico?mes=06%2F2020&janela=3')[1]
        self.assertIn('Visão ampla', historico)
        self.assertIn('R$ 2.300,00', historico)
        self.assertIn('R$ 2.000,00', historico)

        existente = postar('/conta', '2020-05', tipo_conta=salario, natureza='receita', descricao='Salário líquido',
                            pessoa='Casa', vencimento='29/05/2020', previsto='2150', conta_financeira=financeira)
        self.assertIn('Recebimento esperado em 29/05/2020', solicitar(existente)[1])
        self.assertIn('Conta de destino: Conta de teste', solicitar(existente)[1])
        self.assertIn('Padrões para vincular', solicitar('/?mes=2020-05')[1])
        self.assertEqual(postar('/padrao/usar', '2020-05', padrao=padrao, conta=existente.split('/')[-1]), existente)
        postar('/pagamento', '2020-05', conta=existente.split('/')[-1], data='01/06/2020', valor='2150', conta_financeira=financeira)
        self.assertIn('R$ 3.050,00', solicitar(posicao)[1])
        caixa = solicitar('/historico?mes=06%2F2020&janela=3&modo=caixa')[1]
        self.assertIn('R$ 2.150,00', caixa)
        self.assertIn('01/06/2020', caixa)
        self.assertNotIn('R$ 2.300,00', caixa)

        gerado = postar('/padrao/usar', '2020-06', padrao=padrao)
        self.assertEqual(postar('/padrao/usar', '2020-06', padrao=padrao), gerado)
        postar('/padrao/reajuste', padrao=padrao, vigencia='06/2020', valor='2500')
        with conectar(self.banco) as db:
            self.assertEqual(resumo(db, 1, '2020-04')['previsto']['receita'], 200_000)
            self.assertEqual(resumo(db, 1, '2020-05')['previsto']['receita'], 215_000)
            self.assertEqual(resumo(db, 1, '2020-06')['previsto']['receita'], 230_000)
            self.assertEqual(resumo(db, 1, '2020-06')['realizado']['receita'], 215_000)
            self.assertEqual(resumo(db, 1, '2020-07')['previsto']['receita'], 0)
            gravado = db.execute('SELECT vencimento,tipo_conta_id,conta_financeira_id FROM conta WHERE id=?', (int(gerado.split('/')[-1]),)).fetchone()
            self.assertEqual(gravado['vencimento'], '2020-06-30')
            self.assertEqual(gravado['tipo_conta_id'], salario)
            self.assertEqual(gravado['conta_financeira_id'], financeira)
        postar('/conta/financeira', conta=existente.split('/')[-1], conta_financeira='')
        self.assertIn('Conta de destino: Sem conta definida', solicitar(existente)[1])
        postar('/conta/conciliar', conta=conta, situacao='a_conciliar', motivo='Conferir recibo')
        self.assertIn('Mercado de abril', solicitar('/conciliacao?mes=2020-04&ano=2020')[1])
        self.assertIn('Conferir recibo', solicitar(f'/conta/{conta}')[1])
        with conectar(self.banco) as db:
            baixa = db.execute('SELECT id FROM pagamento WHERE conta_id=?', (conta,)).fetchone()[0]
        postar('/pagamento/estornar', conta=conta, pagamento=baixa, motivo='Baixa incorreta')
        self.assertIn('Baixa incorreta', solicitar(f'/conta/{conta}')[1])

        revisao = f'/revisar-lancamento?conta={conta}'
        self.assertIn('Editar lançamento', solicitar(revisao)[1])
        postar('/conta/editar', conta=conta, tipo_conta=alimento, descricao='Mercado revisto', motivo='Ajuste da previsão',
               vencimento='30/04/2020', previsto='110')
        self.assertIn('Mercado revisto', solicitar('/?mes=2020-04')[1])
        postar('/conta/cancelar', conta=conta, motivo='Previsão duplicada')
        self.assertNotIn('Mercado revisto', solicitar('/?mes=2020-04')[1])
        self.assertIn('Mercado revisto', solicitar('/cancelados?mes=2020-04')[1])
        html = solicitar(revisao)[1]
        for registro in ('Ajuste da previsão', 'Previsão duplicada', 'Baixa incorreta', 'Restaurar lançamento'):
            self.assertIn(registro, html)
        postar('/conta/restaurar', conta=conta, motivo='Previsão válida')
        self.assertIn('Mercado revisto', solicitar('/?mes=2020-04')[1])
        self.assertNotIn('Mercado revisto', solicitar('/cancelados?mes=2020-04')[1])
        postar('/conta/cancelar', '2020-06', conta=gerado.split('/')[-1], motivo='Pular ocorrência')
        with conectar(self.banco) as db:
            self.assertEqual(resumo(db, 1, '2020-06')['previsto']['receita'], 0)

        postar('/conta-financeira/arquivar', conta_financeira=financeira)
        html = solicitar(posicao)[1]
        self.assertIn('Reativar conta', html)
        self.assertIn('R$ 3.050,00', html)
        self.assertNotIn('Conta de teste', solicitar('/?mes=2020-04&novo=receita')[1])
        postar('/conta-financeira/arquivar', conta_financeira=financeira, restaurar='1')
        self.assertIn('Conta de teste', solicitar('/?mes=2020-04&novo=receita')[1])

        pago = existente.split('/')[-1]
        with conectar(self.banco) as db:
            baixa = db.execute('SELECT id FROM pagamento WHERE conta_id=?', (pago,)).fetchone()[0]
        html = solicitar(f'/revisar-lancamento?conta={pago}')[1]
        self.assertIn('Registrar devolução', html)
        self.assertIn(f'id="corrigir-baixa-{baixa}"', html)
        self.assertNotIn('name="vencimento"', html)
        resposta, html = solicitar('/conta/cancelar', dict(csrf=csrf, conta=pago, motivo='Sem efeito'))
        self.assertEqual(resposta.status, 400)
        self.assertIn('Existe pagamento ou recebimento ativo', html)
        postar('/pagamento/corrigir', conta=pago, pagamento=baixa, operacao=secrets.token_urlsafe(24),
               data='02/06/2020', valor='2100', conta_financeira=financeira, motivo='Ajuste conforme comprovante')
        self.assertIn('Ver baixa substituta', solicitar(existente)[1])
        devolucao = postar('/conta/devolucao', conta=pago, operacao=secrets.token_urlsafe(24),
                          data='03/07/2020', valor='65', conta_financeira=financeira)
        self.assertIn('Devolução vinculada', solicitar(devolucao)[1])
        self.assertIn('R$ 2.935,00', solicitar(posicao)[1])
        with conectar(self.banco) as db:
            self.assertEqual(resumo(db, 1, '2020-06')['realizado']['receita'], 210000)
            self.assertEqual(resumo(db, 1, '2020-07')['realizado']['despesa'], 6500)
        postar('/sair')
        self.assertNotIn('Visão anual', solicitar('/')[1])

    def test_correcao_atomica_e_limite_de_devolucao_vinculada(self):
        with conectar(self.banco) as db:
            classe = db.execute("SELECT id FROM tipo_conta WHERE natureza='despesa' ORDER BY id LIMIT 1").fetchone()[0]
            caminho = Aplicacao.gravar(None, db, 1, '2020-01', '/conta', dict(tipo_conta=classe, descricao='Compra',
                                                                             vencimento='2020-01-05', previsto='100', programada='1'))
            conta = int(caminho.split('/')[-1])
            baixa = registrar_baixa(db, conta, '2020-01-05', 10000, secrets.token_urlsafe(24))
            operacao = secrets.token_urlsafe(24)
            inverso = devolver(db, 1, conta, '2020-02-07', 4000, None, 'Reembolso', operacao)
            self.assertEqual(devolver(db, 1, conta, '2020-02-07', 4000, None, 'Reembolso', operacao), inverso)
            self.assertEqual(resumo(db, 1, '2020-01')['realizado']['despesa'], 10000)
            self.assertEqual(resumo(db, 1, '2020-02')['realizado']['receita'], 4000)
            with self.assertRaisesRegex(ValueError, 'total realizado'):
                devolver(db, 1, conta, '2020-02-09', 6001, None, 'Excedente', secrets.token_urlsafe(24))
            with self.assertRaisesRegex(ValueError, 'sustenta uma devolução'):
                corrigir_baixa(db, 1, conta, baixa, '2020-02-10', 9000, None, secrets.token_urlsafe(24), '2020-03-01', 'Ajuste de data')
            self.assertEqual([(p['id'], p['estornado_em']) for p in movimentos(db, conta)], [(baixa, None)])
            with self.assertRaisesRegex(ValueError, 'sustenta uma devolução'):
                estornar_com_revisao(db, 1, conta, baixa, '2020-03-01', 'Desfazer baixa')
            token = secrets.token_urlsafe(24)
            for _ in range(2):
                corrigir_baixa(db, 1, conta, baixa, '2020-01-06', 9000, None, token, '2020-03-01', 'Correção confirmada')
            anterior, substituta = movimentos(db, conta)
            self.assertEqual((anterior['substituta_id'], anterior['estornado_em'], substituta['valor']),
                             (substituta['id'], '2020-03-01', 9000))
            registrar_baixa(db, conta, '2020-03-05', 3000, secrets.token_urlsafe(24))
            devolucao_tardia = devolver(db, 1, conta, '2020-03-08', 4500, None, 'Segundo reembolso', secrets.token_urlsafe(24))
            self.assertEqual(limite_devolucao(db, conta, '2020-02-10'), 3500)
            estornar_com_revisao(db, 1, devolucao_tardia, movimentos(db, devolucao_tardia)[0]['id'],
                                 '2020-03-09', 'Segundo reembolso incorreto')
            baixa_tardia = movimentos(db, conta)[-1]['id']
            estornar_com_revisao(db, 1, conta, baixa_tardia, '2020-03-09', 'Baixa posterior incorreta')
            baixa_devolucao = movimentos(db, inverso)[0]['id']
            estornar_com_revisao(db, 1, inverso, baixa_devolucao, '2020-03-02', 'Devolução lançada por engano')
            self.assertEqual(resumo(db, 1, '2020-02')['realizado'].get('receita', 0), 0)
            with self.assertRaisesRegex(ValueError, 'nova devolução'):
                mudar_cancelamento(db, 1, inverso, '2020-03-02', 'Restaurar', restaurar=True)
            estornar_com_revisao(db, 1, conta, substituta['id'], '2020-03-02', 'Baixa substituta inválida')
            mudar_cancelamento(db, 1, conta, '2020-03-02', 'Despesa cancelada')
            self.assertEqual(resumo(db, 1, '2020-01')['previsto']['despesa'], 0)
            self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(), [])

    def test_atrasos_cruzam_o_ano_e_pagamento_nao_reescreve_mes_anterior(self):
        with conectar(self.banco) as db:
            c = db.execute('''INSERT INTO conta(casa_id,tipo,descricao,categoria,pessoa,meio,vencimento,previsto,confirmado,variavel,pontual)
                              VALUES(1,'despesa','Conta de dezembro','Energia','Casa','Pix','2025-12-24',30000,30000,0,0)''').lastrowid
            jan = resumo(db, 1, '2026-01', '2026-01-15')
            self.assertEqual((jan['atrasos'], jan['projetado']), (30000, -30000))
            self.assertEqual(resumo(db, 1, '2026-02', '2026-01-15')['atrasos'], 0)
            db.execute("INSERT INTO pagamento(conta_id,data,valor) VALUES(?,'2026-01-12',30000)", (c,))
            dez = resumo(db, 1, '2025-12', '2026-01-15')
            jan = resumo(db, 1, '2026-01', '2026-01-15')
            self.assertEqual((dez['contas'][0]['pago'], dez['projetado']), (0, -30000))
            self.assertEqual((jan['atrasos'], jan['caixa'], jan['projetado']), (0, -30000, -30000))

    def test_conciliacao_importada_preserva_origem_e_evolucao(self):
        antigo = self.banco.with_name('dados-anteriores.sqlite3')
        with conectar(antigo) as db:
            db.executescript(SCHEMA)
            db.execute("INSERT INTO casa VALUES(1,'Casa de teste')")
            db.execute('''INSERT INTO conta VALUES(1,1,'despesa','Conta anterior','Energia','Casa','Pix',
                                                  '2025-12-01',0,10000,1,0)''')
            db.execute("INSERT INTO importacao VALUES(1,'modelo.xlsx','a1',1)")
            db.execute("INSERT INTO pagamento VALUES(1,1,'2025-12-01',2000)")
            db.execute("INSERT INTO mes_encerrado VALUES(1,'2025-12')")
        preparar(antigo)
        preparar(antigo)
        with conectar(antigo) as db:
            self.assertEqual([c['id'] for c in fila(db, 1, '2026-01-01')], [1])
            jan = resumo(db, 1, '2026-01', '2026-01-01')
            self.assertEqual((jan['incerto'], jan['atrasos'], jan['caixa']), (8000, 0, 0))
            self.assertEqual(jan['projecoes'][0][1], 10000)
        with conectar(antigo) as db:
            registrar_conciliacao(db, 1, '2026-01-05', 'em_aberto', 'Saldo confirmado')
        with conectar(antigo) as db:
            self.assertFalse(fila(db, 1, '2026-01-15'))
            self.assertEqual(resumo(db, 1, '2026-01', '2026-01-15')['atrasos'], 8000)
            self.assertEqual(resumo(db, 1, '2025-12', '2026-01-15')['incerto'], 8000)
            self.assertEqual(db.execute('SELECT COUNT(*) FROM conciliacao_conta').fetchone()[0], 2)

    def test_baixa_repetida_e_estorno_sem_apagar_movimento(self):
        from app import Aplicacao
        with conectar(self.banco) as db:
            c = db.execute('''INSERT INTO conta(casa_id,tipo,descricao,categoria,pessoa,meio,vencimento,previsto,variavel,pontual)
                              VALUES(1,'despesa','Conta','Energia','Casa','Pix','2020-01-24',30000,0,0)''').lastrowid
            f = dict(conta=str(c), data='24/01/2020', valor='100', operacao='a'*32)
            Aplicacao.gravar(None, db, 1, '2020-01', '/pagamento', f)
            Aplicacao.gravar(None, db, 1, '2020-01', '/pagamento', f)
            with self.assertRaisesRegex(ValueError, 'já foi enviada'):
                Aplicacao.gravar(None, db, 1, '2020-01', '/pagamento', dict(f, valor='200'))
            Aplicacao.gravar(None, db, 1, '2020-01', '/pagamento', dict(f, operacao='b'*32))
            self.assertEqual(resumo(db, 1, '2020-01')['caixa'], -20000)
            baixa = db.execute('SELECT MIN(id) FROM pagamento').fetchone()[0]
            for _ in range(2):
                Aplicacao.gravar(None, db, 1, '2020-01', '/pagamento/estornar', dict(conta=c, pagamento=baixa, motivo='Registro duplicado'))
            self.assertEqual(db.execute('SELECT COUNT(*) FROM pagamento').fetchone()[0], 2)
            self.assertEqual(db.execute('SELECT COUNT(*) FROM estorno_pagamento').fetchone()[0], 1)
            self.assertEqual(resumo(db, 1, '2020-01')['caixa'], -10000)

    def test_saldos_transferencias_e_conta_usada_na_baixa(self):
        from app import Aplicacao
        with conectar(self.banco) as db:
            a = cadastrar_conta_financeira(db, 1, 'Conta A')
            b = cadastrar_conta_financeira(db, 1, 'Conta B')
            Aplicacao.gravar(None, db, 1, '2020-01', '/saldo-inicial', dict(conta_financeira=a, data='01/01/2020', valor='100'))
            Aplicacao.gravar(None, db, 1, '2020-01', '/saldo-inicial', dict(conta_financeira=b, data='01/01/2020', valor='50'))
            for i, tipo, data, quantia in ((1,'receita','2019-12-31',5000), (2,'receita','2020-01-01',3000), (3,'despesa','2020-01-15',2000)):
                db.execute('''INSERT INTO conta(id,casa_id,tipo,descricao,categoria,pessoa,meio,vencimento,previsto,variavel,pontual,conta_financeira_id)
                              VALUES(?,1,?,'Teste','Categoria','Casa','Pix',?,?,0,0,?)''', (i, tipo, data, quantia, a))
                db.execute('INSERT INTO pagamento(id,conta_id,data,valor,conta_financeira_id) VALUES(?,?,?,?,?)',
                           (i, i, data, quantia, a if i < 3 else None))
            self.assertEqual([m['id'] for m in baixas_sem_conta(db, 1, '2020-01-31')], [3])
            Aplicacao.gravar(None, db, 1, '2020-01', '/pagamento/financeira', dict(conta=3,pagamento=3,conta_financeira=b))
            self.assertFalse(baixas_sem_conta(db, 1, '2020-01-31'))
            f = dict(origem=a,destino=b,data='10/01/2020',valor='40',descricao='Transferência de teste',operacao='t'*32)
            for _ in range(2):
                Aplicacao.gravar(None, db, 1, '2020-01', '/transferencia', f)
            with self.assertRaisesRegex(ValueError,'diferentes'):
                Aplicacao.gravar(None, db, 1, '2020-01', '/transferencia', dict(f,destino=a))
            self.assertEqual([r['saldo'] for r in saldos_em(db, 1, '2019-12-31')], [None,None])
            self.assertEqual([r['saldo'] for r in saldos_em(db, 1, '2020-01-31')], [9000,7000])
            self.assertEqual(resumo(db, 1, '2020-01')['realizado'], {'despesa':2000, 'receita':3000})
            serie = serie_do_ano(db, 1, '2020', '2020-01-31')
            self.assertEqual((serie[0]['saldo'], serie[1]['saldo'], serie[1]['despesas'][2]), (16000,None,None))
            t = db.execute('SELECT id FROM transferencia').fetchone()[0]
            Aplicacao.gravar(None, db, 1, '2020-01', '/transferencia/estornar', dict(transferencia=t,motivo='Registro incorreto'))
            self.assertEqual([r['saldo'] for r in saldos_em(db, 1, '2020-01-31')], [13000,3000])
            self.assertEqual(resumo(db, 1, '2020-01')['caixa'], 1000)

    def test_importacao_separa_previsao_e_pagamento(self):
        linhas = [
            ('R. Fx!B3', 'receita', 'Salário', 'Receita fixa', 'PIX', '2020-01-31', 200_000, False, False),
            ('D. Fx.+Vr.!G3', 'despesa', 'Mercado', 'Alimento', 'PIX', '2020-01-05', 20_000, True, True),
        ]
        origem = Path('modelo.xlsx')
        with conectar(self.banco) as db:
            self.assertEqual(salvar(db, origem, linhas, False), 1)
        with conectar(self.banco) as db:
            self.assertEqual(salvar(db, origem, linhas, True), 1)
            dados = resumo(db, 1, '2020-01')
            self.assertEqual(dados['previsto']['receita'], 200_000)
            self.assertEqual(dados['realizado']['despesa'], 20_000)
        with conectar(self.banco) as db:
            self.assertEqual(salvar(db, origem, linhas, True), 0)

    def test_datas_brasileiras_e_validacao_do_calendario(self):
        self.assertEqual(data_valida('29/02/2024'), '2024-02-29')
        self.assertEqual(mes_valido('022024'), '2024-02')
        with self.assertRaisesRegex(ValueError, 'DD/MM/AAAA'):
            data_valida('29/02/2023')
        with self.assertRaisesRegex(ValueError, 'MM/AAAA'):
            mes_valido('13/2024')

    def test_ciclos_respeitam_data_limite_e_meses_curtos(self):
        inicio = date(2024, 1, 31)
        self.assertEqual(vencimentos_da_serie(inicio, 'unico'), ['2024-01-31'])
        self.assertEqual(vencimentos_da_serie(inicio, 'mensal', date(2024, 3, 30)), ['2024-01-31', '2024-02-29'])
        self.assertEqual(vencimentos_da_serie(inicio, 'mensal', date(2024, 3, 31)), ['2024-01-31', '2024-02-29', '2024-03-31'])
        self.assertEqual(vencimentos_da_serie(date(2024, 2, 29), 'anual', date(2028, 2, 29)),
                         ['2024-02-29', '2025-02-28', '2026-02-28', '2027-02-28', '2028-02-29'])
        with self.assertRaisesRegex(ValueError, 'data-limite'):
            vencimentos_da_serie(inicio, 'anual', date(2024, 1, 30))
        with self.assertRaisesRegex(ValueError, 'até que data'):
            vencimentos_da_serie(inicio, 'mensal')
        with self.assertRaisesRegex(ValueError, '120 lançamentos'):
            vencimentos_da_serie(inicio, 'mensal', date(2035, 1, 31))

    def test_migracao_do_catalogo_preserva_lancamento_e_pagamento(self):
        antigo = self.banco.with_name('antigo.sqlite3')
        with conectar(antigo) as db:
            db.executescript(SCHEMA)
            db.execute("INSERT INTO casa VALUES(1,'Casa de teste')")
            db.execute('''INSERT INTO conta VALUES(1,1,'despesa','Conta anterior','Categoria anterior','Casa','Pix',
                                                  '2020-01-01',99,100,1,0)''')
            db.execute("INSERT INTO pagamento VALUES(1,1,'2020-01-01',80)")
        preparar(antigo)
        preparar(antigo)
        with conectar(antigo) as db:
            c = db.execute('SELECT * FROM conta WHERE id=1').fetchone()
            t = db.execute('SELECT natureza,nome FROM tipo_conta WHERE id=?', (c['tipo_conta_id'],)).fetchone()
            self.assertEqual(tuple(t), ('despesa', 'Categoria anterior'))
            self.assertEqual((c['programada'], c['variavel'], c['previsto'], c['confirmado']), (None, 1, 99, 100))
            self.assertEqual(db.execute('SELECT valor FROM pagamento WHERE conta_id=1').fetchone()[0], 80)
            receita = db.execute("SELECT id FROM tipo_conta WHERE natureza='receita' LIMIT 1").fetchone()[0]
            with self.assertRaises(sqlite3.IntegrityError):
                db.execute('UPDATE conta SET tipo_conta_id=? WHERE id=1', (receita,))

    def test_migracao_vincula_destino_explicito_sem_inferir_meio_de_pagamento(self):
        legado = self.banco.with_name('dados-financeiros-anteriores.sqlite3')
        with conectar(legado) as db:
            db.executescript(SCHEMA)
            db.execute("INSERT INTO casa VALUES(1,'Casa de teste')")
            for natureza, meio in (('receita','Conta_Banco_do_Brasil'), ('receita','Conta_Caixa'), ('despesa','Pix'),
                                   ('despesa','A definir'), ('despesa','Caixa'), ('receita','Pix')):
                db.execute('''INSERT INTO conta(casa_id,tipo,descricao,categoria,pessoa,meio,vencimento,previsto,variavel,pontual)
                              VALUES(1,?,'Anterior','Outros','Casa',?,'2020-01-01',1000,0,0)''', (natureza, meio))
            db.execute("INSERT INTO pagamento VALUES(1,1,'2020-01-05',900)")
        preparar(legado)
        preparar(legado)
        with conectar(legado) as db:
            atuais = db.execute('''SELECT c.meio,f.nome,c.previsto FROM conta c LEFT JOIN conta_financeira f
                                   ON f.id=c.conta_financeira_id ORDER BY c.id''').fetchall()
            self.assertEqual([tuple(r) for r in atuais], [('Conta_Banco_do_Brasil','Banco do Brasil',1000),
                ('Conta_Caixa','Caixa',1000), ('Pix',None,1000), ('A definir',None,1000), ('Caixa',None,1000), ('Pix',None,1000)])
            self.assertEqual(db.execute('SELECT valor FROM pagamento WHERE id=1').fetchone()[0], 900)

    def test_criacao_de_senha_local_uma_unica_vez(self):
        banco = self.banco.with_name('novo.sqlite3')
        self.assertFalse(preparar(banco))
        http = servidor(banco, '127.0.0.1', 0)
        self.addCleanup(http.server_close)
        Thread(target=http.serve_forever, daemon=True).start()
        self.addCleanup(http.shutdown)
        cliente = HTTPConnection('127.0.0.1', http.server_port, timeout=5)
        self.addCleanup(cliente.close)

        cliente.request('GET', '/')
        pagina = cliente.getresponse().read().decode()
        token = re.search(r'name="token" value="([\w-]+)"', pagina)[1]
        self.assertIn('Criar senha familiar', pagina)

        def salvar_senha(senha, repetir, extras=None):
            headers = {'Content-Type': 'application/x-www-form-urlencoded', **(extras or {})}
            cliente.request('POST', '/configurar', urlencode(dict(token=token, senha=senha, repetir=repetir)), headers)
            resposta = cliente.getresponse()
            resposta.read()
            return resposta

        senha = 'credencial fictícia de teste'
        self.assertEqual(salvar_senha(senha, senha, {'Host': 'outro.exemplo'}).status, 403)
        self.assertEqual(salvar_senha(senha, 'diferente').status, 400)
        self.assertFalse(preparar(banco))
        self.assertIn('HttpOnly', salvar_senha(senha, senha).getheader('Set-Cookie'))
        self.assertTrue(preparar(banco))
        repeticao = salvar_senha('outra senha de teste', 'outra senha de teste')
        self.assertEqual(repeticao.status, 303)
        self.assertIsNone(repeticao.getheader('Set-Cookie'))


if __name__ == '__main__':
    unittest.main()
