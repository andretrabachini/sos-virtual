from flask import Blueprint, jsonify, request
from flask_jwt_extended import jwt_required

from database import db
from extensoes import usuario_id_atual
from modelos.modelos import No, PagamentoFatura
from servicos.contas import nomes_das_contas
from servicos.faturas import FaturaInvalida, em_aberto_por_cartao, registrar_pagamento, resumo_dos_cartoes
from servicos.financeiro import limites_do_mes
from servicos.lancamentos import data_da_compra
from servicos.tempo import mes_atual
from validacao import VALOR_MAX, corpo_json, data_iso, erro, mes_valido, numero, texto

faturas_bp = Blueprint("faturas", __name__, url_prefix="/api/faturas")


def _achar_conta(usuario_id, identificador, nome):
    """a conta do usuario pelo id ou pelo nome (so as dele); None se nao existir"""
    consulta = No.query.filter_by(usuario_id=usuario_id, tipo="conta")
    if isinstance(identificador, int) and not isinstance(identificador, bool):
        return consulta.filter_by(id=identificador).first()
    nome = texto(nome, 1, 100)
    return consulta.filter_by(nome=nome).first() if nome else None


@faturas_bp.route("", methods=["GET"])
@jwt_required()
def listar():
    """cartoes (limite, em aberto e disponivel) e as faturas pagas no mes: ?mes=AAAA-MM (padrao: o mes atual)"""
    usuario_id = usuario_id_atual()
    mes = request.args.get("mes") or mes_atual()
    if not mes_valido(mes):
        return erro("mês inválido (use o formato AAAA-MM)")
    inicio, fim = limites_do_mes(mes)
    pagamentos = (PagamentoFatura.query
                  .filter(PagamentoFatura.usuario_id == usuario_id, PagamentoFatura.data >= inicio, PagamentoFatura.data < fim)
                  .order_by(PagamentoFatura.data.desc(), PagamentoFatura.id.desc()).all())
    nomes = nomes_das_contas(usuario_id)
    return jsonify({"mes": mes, "cartoes": resumo_dos_cartoes(usuario_id), "pagamentos": [p.para_dict(nomes) for p in pagamentos]})


@faturas_bp.route("", methods=["POST"])
@jwt_required()
def pagar():
    """
    registra o pagamento de uma fatura: o dinheiro sai do saldo na data do pagamento e o valor em aberto do cartao diminui
      {"cartao": "Cartão Itaú" (ou "cartao_id": 3), "valor": 1200, "data": "AAAA-MM-DD" (padrao: hoje), "conta": "Conta Principal" (opcional)}
    """
    usuario_id = usuario_id_atual()
    dados = corpo_json()
    if dados is None:
        return erro("corpo da requisição inválido")

    cartao = _achar_conta(usuario_id, dados.get("cartao_id"), dados.get("cartao"))
    if cartao is None:
        return erro("cartão não encontrado: cadastre-o no Otimizador como cartão de crédito", 404)
    if cartao.forma != "cartao":
        return erro(f"«{cartao.nome}» está cadastrada como conta, não como cartão de crédito. Mude o tipo dela no Otimizador se for um cartão")

    valor = numero(dados.get("valor"), 0.01, VALOR_MAX)
    if valor is None:
        return erro("valor inválido (precisa ser maior que zero)")

    data = None
    if dados.get("data") not in (None, ""):
        lida = data_iso(dados["data"])
        if lida is None:
            return erro("data inválida (use o formato AAAA-MM-DD)")
        data, mensagem = data_da_compra(lida)
        if data is None:
            return erro(mensagem)

    conta = None
    if dados.get("conta") not in (None, ""):
        conta = _achar_conta(usuario_id, None, dados["conta"])
        if conta is None:
            return erro("conta de onde saiu o dinheiro não encontrada")

    try:
        pagamento = registrar_pagamento(usuario_id, cartao, valor, data, conta)
        db.session.commit()
    except FaturaInvalida as e:
        db.session.rollback()
        return erro(str(e))
    resposta = pagamento.para_dict(nomes_das_contas(usuario_id))
    resposta["em_aberto"] = max(em_aberto_por_cartao(usuario_id).get(cartao.id, 0.0), 0.0)
    return jsonify(resposta), 201


@faturas_bp.route("/<int:pagamento_id>", methods=["DELETE"])
@jwt_required()
def desfazer(pagamento_id):
    usuario_id = usuario_id_atual()
    pagamento = PagamentoFatura.query.filter_by(id=pagamento_id, usuario_id=usuario_id).first_or_404()
    db.session.delete(pagamento)
    db.session.commit()
    return jsonify({"mensagem": "pagamento removido"})
