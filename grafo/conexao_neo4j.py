import os

from dotenv import load_dotenv
from neo4j import GraphDatabase

load_dotenv()


def conectar_neo4j():
    uri = os.getenv("NEO4J_URI")
    if not uri:
        raise SystemExit("Faltou o NEO4J_URI no .env. Veja o .env.example.")
    # mesmos nomes do arquivo de credenciais que o Aura baixa, dá para copiar e colar
    usuario = os.getenv("NEO4J_USERNAME", "neo4j")
    senha = os.getenv("NEO4J_PASSWORD")
    driver = GraphDatabase.driver(uri, auth=(usuario, senha))
    driver.verify_connectivity()  # se a senha ou o endereço estiverem errados, o erro aparece aqui
    return driver


def consultar(driver, query, parametros=None):
    # roda uma consulta Cypher e devolve as linhas como dicionários
    resultado = driver.execute_query(query, parametros or {})
    return [linha.data() for linha in resultado.records]
