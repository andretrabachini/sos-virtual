"""
testes do cartao de credito: a compra consome o limite na data da compra, mas o saldo so diminui no pagamento da fatura
rodar: py -m pytest tests/test_api_cartoes.py -v   (banco SQLite em memoria; veja conftest.py)
"""
import pytest
from dateutil.relativedelta import relativedelta

from servicos.tempo import hoje


def mes(delta=0):
    return (hoje().replace(day=1) + relativedelta(months=delta)).strftime("%Y-%m")


def em(delta, dia=10):
    return (hoje().replace(day=1) + relativedelta(months=delta, days=dia - 1)).strftime("%Y-%m-%d")


@pytest.fixture()
def ana(cliente):
    r = cliente.post("/api/auth/cadastro", json={"nome": "Ana Teste", "email": "ana@x.com", "senha": "senha1234", "lgpd_aceito": True})
    return {"Authorization": "Bearer " + r.get_json()["token"]}


@pytest.fixture()
def bia(cliente):
    r = cliente.post("/api/auth/cadastro", json={"nome": "Bia Teste", "email": "b@x.com", "senha": "senha1234", "lgpd_aceito": True})
    return {"Authorization": "Bearer " + r.get_json()["token"]}


def conta(c, h, nome, **extra):
    r = c.post("/api/contas", headers=h, json={"nome": nome, **extra})
    assert r.status_code == 201, r.get_json()
    return r.get_json()


def lanca(c, h, descricao, valor, data, **extra):
    r = c.post("/api/transacoes", headers=h, json={"descricao": descricao, "valor": valor, "data": data, **extra})
    assert r.status_code == 201, r.get_json()


def saldo(c, h, m=None):
    r = c.get("/api/saldo" + (f"?mes={m}" if m else ""), headers=h)
    assert r.status_code == 200, r.get_json()
    return r.get_json()


def paga(c, h, cartao="Cartão Itaú", valor=100, **extra):
    return c.post("/api/faturas", headers=h, json={"cartao": cartao, "valor": valor, **extra})


# ===================================================================== a forma da conta
@pytest.mark.parametrize("nome,forma", [("Cartão Itaú", "cartao"), ("Cartao Nubank", "cartao"), ("Nubank crédito", "cartao"), ("Cartão de débito", "conta"),
                                         ("Conta Principal", "conta"), ("Vale Alimentação", "conta"), ("Carteira", "conta")])
def test_forma_deduzida_do_nome(cliente, ana, nome, forma):
    assert conta(cliente, ana, nome)["forma"] == forma


def test_forma_informada_vale_mais_que_o_nome(cliente, ana):
    assert conta(cliente, ana, "Nubank", forma="cartao")["forma"] == "cartao"
    assert conta(cliente, ana, "Cartão Antigo", forma="conta")["forma"] == "conta"


@pytest.mark.parametrize("forma", ["credito", "", None, 5, ["cartao"], "CARTAO"])
def test_forma_invalida_e_recusada(cliente, ana, forma):
    assert cliente.post("/api/contas", headers=ana, json={"nome": "X", "forma": forma}).status_code == 400


def test_mudar_a_forma_da_conta(cliente, ana):
    c = conta(cliente, ana, "Nubank")
    assert cliente.put(f"/api/contas/{c['id']}", headers=ana, json={"forma": "cartao"}).get_json()["forma"] == "cartao"
    assert [x["forma"] for x in cliente.get("/api/contas", headers=ana).get_json()] == ["cartao"]
    assert cliente.put(f"/api/contas/{c['id']}", headers=ana, json={"forma": "conta"}).get_json()["forma"] == "conta"


def test_conta_criada_pela_compra_ou_pela_compra_parcelada_tambem_ganha_forma(cliente, ana):
    lanca(cliente, ana, "Mercado", -50, em(0), conta="Cartão Novo")
    assert cliente.post("/api/parcelamentos", headers=ana, json={"descricao": "TV", "valor_vista": 600, "parcelas": 3, "conta": "Cartão Meli"}).status_code == 201
    formas = {x["nome"]: x["forma"] for x in cliente.get("/api/contas", headers=ana).get_json()}
    assert formas == {"Cartão Novo": "cartao", "Cartão Meli": "cartao"}


def test_cartao_mostra_em_aberto_e_disponivel_e_conta_nao(cliente, ana):
    conta(cliente, ana, "Cartão Itaú", capacidade=3000)
    conta(cliente, ana, "Conta Principal")
    lanca(cliente, ana, "Mercado", -450, em(0), conta="Cartão Itaú")
    lanca(cliente, ana, "Aluguel", -1000, em(0), conta="Conta Principal")
    contas = {x["nome"]: x for x in cliente.get("/api/contas", headers=ana).get_json()}
    assert contas["Cartão Itaú"]["em_aberto"] == 450 and contas["Cartão Itaú"]["disponivel"] == 2550
    assert "em_aberto" not in contas["Conta Principal"] and "disponivel" not in contas["Conta Principal"]


def test_cartao_sem_limite_informado_nao_tem_disponivel(cliente, ana):
    conta(cliente, ana, "Cartão Itaú")
    lanca(cliente, ana, "Mercado", -100, em(0), conta="Cartão Itaú")
    c = cliente.get("/api/contas", headers=ana).get_json()[0]
    assert c["em_aberto"] == 100 and c["disponivel"] is None


# ============================================ o saldo so diminui no pagamento da fatura
def test_compra_no_cartao_nao_reduz_o_saldo(cliente, ana):
    conta(cliente, ana, "Cartão Itaú", capacidade=3000)
    lanca(cliente, ana, "Salário", 3000, em(-1))
    lanca(cliente, ana, "Mercado", -500, em(0), conta="Cartão Itaú")
    s = saldo(cliente, ana)
    assert (s["despesa"], s["despesa_cartao"], s["despesa_a_vista"]) == (500, 500, 0)             # foi gasto, mas ainda nao saiu da conta
    assert (s["saldo_anterior"], s["saldo_do_mes"], s["saldo_final"]) == (3000, 0, 3000) and s["cartao_em_aberto"] == 500


def test_pagar_a_fatura_reduz_o_saldo(cliente, ana):
    conta(cliente, ana, "Cartão Itaú")
    lanca(cliente, ana, "Salário", 3000, em(-1))
    lanca(cliente, ana, "Mercado", -500, em(0), conta="Cartão Itaú")
    assert paga(cliente, ana, valor=500).status_code == 201
    s = saldo(cliente, ana)
    assert (s["faturas_pagas"], s["saldo_do_mes"], s["saldo_final"], s["cartao_em_aberto"]) == (500, -500, 2500, 0)
    assert s["despesa"] == 500                          # a fatura nao e uma despesa nova: o gasto foi contado uma vez so


def test_fatura_paga_no_mes_seguinte_a_compra(cliente, ana):
    conta(cliente, ana, "Cartão Itaú")
    lanca(cliente, ana, "Salário", 3000, em(-2))
    lanca(cliente, ana, "TV", -800, em(-1), conta="Cartão Itaú")                                  # comprou no mes passado, no cartao
    assert paga(cliente, ana, valor=800, data=em(0, 5)).status_code == 201                        # pagou a fatura neste mes
    passado, atual = saldo(cliente, ana, mes(-1)), saldo(cliente, ana)
    assert (passado["despesa"], passado["saldo_do_mes"], passado["saldo_final"], passado["cartao_em_aberto"]) == (800, 0, 3000, 800)
    assert (atual["saldo_anterior"], atual["faturas_pagas"], atual["saldo_do_mes"], atual["saldo_final"], atual["cartao_em_aberto"]) == (3000, 800, -800, 2200, 0)


def test_pagamento_parcial_e_pagamento_maior_que_o_devido(cliente, ana):
    conta(cliente, ana, "Cartão Itaú", capacidade=1000)
    lanca(cliente, ana, "Mercado", -500, em(0), conta="Cartão Itaú")
    paga(cliente, ana, valor=200)
    c = cliente.get("/api/faturas", headers=ana).get_json()["cartoes"][0]
    assert (c["em_aberto"], c["disponivel"]) == (300, 700)
    paga(cliente, ana, valor=900)                                                                  # pagou uma fatura maior que as compras registradas
    c = cliente.get("/api/faturas", headers=ana).get_json()["cartoes"][0]
    assert (c["em_aberto"], c["disponivel"]) == (0, 1000)                                          # nunca mostra divida negativa
    assert saldo(cliente, ana)["faturas_pagas"] == 1100                                            # mas o dinheiro que saiu e todo o que foi pago


def test_compras_a_vista_e_sem_conta_continuam_reduzindo_o_saldo(cliente, ana):
    conta(cliente, ana, "Conta Principal")
    lanca(cliente, ana, "Salário", 1000, em(0))
    lanca(cliente, ana, "Na conta", -100, em(0), conta="Conta Principal")
    lanca(cliente, ana, "Sem conta", -50, em(0))
    s = saldo(cliente, ana)
    assert (s["despesa_a_vista"], s["despesa_cartao"], s["saldo_do_mes"]) == (150, 0, 850)


def test_categorias_e_despesas_continuam_contando_o_que_foi_gasto_no_cartao(cliente, ana):
    conta(cliente, ana, "Cartão Itaú")
    lanca(cliente, ana, "Mercado", -300, em(0), conta="Cartão Itaú")
    d = cliente.get("/api/dashboard", headers=ana).get_json()
    assert d["despesa_total"] == 300 and d["por_categoria"] == {"Alimentação": 300}                # relatorio por categoria: o que foi gasto
    assert d["saldo"] == 0 and d["despesa_cartao"] == 300 and d["faturas_pagas"] == 0 and d["cartao_em_aberto"] == 300


def test_alerta_de_limite_conta_a_compra_no_cartao(cliente, ana):
    conta(cliente, ana, "Cartão Itaú")
    cliente.post("/api/alertas", headers=ana, json={"categoria": "Lazer", "limite": 100})
    r = cliente.post("/api/transacoes", headers=ana, json={"descricao": "Cinema", "valor": -150, "conta": "Cartão Itaú"})
    assert len(r.get_json()["alertas"]) == 1


def test_mudar_o_tipo_da_conta_muda_o_saldo_dos_lancamentos_dela(cliente, ana):
    c = conta(cliente, ana, "Nubank", forma="conta")
    lanca(cliente, ana, "Mercado", -300, em(0), conta="Nubank")
    assert saldo(cliente, ana)["saldo_do_mes"] == -300
    cliente.put(f"/api/contas/{c['id']}", headers=ana, json={"forma": "cartao"})
    assert saldo(cliente, ana)["saldo_do_mes"] == 0 and saldo(cliente, ana)["cartao_em_aberto"] == 300
    cliente.put(f"/api/contas/{c['id']}", headers=ana, json={"forma": "conta"})
    assert saldo(cliente, ana)["saldo_do_mes"] == -300


def test_excluir_o_cartao_libera_as_compras_e_mantem_as_faturas_pagas(cliente, ana):
    c = conta(cliente, ana, "Cartão Itaú")
    lanca(cliente, ana, "Mercado", -300, em(0), conta="Cartão Itaú")
    paga(cliente, ana, valor=100)
    assert cliente.delete(f"/api/contas/{c['id']}", headers=ana).status_code == 200
    s = saldo(cliente, ana)
    assert s["despesa_cartao"] == 0 and s["despesa_a_vista"] == 300 and s["faturas_pagas"] == 100          # as compras viram "sem conta"; o pagamento ja feito fica
    pagamento = cliente.get("/api/faturas", headers=ana).get_json()["pagamentos"][0]
    assert pagamento["cartao_id"] is None and pagamento["valor"] == 100


def test_excluir_a_conta_de_onde_saiu_o_pagamento_mantem_o_pagamento(cliente, ana):
    corrente = conta(cliente, ana, "Conta Principal")
    conta(cliente, ana, "Cartão Itaú")
    paga(cliente, ana, valor=100, conta="Conta Principal")
    assert cliente.delete(f"/api/contas/{corrente['id']}", headers=ana).status_code == 200
    p = cliente.get("/api/faturas", headers=ana).get_json()["pagamentos"][0]
    assert p["conta_id"] is None and p["cartao"] == "Cartão Itaú"


def test_com_saldo_inicial_so_conta_o_que_veio_depois(cliente, ana):
    conta(cliente, ana, "Cartão Itaú")
    lanca(cliente, ana, "Antigo", -400, em(-5), conta="Cartão Itaú")
    paga(cliente, ana, valor=400, data=em(-5, 20))
    cliente.put("/api/auth/perfil", headers=ana, json={"saldo_inicial": 1000, "saldo_inicial_mes": mes(-2)})
    lanca(cliente, ana, "Mercado", -100, em(-1), conta="Cartão Itaú")
    paga(cliente, ana, valor=100, data=em(0, 3))
    assert saldo(cliente, ana, mes(-1))["saldo_anterior"] == 1000 and saldo(cliente, ana, mes(0))["saldo_anterior"] == 1000       # a compra no cartao ainda nao saiu
    assert saldo(cliente, ana, mes(0))["saldo_final"] == 900                                                                       # e o pagamento sai neste mes


def test_cada_usuario_tem_os_proprios_cartoes_e_faturas(cliente, ana, bia):
    conta(cliente, ana, "Cartão Itaú")
    conta(cliente, bia, "Cartão Itaú")
    lanca(cliente, ana, "Mercado", -300, em(0), conta="Cartão Itaú")
    paga(cliente, bia, valor=50)
    assert saldo(cliente, ana)["faturas_pagas"] == 0 and saldo(cliente, ana)["cartao_em_aberto"] == 300
    assert saldo(cliente, bia)["faturas_pagas"] == 50 and cliente.get("/api/faturas", headers=ana).get_json()["pagamentos"] == []


# ===================================================================== a API de faturas
def test_pagar_uma_fatura(cliente, ana):
    conta(cliente, ana, "Cartão Itaú", capacidade=2000)
    conta(cliente, ana, "Conta Principal")
    lanca(cliente, ana, "Mercado", -500, em(0), conta="Cartão Itaú")
    r = paga(cliente, ana, valor=300, conta="Conta Principal")
    d = r.get_json()
    assert r.status_code == 201 and (d["cartao"], d["conta"], d["valor"], d["em_aberto"]) == ("Cartão Itaú", "Conta Principal", 300, 200)
    assert d["data"].startswith(hoje().strftime("%Y-%m-%d"))


def test_pagar_pelo_id_do_cartao_e_com_data_antiga(cliente, ana):
    c = conta(cliente, ana, "Cartão Itaú")
    r = cliente.post("/api/faturas", headers=ana, json={"cartao_id": c["id"], "valor": 80, "data": em(-3, 7)})
    assert r.status_code == 201 and r.get_json()["data"].startswith(em(-3, 7))
    assert len(cliente.get(f"/api/faturas?mes={mes(-3)}", headers=ana).get_json()["pagamentos"]) == 1
    assert cliente.get("/api/faturas", headers=ana).get_json()["pagamentos"] == []                # o do mes atual nao traz o antigo


def test_so_um_cartao_pode_receber_pagamento_de_fatura(cliente, ana, bia):
    conta(cliente, ana, "Conta Principal")
    conta(cliente, ana, "Cartão Itaú")
    conta(cliente, bia, "Cartão da Bia")
    r = paga(cliente, ana, cartao="Conta Principal")
    assert r.status_code == 400 and "não como cartão de crédito" in r.get_json()["erro"]
    assert paga(cliente, ana, cartao="Cartão Fantasma").status_code == 404
    assert paga(cliente, ana, cartao="Cartão da Bia").status_code == 404                           # cartao de outra pessoa
    assert cliente.post("/api/faturas", headers=ana, json={"valor": 10}).status_code == 404
    assert paga(cliente, ana, conta="Cartão Itaú").status_code == 400                              # a fatura nao se paga com outro cartao
    assert paga(cliente, ana, conta="Conta que nao existe").status_code == 400


@pytest.mark.parametrize("valor", [0, -50, "abc", True, None, 10 ** 12, [5]])
def test_valor_invalido(cliente, ana, valor):
    conta(cliente, ana, "Cartão Itaú")
    assert paga(cliente, ana, valor=valor).status_code == 400


@pytest.mark.parametrize("data", ["ontem", "2026-13-45", 20261023, ["2026-10-01"], "01/10/2026"])
def test_data_invalida(cliente, ana, data):
    conta(cliente, ana, "Cartão Itaú")
    assert paga(cliente, ana, data=data).status_code == 400


@pytest.mark.parametrize("deslocamento", [dict(months=13), dict(years=-6)])
def test_data_fora_do_limite(cliente, ana, deslocamento):
    conta(cliente, ana, "Cartão Itaú")
    assert paga(cliente, ana, data=(hoje() + relativedelta(**deslocamento)).strftime("%Y-%m-%d")).status_code == 400


def test_pedido_quebrado_e_sem_login(cliente, ana):
    assert cliente.post("/api/faturas", headers=ana, data="x", content_type="text/plain").status_code == 400
    assert cliente.post("/api/faturas", json={"cartao": "X", "valor": 1}).status_code == 401
    assert cliente.get("/api/faturas").status_code == 401


def test_listar_faturas(cliente, ana):
    conta(cliente, ana, "Cartão Itaú", capacidade=1000)
    conta(cliente, ana, "Cartão Meli")
    conta(cliente, ana, "Conta Principal")
    lanca(cliente, ana, "Mercado", -250, em(0), conta="Cartão Itaú")
    paga(cliente, ana, valor=100)
    d = cliente.get("/api/faturas", headers=ana).get_json()
    assert d["mes"] == mes(0) and [c["nome"] for c in d["cartoes"]] == ["Cartão Itaú", "Cartão Meli"]              # a conta corrente nao aparece
    assert d["cartoes"][0] == {"id": d["cartoes"][0]["id"], "nome": "Cartão Itaú", "capacidade": 1000, "em_aberto": 150, "disponivel": 850}
    assert len(d["pagamentos"]) == 1 and d["pagamentos"][0]["valor"] == 100


@pytest.mark.parametrize("m", ["2026-13", "10/2026", "abc", "1999-12", "2101-01"])
def test_listar_faturas_mes_invalido(cliente, ana, m):
    assert cliente.get(f"/api/faturas?mes={m}", headers=ana).status_code == 400


def test_desfazer_um_pagamento_devolve_o_saldo(cliente, ana, bia):
    conta(cliente, ana, "Cartão Itaú")
    lanca(cliente, ana, "Salário", 1000, em(0))
    pid = paga(cliente, ana, valor=400).get_json()["id"]
    assert saldo(cliente, ana)["saldo_final"] == 600
    assert cliente.delete(f"/api/faturas/{pid}", headers=bia).status_code == 404                  # outra pessoa nao apaga
    assert cliente.delete(f"/api/faturas/{pid}", headers=ana).status_code == 200
    assert saldo(cliente, ana)["saldo_final"] == 1000 and cliente.delete(f"/api/faturas/{pid}", headers=ana).status_code == 404


def test_exportar_e_excluir_a_conta_incluem_as_faturas(cliente, ana):
    from app import app
    from modelos.modelos import PagamentoFatura
    conta(cliente, ana, "Cartão Itaú")
    paga(cliente, ana, valor=100)
    exportado = cliente.get("/api/auth/meus-dados", headers=ana).get_json()
    assert exportado["faturas_pagas"][0]["valor"] == 100 and exportado["faturas_pagas"][0]["cartao"] == "Cartão Itaú"
    assert cliente.delete("/api/auth/conta", headers=ana, json={"senha": "senha1234"}).status_code == 200
    with app.app_context():
        assert PagamentoFatura.query.count() == 0
