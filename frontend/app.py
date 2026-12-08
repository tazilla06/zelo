# Tela do Zelo (Streamlit). A API precisa estar rodando em outro terminal.
#   streamlit run frontend/app.py

import os
from datetime import datetime

import pandas as pd
import requests
import streamlit as st

API_URL = os.getenv("ZELO_API_URL", "http://localhost:8000")

st.set_page_config(page_title="Zelo", layout="wide")


def reais(valor):
    return "R$ " + f"{valor or 0:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def data_br(texto):
    return datetime.fromisoformat(texto).strftime("%d/%m/%Y")


def cabecalho():
    # depois do login, toda chamada leva o token do síndico
    sessao = st.session_state.get("sessao")
    return {"Authorization": f"Bearer {sessao['token']}"} if sessao else {}


def sessao_expirou(resposta):
    if resposta.status_code == 401 and st.session_state.get("sessao"):
        st.session_state.sessao = None
        st.warning("Sua sessão expirou, entre de novo.")
        st.stop()


def api_get(caminho, **params):
    resposta = requests.get(API_URL + caminho, params=params, headers=cabecalho(), timeout=15)
    sessao_expirou(resposta)
    resposta.raise_for_status()
    return resposta.json()


def api_post(caminho, dados):
    resposta = requests.post(API_URL + caminho, json=dados, headers=cabecalho(), timeout=15)
    sessao_expirou(resposta)
    corpo = resposta.json()
    if resposta.ok:
        return True, corpo
    erro = corpo.get("detail", corpo)
    if isinstance(erro, list):  # erro de validação do pydantic vem como lista
        erro = "; ".join(e.get("msg", str(e)) for e in erro)
    return False, erro


st.title("Zelo")
st.caption("Inventário e manutenção predial")

try:
    condominios = api_get("/condominios")
except requests.RequestException:
    st.error("A API não está rodando. Abra outro terminal e rode: uvicorn api.main:app --reload")
    st.stop()

nomes = {c["nome"]: c["_id"] for c in condominios}
escolhido = st.sidebar.selectbox("Condomínio", list(nomes))
cid = nomes[escolhido]

# Login do síndico (a sessão fica no Redis, aqui só guardamos o token)
st.session_state.setdefault("sessao", None)
with st.sidebar:
    st.divider()
    st.subheader("Área do síndico")
    if st.session_state.sessao:
        st.write(f"Entrou como **{st.session_state.sessao['nome']}**")
        if st.button("Sair"):
            api_post("/logout", {})
            st.session_state.sessao = None
            st.rerun()
    else:
        with st.form("login"):
            email = st.text_input("E-mail")
            senha = st.text_input("Senha", type="password")
            if st.form_submit_button("Entrar"):
                ok, retorno = api_post("/login", {"email": email, "senha": senha})
                if ok:
                    st.session_state.sessao = retorno
                    st.rerun()
                else:
                    st.error(retorno)

sessao = st.session_state.sessao
sindico_daqui = bool(sessao) and sessao["condominio_id"] == cid

aba_enquetes, aba_vencimentos, aba_gastos, aba_rec, aba_nova, aba_estat = st.tabs(
    ["Enquetes", "Vencimentos", "Gastos", "Recomendações", "Nova enquete (síndico)", "Estatísticas (síndico)"]
)

# Enquetes: o morador vota com o código do apartamento
with aba_enquetes:
    enquetes = api_get(f"/condominios/{cid}/enquetes")
    if not enquetes:
        st.info("Esse condomínio ainda não tem enquete.")

    for enq in enquetes:
        with st.container(border=True):
            st.subheader(enq["titulo"])
            if enq.get("descricao"):
                st.write(enq["descricao"])
            st.caption(f"Situação: {enq['situacao']} | encerra em {data_br(enq['encerramento'])} | "
                       f"criada por {enq.get('criada_por', 'síndico')}")

            col_voto, col_resultado = st.columns(2)

            with col_voto:
                if enq["situacao"] == "aberta":
                    with st.form(f"voto_{enq['_id']}", clear_on_submit=True):
                        rotulos = {}
                        for o in enq["opcoes"]:
                            texto = f"{o['codigo']}) {o['descricao']}"
                            if o.get("valor_estimado"):
                                texto += f" ({reais(o['valor_estimado'])})"
                            rotulos[texto] = o["codigo"]
                        escolha = st.radio("Sua escolha", list(rotulos), key=f"radio_{enq['_id']}")
                        codigo = st.text_input("Código do apartamento", type="password",
                                               help="O síndico entrega um código por apartamento, ex: ACA-A101")
                        if st.form_submit_button("Votar"):
                            ok, retorno = api_post(f"/enquetes/{enq['_id']}/votos",
                                                   {"codigo_acesso": codigo, "opcao": rotulos[escolha]})
                            if ok:
                                st.success(retorno["mensagem"])
                            else:
                                st.error(retorno)
                else:
                    st.info("Votação encerrada.")

            with col_resultado:
                res = api_get(f"/enquetes/{enq['_id']}/resultado")
                tipo = "parcial" if res["situacao"] == "aberta" else "final"
                st.write(f"**Resultado {tipo}:** {res['total_votos']} de {res['total_apartamentos']} "
                         f"apartamentos votaram ({res['participacao']}%)")
                for o in res["opcoes"]:
                    st.progress(o["percentual"] / 100,
                                text=f"{o['opcao']}) {o['descricao']}: {o['votos']} voto(s), {o['percentual']}%")
                if res["situacao"] == "encerrada" and res["vencedora"]:
                    st.success(f"Ganhou: {res['vencedora']['descricao']}")

# Funcionalidade 1
with aba_vencimentos:
    st.write("Prazos dos equipamentos e laudos, do mais urgente para o menos urgente.")
    for grupo in api_get(f"/condominios/{cid}/vencimentos"):
        nome_grupo = grupo["_id"][3:]  # tira o "1. " da frente
        st.subheader(f"{nome_grupo} ({grupo['quantidade']})")
        tabela = pd.DataFrame([{
            "Prazo": data_br(i["prazo"]),
            "Dias": i["dias_restantes"],
            "Tipo": i["origem"],
            "Item": i["item"],
            "Detalhe": i["detalhe"],
        } for i in grupo["itens"]])
        st.dataframe(tabela, hide_index=True, width="stretch")

# Funcionalidade 2
with aba_gastos:
    meses = st.slider("Últimos quantos meses?", 3, 24, 12)
    rel = api_get(f"/condominios/{cid}/gastos", meses=meses)
    r = rel["resumo"]

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Total gasto", reais(r["total"]))
    c2.metric("Serviços", r["quantidade"])
    c3.metric("Média por serviço", reais(r["media"]))
    c4.metric("Maior serviço", reais(r["maior"]))

    if rel.get("por_mes"):
        st.write("**Gastos por mês**")
        por_mes = pd.DataFrame(rel["por_mes"]).rename(columns={"_id": "Mês", "total": "Total (R$)"})
        st.bar_chart(por_mes.set_index("Mês")["Total (R$)"])

    col_a, col_b, col_c = st.columns(3)
    tabelas = [(col_a, "Por prestador", "por_prestador"),
               (col_b, "Por tipo de serviço", "por_tipo_servico"),
               (col_c, "Equipamentos mais caros", "top_equipamentos")]
    for coluna, titulo, chave in tabelas:
        with coluna:
            st.write(f"**{titulo}**")
            linhas = [{"": l["_id"], "Total": reais(l["total"])} for l in rel.get(chave, [])]
            st.dataframe(pd.DataFrame(linhas), hide_index=True, width="stretch")

# Síndico cria uma enquete nova (precisa estar logado e ser síndico deste condomínio)
with aba_nova:
    if not sessao:
        st.info("Só o síndico cria enquete. Entre com o seu e-mail e senha na barra lateral.")
    elif not sindico_daqui:
        st.warning("Você é síndico de outro condomínio. Troque o condomínio na barra lateral.")
    else:
        qtd = st.number_input("Quantas opções?", min_value=2, max_value=8, value=3)
        with st.form("nova_enquete", clear_on_submit=True):
            titulo = st.text_input("Pergunta", placeholder="Ex: Qual aparelho comprar para a academia?")
            descricao = st.text_area("Explicação (opcional)")
            opcoes = []
            for i in range(int(qtd)):
                c1, c2 = st.columns([3, 1])
                desc = c1.text_input(f"Opção {chr(65 + i)}", key=f"op_{i}")
                valor = c2.number_input("Valor estimado (R$)", min_value=0.0, step=100.0, key=f"val_{i}")
                opcoes.append({"descricao": desc, "valor_estimado": valor})
            dias = st.number_input("Dias de votação", min_value=1, max_value=60, value=7)

            if st.form_submit_button("Criar enquete"):
                preenchidas = [o for o in opcoes if o["descricao"].strip()]
                ok, retorno = api_post(f"/condominios/{cid}/enquetes", {
                    "titulo": titulo,
                    "descricao": descricao,
                    "opcoes": preenchidas,
                    "dias_duracao": int(dias),
                })
                if ok:
                    st.success(f"Enquete criada: {retorno['titulo']}")
                else:
                    st.error(retorno)

# Estatísticas de uso (vêm do Redis: HyperLogLog, Count-Min Sketch e Bloom filter)
with aba_estat:
    if not sessao:
        st.info("Entre como síndico na barra lateral para ver as estatísticas.")
    else:
        est = api_get("/estatisticas", dias=7)

        c1, c2, c3 = st.columns(3)
        c1.metric("Visitantes diferentes (7 dias)", est["visitantes_no_periodo"])
        c2.metric("Síndicos que entraram (7 dias)", est["sindicos_no_periodo"])
        c3.metric("Requisições no total", est["total_requisicoes"])
        st.caption("Os visitantes são contados com HyperLogLog, então o número é aproximado (erro de uns 0,8%).")

        st.write("**Visitantes diferentes por dia**")
        por_dia = pd.DataFrame(est["por_dia"])
        por_dia["dia"] = por_dia["dia"].map(data_br)
        st.bar_chart(por_dia.set_index("dia")["visitantes"])

        st.write("**Telas mais usadas** (contadas com Count-Min Sketch)")
        rotas = pd.DataFrame(est["rotas_mais_usadas"], columns=["rota", "acessos"])
        st.dataframe(rotas.rename(columns={"rota": "Rota da API", "acessos": "Acessos"}),
                     hide_index=True, width="stretch")

        if est["bloom_emails"]:
            b = est["bloom_emails"]
            st.caption(f"Bloom filter de e-mails: {b['emails_no_filtro']} e-mail(s) de síndico, "
                       f"capacidade de {b['capacidade']}.")

# Recomendações de empresas (vêm do grafo no Neo4j)
with aba_rec:
    st.write("Empresas que condomínios parecidos usam e avaliam bem, para os tipos de equipamento "
             "que este condomínio tem. Condomínio parecido é o que contrata as mesmas empresas.")
    try:
        rec = api_get(f"/condominios/{cid}/recomendacoes")
        rede = api_get("/rede/prestadores")
    except requests.RequestException:
        st.error("Não deu para consultar o grafo. Confira o NEO4J_URI no .env e se rodou o carregar_grafo.")
        st.stop()

    st.write("**Empresas recomendadas**")
    if rec["recomendacoes"]:
        tabela = pd.DataFrame(rec["recomendacoes"]).rename(columns={
            "servico": "Serviço", "prestador": "Empresa", "pontuacao": "Pontuação",
            "nota_media": "Nota média", "condominios": "Condomínios", "servicos": "Serviços feitos"})
        st.dataframe(tabela, hide_index=True, width="stretch")
    else:
        st.info("Nenhuma empresa nova com boas avaliações para os equipamentos deste condomínio.")

    col_a, col_b = st.columns(2)
    with col_a:
        st.write("**Condomínios parecidos**")
        parecidos = [{"Condomínio": p["condominio"], "Empresas em comum": ", ".join(p["empresas"])}
                     for p in rec["parecidos"]]
        st.dataframe(pd.DataFrame(parecidos), hide_index=True, width="stretch")
    with col_b:
        st.write("**Empresas mais centrais na rede**")
        central = [{"Empresa": c["prestador"], "Condomínios": c["condominios"],
                    "% da rede": f"{c['centralidade']:.0f}%", "Nota média": c["nota_media"]}
                   for c in rede]
        st.dataframe(pd.DataFrame(central), hide_index=True, width="stretch")
