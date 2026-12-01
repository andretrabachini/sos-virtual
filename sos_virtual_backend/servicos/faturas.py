"""
cartoes de credito e pagamento de fatura

- uma compra no cartao consome o limite NA DATA DA COMPRA ("em aberto" sobe), mas nao sai do saldo
- o pagamento da fatura e que tira o dinheiro do saldo e reduz o valor em aberto
- em aberto de um cartao = compras nele - faturas pagas (so as registradas aqui; se voce paga uma fatura maior do que as
  compras registradas, o em aberto fica negativo e a tela mostra zero)
"""
from sqlalchemy import func

from database import db
from modelos.modelos import No, PagamentoFatura, Transacao


class FaturaInvalida(Exception):
    """problema com o pagamento de fatura, com mensagem segura para mostrar ao usuario"""


def cartoes_do_usuario(usuario_id):
    return No.query.filter_by(usuario_id=usuario_id, tipo="conta", forma="cartao").order_by(No.nome).all()


def ids_dos_cartoes(usuario_id):
    return [c.id for c in cartoes_do_usuario(usuario_id)]


def em_aberto_por_cartao(usuario_id, ate=None):
    """{cartao_id: valor ainda a pagar}, contando so o que aconteceu ANTES da data `ate` (None = tudo). pode ser negativo"""
    cartoes = ids_dos_cartoes(usuario_id)
    if not cartoes:
        return {}
    compras = db.session.query(Transacao.conta_id, func.coalesce(func.sum(Transacao.valor), 0.0)).filter(
        Transacao.usuario_id == usuario_id, Transacao.valor < 0, Transacao.conta_id.in_(cartoes))
    pagos = db.session.query(PagamentoFatura.cartao_id, func.coalesce(func.sum(PagamentoFatura.valor), 0.0)).filter(
        PagamentoFatura.usuario_id == usuario_id, PagamentoFatura.cartao_id.in_(cartoes))
    if ate is not None:
        compras, pagos = compras.filter(Transacao.data < ate), pagos.filter(PagamentoFatura.data < ate)
    compras = {cid: -float(v) for cid, v in compras.group_by(Transacao.conta_id)}
    pagos = {cid: float(v) for cid, v in pagos.group_by(PagamentoFatura.cartao_id)}
    return {cid: round(compras.get(cid, 0.0) - pagos.get(cid, 0.0), 2) for cid in cartoes}


def total_a_pagar(usuario_id, ate=None):
    """soma do que falta pagar em todos os cartoes (cartao com credito, por pagar a mais, nao abate o de outro)"""
    return round(sum(max(v, 0.0) for v in em_aberto_por_cartao(usuario_id, ate).values()), 2)


def resumo_dos_cartoes(usuario_id):
    """[{id, nome, capacidade, em_aberto, disponivel}] de cada cartao, para as telas"""
    abertos = em_aberto_por_cartao(usuario_id)
    itens = []
    for c in cartoes_do_usuario(usuario_id):
        a_pagar = max(abertos.get(c.id, 0.0), 0.0)
        itens.append({"id": c.id, "nome": c.nome, "capacidade": c.capacidade, "em_aberto": round(a_pagar, 2),
                      "disponivel": None if c.capacidade is None else round(c.capacidade - a_pagar, 2)})
    return itens


def registrar_pagamento(usuario_id, cartao, valor, data, conta=None):
    """NAO faz commit. `cartao` e `conta` ja sao objetos No do usuario (a conta que pagou e opcional, e nao pode ser um cartao)"""
    if cartao is None or cartao.tipo != "conta" or cartao.forma != "cartao":
        raise FaturaInvalida("esse pagamento precisa de um cartão de crédito cadastrado")
    if conta is not None and conta.forma == "cartao":
        raise FaturaInvalida("a fatura é paga com dinheiro de uma conta, não com outro cartão")
    pagamento = PagamentoFatura(usuario_id=usuario_id, cartao_id=cartao.id, conta_id=conta.id if conta else None, valor=valor)
    if data is not None:
        pagamento.data = data
    db.session.add(pagamento)
    return pagamento
