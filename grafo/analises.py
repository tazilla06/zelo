# Funcionalidade com o grafo do Neo4j: recomendação de prestadores para um condomínio.
#
# A ideia é a mesma do "quem comprou isso também comprou aquilo" (filtragem colaborativa):
# olhamos as empresas que OUTROS condomínios usaram para os mesmos tipos de equipamento
# e as notas que eles deram. A opinião de um condomínio parecido vale mais, e "parecido"
# quer dizer que ele contrata as mesmas empresas que o condomínio que pediu a recomendação.
#
# Também tem uma análise de centralidade: quais empresas estão ligadas a mais condomínios.
# Rodar da pasta do projeto:  python -m grafo.analises

from grafo.conexao_neo4j import conectar_neo4j, consultar

# Condomínios parecidos: quantas empresas cada um tem em comum com o condomínio escolhido
CONDOMINIOS_PARECIDOS = """
MATCH (c:Condominio {id: $cid})<-[:FICA_EM]-(:Equipamento)<-[:FEZ_MANUTENCAO]-(p:Prestador)
      -[:FEZ_MANUTENCAO]->(:Equipamento)-[:FICA_EM]->(outro:Condominio)
WHERE outro.id <> c.id
RETURN outro.nome AS condominio, count(DISTINCT p) AS empresas_em_comum,
       collect(DISTINCT p.nome) AS empresas
ORDER BY empresas_em_comum DESC, condominio
"""

RECOMENDAR_PRESTADORES = """
// 1. empresas que o condomínio já usa
MATCH (c:Condominio {id: $cid})
OPTIONAL MATCH (c)<-[:FICA_EM]-(:Equipamento)<-[:FEZ_MANUTENCAO]-(minha:Prestador)
WITH c, collect(DISTINCT minha.id) AS minhas

// 2. peso de cada outro condomínio: 1 + quantas empresas ele tem em comum com o escolhido
MATCH (outro:Condominio)
WHERE outro.id <> c.id
OPTIONAL MATCH (outro)<-[:FICA_EM]-(:Equipamento)<-[:FEZ_MANUTENCAO]-(comum:Prestador)
WHERE comum.id IN minhas
WITH c, minhas, outro, 1 + count(DISTINCT comum) AS peso

// 3. tipos de equipamento que o condomínio tem
MATCH (c)<-[:FICA_EM]-(:Equipamento)-[:DO_TIPO]->(s:Servico)
WITH DISTINCT c, minhas, outro, peso, s

// 4. empresas que fizeram esse serviço nos outros condomínios e que o escolhido ainda não usa
MATCH (s)<-[:DO_TIPO]-(e:Equipamento)-[:FICA_EM]->(outro),
      (p:Prestador)-[m:FEZ_MANUTENCAO]->(e)
WHERE NOT p.id IN minhas

// 5. pontuação: cada manutenção é um voto. Nota acima de 3 soma, abaixo de 3 subtrai,
//    e o voto de um condomínio parecido vale mais (peso)
WITH s, p, sum((m.nota - 3) * peso) AS pontuacao, avg(m.nota) AS nota_media,
     count(DISTINCT outro) AS condominios, count(m) AS servicos
WHERE pontuacao > 0
RETURN s.nome AS servico, p.nome AS prestador, pontuacao,
       round(nota_media * 10) / 10 AS nota_media, condominios, servicos
ORDER BY pontuacao DESC, servico
"""

# Centralidade de grau: em quantos condomínios cada empresa está presente.
# Uma empresa muito central é importante para a rede, mas também é um risco:
# se ela fechar ou atrasar, muitos prédios ficam sem manutenção.
CENTRALIDADE_PRESTADORES = """
MATCH (todos:Condominio)
WITH count(todos) AS total
MATCH (p:Prestador)
OPTIONAL MATCH (p)-[m:FEZ_MANUTENCAO]->(e:Equipamento)-[:FICA_EM]->(c:Condominio)
WITH total, p, count(DISTINCT c) AS condominios, count(DISTINCT e) AS equipamentos,
     count(m) AS servicos, sum(m.custo) AS faturamento, avg(m.nota) AS nota_media
RETURN p.nome AS prestador, condominios, equipamentos, servicos, faturamento,
       round(nota_media * 10) / 10 AS nota_media,
       round(100.0 * condominios / total) AS centralidade
ORDER BY condominios DESC, servicos DESC, prestador
"""


def recomendar_prestadores(driver, condominio_id):
    return {
        "parecidos": consultar(driver, CONDOMINIOS_PARECIDOS, {"cid": condominio_id}),
        "recomendacoes": consultar(driver, RECOMENDAR_PRESTADORES, {"cid": condominio_id}),
    }


def centralidade_prestadores(driver):
    return consultar(driver, CENTRALIDADE_PRESTADORES)


if __name__ == "__main__":
    from database.conexao import conectar

    db = conectar()
    cond = db.condominios.find_one({"nome": "Residencial Jardim das Acácias"})
    driver = conectar_neo4j()

    rec = recomendar_prestadores(driver, str(cond["_id"]))
    print("Condomínio:", cond["nome"])
    print("\nCondomínios parecidos (usam as mesmas empresas):")
    for p in rec["parecidos"]:
        print(f"  {p['condominio']:35} {p['empresas_em_comum']} em comum: {', '.join(p['empresas'])}")

    print("\nEmpresas recomendadas:")
    for r in rec["recomendacoes"]:
        print(f"  {r['servico']:12} {r['prestador']:35} pontuação {r['pontuacao']:>3}  "
              f"nota média {r['nota_media']}  ({r['condominios']} condomínio(s))")

    print("\nCentralidade das empresas na rede:")
    for c in centralidade_prestadores(driver):
        print(f"  {c['prestador']:35} {c['condominios']} condomínio(s), {c['centralidade']:.0f}% da rede")
    driver.close()
