# Monta o grafo do Zelo no Neo4j com os dados que estão no MongoDB.
# Rodar da pasta do projeto, depois do criar_banco.py:
#   python -m grafo.carregar_grafo
#
# Vértices (nós):
#   (:Condominio)  (:Equipamento)  (:Prestador)  (:Servico)
# Relacionamentos:
#   (Equipamento)-[:FICA_EM]->(Condominio)
#   (Equipamento)-[:DO_TIPO]->(Servico)
#   (Prestador)-[:OFERECE]->(Servico)
#   (Prestador)-[:FEZ_MANUTENCAO {data, tipo, custo, nota}]->(Equipamento)   um por manutenção

from database.conexao import conectar
from grafo.conexao_neo4j import conectar_neo4j, consultar

# ids únicos: o MERGE fica rápido e não deixa criar o mesmo nó duas vezes
RESTRICOES = [
    "CREATE CONSTRAINT condominio_id IF NOT EXISTS FOR (n:Condominio) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT equipamento_id IF NOT EXISTS FOR (n:Equipamento) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT prestador_id IF NOT EXISTS FOR (n:Prestador) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT servico_nome IF NOT EXISTS FOR (n:Servico) REQUIRE n.nome IS UNIQUE",
]


def dados_do_mongo(db):
    # transforma os documentos em listas simples (ids viram texto e datas viram "AAAA-MM-DD")
    condominios = [{"id": str(c["_id"]), "nome": c["nome"], "cidade": c["endereco"]["cidade"]}
                   for c in db.condominios.find()]

    prestadores, ofertas = [], []
    for p in db.prestadores.find():
        prestadores.append({"id": str(p["_id"]), "nome": p["nome"]})
        ofertas += [{"prestador": str(p["_id"]), "servico": s} for s in p.get("servicos", [])]

    equipamentos, manutencoes = [], []
    for e in db.equipamentos.find():
        equipamentos.append({"id": str(e["_id"]), "condominio": str(e["condominio_id"]),
                             "tipo": e["tipo"], "identificacao": e["identificacao"]})
        for m in e.get("manutencoes", []):
            if "prestador_id" not in m:
                continue  # serviço feito sem empresa (o zelador, por exemplo) não liga a ninguém
            manutencoes.append({"prestador": str(m["prestador_id"]), "equipamento": str(e["_id"]),
                                "data": m["data"].strftime("%Y-%m-%d"), "tipo": m["tipo"],
                                "custo": m.get("custo", 0), "nota": m.get("nota", 3)})

    return {"condominios": condominios, "prestadores": prestadores, "ofertas": ofertas,
            "equipamentos": equipamentos, "manutencoes": manutencoes}


def montar_grafo(driver, dados):
    consultar(driver, "MATCH (n) DETACH DELETE n")  # apaga o grafo antigo, então pode rodar várias vezes
    for restricao in RESTRICOES:
        consultar(driver, restricao)

    # UNWIND percorre a lista que veio do Python e cria um nó (ou relacionamento) para cada item
    consultar(driver, """
        UNWIND $lista AS c
        MERGE (n:Condominio {id: c.id})
        SET n.nome = c.nome, n.cidade = c.cidade
    """, {"lista": dados["condominios"]})

    consultar(driver, """
        UNWIND $lista AS p
        MERGE (n:Prestador {id: p.id})
        SET n.nome = p.nome
    """, {"lista": dados["prestadores"]})

    consultar(driver, """
        UNWIND $lista AS o
        MATCH (p:Prestador {id: o.prestador})
        MERGE (s:Servico {nome: o.servico})
        MERGE (p)-[:OFERECE]->(s)
    """, {"lista": dados["ofertas"]})

    consultar(driver, """
        UNWIND $lista AS e
        MATCH (c:Condominio {id: e.condominio})
        MERGE (n:Equipamento {id: e.id})
        SET n.tipo = e.tipo, n.identificacao = e.identificacao
        MERGE (s:Servico {nome: e.tipo})
        MERGE (n)-[:FICA_EM]->(c)
        MERGE (n)-[:DO_TIPO]->(s)
    """, {"lista": dados["equipamentos"]})

    # CREATE e não MERGE: a mesma empresa pode ter feito várias manutenções no mesmo equipamento
    consultar(driver, """
        UNWIND $lista AS m
        MATCH (p:Prestador {id: m.prestador})
        MATCH (e:Equipamento {id: m.equipamento})
        CREATE (p)-[:FEZ_MANUTENCAO {data: m.data, tipo: m.tipo, custo: m.custo, nota: m.nota}]->(e)
    """, {"lista": dados["manutencoes"]})


def resumo_do_grafo(driver):
    nos = consultar(driver, "MATCH (n) RETURN labels(n)[0] AS tipo, count(*) AS total ORDER BY tipo")
    rels = consultar(driver, "MATCH ()-[r]->() RETURN type(r) AS tipo, count(*) AS total ORDER BY tipo")
    return nos, rels


if __name__ == "__main__":
    db = conectar()
    driver = conectar_neo4j()
    montar_grafo(driver, dados_do_mongo(db))

    nos, rels = resumo_do_grafo(driver)
    print("Grafo criado no Neo4j.")
    print("Vértices:")
    for linha in nos:
        print(f"  {linha['tipo']:12} {linha['total']}")
    print("Relacionamentos:")
    for linha in rels:
        print(f"  {linha['tipo']:16} {linha['total']}")
    driver.close()
