"""
saldo que continua de um mes para o outro, com cartao de credito

  entra no saldo:  receitas
  sai do saldo:    compras a vista (conta, debito, vale, dinheiro ou sem conta) e PAGAMENTOS DE FATURA
  NAO sai do saldo: compras no cartao de credito (so quando a fatura e paga)

  saldo no inicio do mes  = tudo que entrou e saiu da conta ANTES dele (mais o saldo inicial informado, se houver)
  saldo no fim do mes     = saldo no inicio + receitas - compras a vista - faturas pagas

as "despesas" do mes (para categorias, alertas e relatorios) continuam incluindo as compras no cartao: e o que foi gasto
"""
from sqlalchemy import func

from database import db
from modelos.modelos import PagamentoFatura, Transacao, Usuario
from servicos.faturas import ids_dos_cartoes, total_a_pagar
from servicos.financeiro import limites_do_mes


def _fluxo(usuario_id, de=None, ate=None):
    """o que aconteceu entre `de` (inclusive) e `ate` (exclusive): receitas, despesas (todas), despesas no cartao e faturas pagas"""
    cartoes = ids_dos_cartoes(usuario_id)
    transacoes = db.session.query(func.coalesce(func.sum(Transacao.valor), 0.0)).filter(Transacao.usuario_id == usuario_id)
    pagamentos = db.session.query(func.coalesce(func.sum(PagamentoFatura.valor), 0.0)).filter(PagamentoFatura.usuario_id == usuario_id)
    if de is not None:
        transacoes, pagamentos = transacoes.filter(Transacao.data >= de), pagamentos.filter(PagamentoFatura.data >= de)
    if ate is not None:
        transacoes, pagamentos = transacoes.filter(Transacao.data < ate), pagamentos.filter(PagamentoFatura.data < ate)
    receita = float(transacoes.filter(Transacao.valor > 0).scalar() or 0.0)
    despesa = -float(transacoes.filter(Transacao.valor < 0).scalar() or 0.0)
    no_cartao = -float(transacoes.filter(Transacao.valor < 0, Transacao.conta_id.in_(cartoes)).scalar() or 0.0) if cartoes else 0.0
    return {"receita": receita, "despesa": despesa, "no_cartao": no_cartao, "faturas": float(pagamentos.scalar() or 0.0)}


def _caixa(fluxo):
    """quanto o saldo variou: receitas - compras a vista - faturas pagas"""
    return fluxo["receita"] - (fluxo["despesa"] - fluxo["no_cartao"]) - fluxo["faturas"]


def saldo_anterior(usuario_id, mes, usuario=None):
    """
    saldo no INICIO do mes ("AAAA-MM"). devolve None quando nao ha como saber:
    o usuario informou um saldo inicial e este mes e anterior a ele (antes disso o sistema nao sabe quanto havia)
    - sem saldo inicial: soma tudo o que foi registrado antes do mes
    - com saldo inicial: ele vale no inicio do mes informado; so os lancamentos a partir dai entram na conta
    """
    usuario = usuario or db.session.get(Usuario, usuario_id)
    inicio, _ = limites_do_mes(mes)
    base, desde = 0.0, None
    referencia = usuario.saldo_inicial_mes if usuario else None
    if referencia:
        desde, _ = limites_do_mes(referencia)
        if inicio < desde:
            return None
        base = usuario.saldo_inicial or 0.0
    return round(base + _caixa(_fluxo(usuario_id, desde, inicio)), 2)


def resumo_com_saldo(usuario_id, mes):
    """
    o mes em numeros. despesa = tudo o que foi gasto (inclui o cartao); saldo_do_mes = so o que mexeu no saldo
      saldo_anterior (inicio do mes; None se desconhecido), saldo_do_mes e saldo_final (fim do mes)
      despesa_cartao: compras no cartao neste mes (ainda nao saem do saldo); faturas_pagas: o que saiu pelo pagamento de faturas
      cartao_em_aberto: o que falta pagar nos cartoes no fim do mes
    """
    usuario = db.session.get(Usuario, usuario_id)
    inicio, fim = limites_do_mes(mes)
    f = _fluxo(usuario_id, inicio, fim)
    anterior = saldo_anterior(usuario_id, mes, usuario)
    saldo_do_mes = round(_caixa(f), 2)
    return {
        "mes": mes,
        "saldo_anterior": anterior,
        "receita": round(f["receita"], 2),
        "despesa": round(f["despesa"], 2),
        "despesa_cartao": round(f["no_cartao"], 2),
        "despesa_a_vista": round(f["despesa"] - f["no_cartao"], 2),
        "faturas_pagas": round(f["faturas"], 2),
        "saldo_do_mes": saldo_do_mes,
        "saldo_final": None if anterior is None else round(anterior + saldo_do_mes, 2),
        "cartao_em_aberto": total_a_pagar(usuario_id, fim),
        "saldo_inicial_informado": bool(usuario and usuario.saldo_inicial_mes),
    }
