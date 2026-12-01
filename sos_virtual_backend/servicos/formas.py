"""
forma de uma conta: "conta" (conta corrente, debito, dinheiro, vale: o valor sai do saldo na hora da compra)
ou "cartao" (cartao de credito: a compra consome o limite na hora, mas so sai do saldo quando a fatura e paga)
"""
from servicos.categorizacao import normalizar

FORMAS = ("conta", "cartao")


def forma_pelo_nome(nome):
    """palpite pelo nome, para contas criadas sem dizer a forma: 'Cartão Itaú' -> cartao; 'Cartão de débito', 'Vale Refeição' -> conta"""
    palavras = set(normalizar(nome or "").split())
    if "debito" in palavras:
        return "conta"
    return "cartao" if palavras & {"cartao", "cartoes", "credito"} else "conta"
