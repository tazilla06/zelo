# Zelo

Trabalho da disciplina de Banco de Dados NoSQL.
Integrantes: Gabriel e Tarsila

O Zelo é um sistema para ajudar o síndico a cuidar da manutenção do prédio. Ele guarda os equipamentos do condomínio (extintor, elevador, bomba d'água, portão, gerador, caixa d'água), o histórico de manutenção de cada um e os laudos que têm data de validade, como o AVCB dos bombeiros. Também tem uma enquete para os moradores votarem no que o condomínio vai comprar, um login para o síndico com cache e estatísticas de uso no Redis, e recomendação de empresas com um grafo no Neo4j.

## 1. Descrição do sistema

### O problema

A ideia veio de ver como funciona em condomínio pequeno: o síndico controla tudo numa planilha, ou nem isso, e só descobre que o extintor venceu quando aparece a vistoria. Cada equipamento tem um prazo diferente (recarga de extintor é anual, elevador tem manutenção todo mês, caixa d'água é limpa a cada 6 meses) e quando troca o síndico o histórico costuma se perder. Também é difícil saber quanto o prédio gasta com manutenção e com qual empresa.

### O que o sistema faz

- cadastro dos equipamentos, cada tipo com os seus campos
- histórico das manutenções de cada equipamento, com custo e empresa
- controle dos laudos e das datas de validade
- painel com o que está vencido ou vai vencer (funcionalidade 1)
- relatório de quanto foi gasto com manutenção (funcionalidade 2)
- enquete de compras: o síndico cria, cada apartamento vota uma vez e todo mundo vê o resultado
- login do síndico, com a sessão guardada no Redis (seção 6)
- estatísticas de uso com Bloom filter, HyperLogLog e Count-Min Sketch (seção 6)
- recomendação de empresas de manutenção com base no que condomínios parecidos usam, num grafo do Neo4j (seção 7)

### Por que MongoDB

O principal motivo é que os equipamentos são muito diferentes entre si. Um extintor tem classe, carga e validade da recarga. Um elevador tem ART, capacidade e número de paradas. Uma bomba tem potência e vazão. Num banco relacional a gente teria que fazer uma tabela para cada tipo ou uma tabela enorme com várias colunas vazias. No MongoDB todos ficam na coleção `equipamentos` e cada documento tem só os campos que fazem sentido para ele.

O segundo motivo é o histórico de manutenção. Ele é sempre lido junto com o equipamento, então faz sentido guardar dentro do próprio documento, num array.

Mesmo sendo flexível, a gente colocou regras de validação com `$jsonSchema`: todo equipamento precisa ter tipo, local e status, extintor precisa ter classe e validade da recarga, e elevador precisa ter ART. Se faltar alguma coisa o banco não deixa inserir.

## 2. Modelagem

O banco se chama `zelo` e tem 8 coleções: `condominios`, `equipamentos`, `prestadores`, `laudos`, `sindicos`, `moradores`, `enquetes` e `votos`. As ligações entre elas são feitas pelo `_id` (por exemplo, cada equipamento guarda o `condominio_id` do prédio dele).

### O que ficou embutido e o que ficou separado

| O quê | Onde | Por quê |
|---|---|---|
| endereço e síndico | dentro de `condominios` | são poucos dados e sempre lidos junto com o condomínio |
| manutenções | dentro de `equipamentos` | pertencem a um equipamento só e aparecem na ficha dele |
| prestadores | coleção separada | a mesma empresa atende vários equipamentos e vários prédios |
| laudos | coleção separada | o AVCB é do prédio e não de um equipamento, e a gente precisa buscar laudos por validade |
| síndicos | coleção separada | são os usuários do login. O e-mail tem índice único e a senha fica só como hash |
| opções da enquete | dentro de `enquetes` | são 2 a 8 opções que não mudam depois de criadas |
| votos | coleção separada | crescem com o número de apartamentos e precisam do índice único (explicado na seção 5) |

Um exemplo de equipamento (um elevador):

```json
{
  "condominio_id": "ObjectId(...)",
  "tipo": "elevador",
  "identificacao": "ELV-A-SOCIAL",
  "local": "Bloco A",
  "status": "operacional",
  "art": "SP-2026-0451",
  "capacidade_pessoas": 8,
  "paradas": 12,
  "empresa_responsavel_id": "ObjectId(...)",
  "proxima_manutencao": "2026-11-24",
  "manutencoes": [
    { "data": "2026-10-16", "tipo": "preventiva", "descricao": "Manutenção mensal", "custo": 850 },
    { "data": "2026-10-25", "tipo": "corretiva", "descricao": "Troca do sensor da porta do 7º andar", "custo": 1320 }
  ]
}
```

Os dados de exemplo são inventados: 8 condomínios, 8 empresas de manutenção, 28 equipamentos, 5 laudos, 2 síndicos, 22 moradores, 3 enquetes e 28 votos. Dois condomínios (Jardim das Acácias e Monte Azul) têm tudo; os outros 6 só têm equipamentos e o histórico de manutenção, com a nota de 1 a 5 que o síndico deu para cada serviço. Eles foram colocados para o grafo da seção 7 ter vários prédios para comparar. As datas são calculadas a partir do dia em que o script roda, então sempre tem algo vencido e alguma enquete aberta para mostrar.

## 3. Estrutura do repositório

```
zelo/
├── README.md
├── requirements.txt
├── .env.example            modelo do .env (onde vão as connection strings)
├── .gitignore              não deixa o .env subir pro GitHub
├── database/
│   ├── conexao.py          conecta no Atlas lendo o .env
│   ├── criar_banco.py      cria as coleções, validações, índices e dados de exemplo
│   ├── consultas.py        consultas básicas (primeira entrega)
│   ├── funcionalidades.py  os pipelines das 2 funcionalidades e as regras da enquete
│   └── senha.py            gera e confere o hash da senha do síndico
├── cache/                  parte do Redis (terceira entrega)
│   ├── conexao_redis.py    conecta no Redis lendo o .env
│   ├── login.py            login do síndico: cache, sessão e limite de tentativas
│   ├── estatisticas.py     Bloom filter, HyperLogLog e Count-Min Sketch
│   ├── preparar_redis.py   cria o Bloom filter com os e-mails que estão no Mongo
│   └── simular_acessos.py  gera uma semana de acessos e compara com a conta exata
├── grafo/                  parte do Neo4j (quarta entrega)
│   ├── conexao_neo4j.py    conecta no Neo4j lendo o .env
│   ├── carregar_grafo.py   monta o grafo com os dados do MongoDB
│   └── analises.py         recomendação de empresas e centralidade
├── api/
│   └── main.py             API com FastAPI
└── frontend/
    └── app.py              tela com Streamlit
```

## 4. Funcionalidades

As duas funcionalidades estão em `database/funcionalidades.py`. A gente tentou fazer pipelines que trabalham de jeitos bem diferentes: o primeiro junta duas coleções numa lista só e trabalha com datas, e o segundo desmonta um array embutido e calcula valores.

### Funcionalidade 1: painel de vencimentos

Mostra para o síndico tudo que tem prazo (manutenção dos equipamentos e validade dos laudos) separado por urgência: vencido, vence nesta semana, vence neste mês e em dia.

1. `$match` pega os equipamentos do condomínio
2. `$project` deixa só os campos que importam e renomeia para um formato comum (item, detalhe, prazo)
3. `$unionWith` traz os laudos da outra coleção no mesmo formato, para ficar tudo numa lista só
4. `$addFields` com `$dateDiff` calcula quantos dias faltam (negativo quer dizer que já venceu)
5. `$addFields` com `$switch` classifica a urgência pelos dias que faltam
6. `$sort` e `$group` agrupam por urgência, com os itens em ordem de prazo

### Funcionalidade 2: relatório de gastos

Mostra quanto foi gasto com manutenção no período escolhido (12 meses por padrão): total, por mês, por empresa, por tipo de serviço e os 3 equipamentos que mais custaram.

1. `$match` pega os equipamentos do condomínio
2. `$unwind` no array `manutencoes`, assim cada manutenção vira um documento
3. `$match` deixa só as manutenções do período
4. `$lookup` busca o nome da empresa na coleção `prestadores`
5. `$project` com `$dateToString` transforma a data em mês (`2026-11`)
6. `$facet` faz os 5 resumos de uma vez, cada um com seu `$group` e `$sort`

A gente usou o `$facet` para a tela não precisar fazer 5 consultas separadas.

| | Painel de vencimentos | Relatório de gastos |
|---|---|---|
| como junta dados | `$unionWith` (soma linhas de outra coleção) | `$lookup` (completa cada linha com dado de outra coleção) |
| usa o array embutido | não | sim, `$unwind` em `manutencoes` |
| o que calcula | dias até o prazo | soma, média e maior valor |
| resultado | um grupo por urgência | um documento com 5 relatórios |

## 5. Enquete de compras

Essa parte foi uma ideia nossa a mais. O síndico cria uma pergunta, por exemplo "O que comprar para a área de lazer?", com as opções e o valor de cada uma. Cada apartamento recebe um código (tipo `ACA-B203`) e vota pela tela.

A regra mais importante é que cada apartamento só pode votar uma vez. Isso não ficou só no código: a coleção `votos` tem um índice único em `(enquete_id, bloco, unidade)`, então se o mesmo apartamento tentar votar de novo o próprio MongoDB recusa. A gente usou bloco e unidade em vez do morador porque quem vota é o apartamento, e se o morador mudar o voto continua sendo daquele apartamento.

O resto das regras fica na função `votar()`: o código precisa existir, ser do mesmo condomínio da enquete, a enquete precisa estar aberta e a opção precisa existir.

O resultado sai de um terceiro pipeline: `$unwind` nas opções, `$lookup` com sub-pipeline para contar os votos de cada opção (assim opção sem voto aparece com 0) e `$setWindowFields` para calcular o total e a colocação sem perder as linhas. A tela mostra só os totais, ninguém vê em quem cada apartamento votou.

### Limitações

- o código do apartamento funciona como uma senha simples, não tem login de verdade
- a conferência de que a opção existe na enquete é feita no Python, porque o `$jsonSchema` não consegue comparar com outro documento

## 6. Redis: login do síndico e estatísticas de uso

Na terceira entrega a gente colocou o Redis junto com o MongoDB. O MongoDB continua guardando os dados de verdade (inclusive os síndicos e o hash da senha deles, na coleção `sindicos`), e o Redis guarda o que é temporário ou que só precisa ser contado: sessão, cache e estatísticas.

### Login com cache

Só o síndico faz login (os moradores continuam votando com o código do apartamento). Depois de entrar, só ele consegue criar enquete, e só no próprio prédio. O código está em `cache/login.py`.

| Chave no Redis | Tipo | Prazo (TTL) | Pra que serve |
|---|---|---|---|
| `sessao:<token>` | hash | 30 min, renovado a cada uso | os dados do síndico logado. A API confere o token só no Redis, sem ir no Mongo |
| `cache:sindico:<email>` | string (JSON) | 10 min | os dados do síndico que vieram do Mongo. O próximo login usa o cache e não consulta o banco |
| `tentativas:<email>` | contador | 15 min | conta as senhas erradas. Na 5ª o e-mail fica bloqueado até o contador expirar |

O caminho de um login:

1. confere se o e-mail não está bloqueado (`tentativas:<email>`)
2. pergunta ao Bloom filter se o e-mail pode existir. Se ele disser que não, já recusa sem consultar o Mongo
3. busca o síndico no cache. Se não tiver, busca no Mongo e guarda no cache (padrão *cache-aside*)
4. confere a senha com o hash (`database/senha.py`, PBKDF2)
5. cria um token aleatório e salva a sessão no Redis com prazo de 30 minutos

A tela manda o token em toda requisição (`Authorization: Bearer <token>`). Quando o síndico clica em Sair, a chave da sessão é apagada. Se ele ficar 30 minutos sem usar, o próprio Redis apaga a sessão sozinho.

Para testar: `sindico@acacias.exemplo` ou `sindico@monteazul.exemplo`, senha `zelo1234`.

### Estatísticas com estruturas probabilísticas

Toda requisição na API passa por um middleware que registra o acesso (`cache/estatisticas.py`). O síndico vê o resultado na aba Estatísticas.

| Estrutura | Chave | O que responde | Por que aproximado está bom |
|---|---|---|---|
| **Bloom filter** | `bf:emails_sindicos` | "esse e-mail é de algum síndico?" | quando diz "não", é certeza, então evita ir no Mongo. Quando diz "sim", pode errar em 1% das vezes, mas aí o Mongo confere |
| **HyperLogLog** | `hll:visitantes:<dia>` e `hll:sindicos:<dia>` | quantos visitantes **diferentes** usaram o sistema no dia | ocupa uns 12 KB por dia, seja com 10 ou com 1 milhão de visitantes, com erro de uns 0,8% |
| **Count-Min Sketch** | `cms:rotas` | quantas vezes cada rota da API foi usada | tamanho fixo (2000 x 5 contadores). Pode contar um pouco a mais, nunca a menos |

O `PFCOUNT` com as chaves de vários dias conta a união, então quem entrou em 3 dias diferentes conta uma vez só na semana. O Count-Min Sketch não sabe listar o que contou, então os nomes das rotas ficam num `SET` normal (`rotas_vistas`) e a contagem vem do CMS.

O `cache/simular_acessos.py` gera uma semana de acessos inventados e mostra lado a lado a conta exata e a estimativa de cada estrutura, além de testar a taxa de falso positivo do Bloom filter.

O Bloom filter e o Count-Min Sketch precisam do Redis com o módulo de estruturas probabilísticas. O Redis Cloud (plano grátis) e o Redis 8 já vêm com ele.

## 7. Neo4j: grafo da rede de condomínios e recomendação de empresas

Na quarta entrega a gente montou um grafo com os condomínios, os equipamentos e as empresas que fazem a manutenção. A pergunta que ele responde é: **"preciso de uma empresa para o meu elevador (ou gerador, ou portão): qual os outros prédios usam e aprovam?"**. Num banco de documentos isso daria várias consultas e loops no Python; no grafo é seguir as ligações entre prédios, equipamentos e empresas.

### O grafo

O `grafo/carregar_grafo.py` lê os dados do MongoDB e monta o grafo (apaga o antigo antes, então pode rodar várias vezes).

| Vértice | Vem de | Propriedades |
|---|---|---|
| `Condominio` | coleção `condominios` | id, nome, cidade |
| `Equipamento` | coleção `equipamentos` | id, tipo, identificação |
| `Prestador` | coleção `prestadores` | id, nome |
| `Servico` | o tipo do equipamento e os serviços que cada empresa oferece | nome (elevador, extintor, bomba...) |

| Relacionamento | Significado | Propriedades |
|---|---|---|
| `(Equipamento)-[:FICA_EM]->(Condominio)` | onde o equipamento está | |
| `(Equipamento)-[:DO_TIPO]->(Servico)` | que tipo de serviço ele precisa | |
| `(Prestador)-[:OFERECE]->(Servico)` | o que a empresa diz que faz | |
| `(Prestador)-[:FEZ_MANUTENCAO]->(Equipamento)` | um para cada manutenção feita | data, tipo, custo, nota |

Ficam 8 condomínios, 28 equipamentos, 8 empresas e 7 serviços, ligados por 97 relacionamentos.

O modelo, com um vértice de cada tipo:

![Modelo do grafo](prints/grafo_modelo.svg)

### Funcionalidade: recomendação de empresas (filtragem colaborativa)

Está em `grafo/analises.py`. É a mesma ideia do "quem comprou isso também comprou aquilo":

1. pega as empresas que o condomínio escolhido já usa
2. dá um **peso** para cada outro condomínio: 1 + quantas empresas ele tem em comum com o escolhido. Quem contrata as mesmas empresas é um prédio "parecido", e a opinião dele vale mais
3. para cada tipo de equipamento que o condomínio tem, acha as empresas que fizeram esse serviço nos outros prédios e que o escolhido ainda não usa
4. calcula a pontuação: cada manutenção é um voto, que vale `(nota - 3) x peso`. Nota 4 ou 5 soma, nota 1 ou 2 subtrai
5. mostra as empresas com pontuação positiva, da maior para a menor

Exemplo com o Jardim das Acácias: para elevador ele recomenda a Vertical Elevadores (pontuação 16, nota média 4,8 em 4 prédios). Para extintor ele não recomenda a Chama Viva, porque as notas dela são baixas e a pontuação fica negativa.

Saída dos scripts no terminal:

![Saída do carregar_grafo e do analises](prints/terminal_analises.svg)

A mesma aba mostra também a **centralidade de grau** das empresas: em quantos condomínios da rede cada uma está. A Elevar está em metade da rede e tem a pior nota média, o que mostra uma dependência arriscada.

### Por que grafo e não MongoDB ou Redis

A recomendação segue um caminho de vários saltos: `Condominio ← Equipamento ← Prestador → Equipamento → outro Condominio`, e depois volta pelos equipamentos do mesmo tipo até as empresas que o outro prédio usa.

| Banco | Como seria |
|---|---|
| Neo4j | uma consulta Cypher que descreve o caminho. Cada salto a mais é mais um trecho do `MATCH` |
| MongoDB | as manutenções estão dentro dos equipamentos, então seria `$unwind`, `$lookup` da coleção com ela mesma para achar os prédios parecidos, outro `$lookup` para as empresas, e agrupar no fim. Dá para fazer, mas o pipeline fica longo e difícil de entender |
| Redis | não tem relacionamentos. Teríamos que montar e manter à mão um conjunto de empresas por prédio e calcular as interseções no Python |

### Consultas para ver o grafo no Aura

No Query do Neo4j Aura, dá para colar estas consultas e ver o desenho:

```cypher
// um condomínio com os equipamentos e as empresas que fizeram manutenção
MATCH p = (c:Condominio {nome: "Residencial Jardim das Acácias"})<-[:FICA_EM]-(:Equipamento)<-[:FEZ_MANUTENCAO]-(:Prestador)
RETURN p

// a rede inteira: empresas ligadas aos prédios onde trabalharam
MATCH p = (:Prestador)-[:FEZ_MANUTENCAO]->(:Equipamento)-[:FICA_EM]->(:Condominio)
RETURN p
```

Resultado da primeira consulta: o Jardim das Acácias no meio, os equipamentos dele e as empresas que fizeram manutenção. O elevador tem 3 setas da Elevar porque foram 3 manutenções.

![Jardim das Acácias no grafo](prints/grafo_acacias.svg)

Resultado da segunda consulta, a rede inteira. As empresas com mais linhas saindo (Elevar, FogoZero, Vertical e HidroServ) são as mais centrais, e os prédios que dividem a mesma empresa ficam perto um do outro.

![Rede de condomínios e empresas](prints/grafo_rede.svg)

A gente fez tudo em Cypher puro (sem a biblioteca Graph Data Science), porque o plano grátis do Neo4j AuraDB não tem a GDS.

## 8. Como rodar

Precisa do Python 3.10 ou mais novo e de contas no [MongoDB Atlas](https://www.mongodb.com/cloud/atlas/register), no [Redis Cloud](https://redis.io/try-free/) e no [Neo4j AuraDB](https://neo4j.com/product/auradb/) (os três têm plano grátis).

1. No Atlas, crie um cluster gratuito (M0), crie um usuário do banco e libere o seu IP em Network Access.
2. Em Connect > Drivers, copie a connection string e troque `<db_password>` pela senha do usuário.
3. No terminal, dentro da pasta do projeto:

```bash
pip install -r requirements.txt
cp .env.example .env        # no Windows: copy .env.example .env
```

4. No Redis Cloud, crie um banco grátis e copie a URL em Connect (`redis://default:senha@host:porta`).
5. No Neo4j AuraDB, crie uma instância grátis. Ele baixa um arquivo com a URI, o usuário e a senha.
6. Abra o `.env` e cole a connection string do Atlas no `MONGODB_URI`, a URL do Redis no `REDIS_URL` e os dados do Neo4j em `NEO4J_URI`, `NEO4J_USERNAME` e `NEO4J_PASSWORD` (são os mesmos nomes do arquivo que o Aura baixa). Se a rede da faculdade der erro de certificado (`CERTIFICATE_VERIFY_FAILED`), troque o começo da URI de `neo4j+s://` para `neo4j+ssc://`.
7. Crie o banco, prepare o Redis, monte o grafo e, se quiser, veja as funcionalidades no terminal:

```bash
python database/criar_banco.py
python -m cache.preparar_redis
python -m grafo.carregar_grafo
python database/funcionalidades.py
python -m grafo.analises
python -m cache.simular_acessos      # opcional: gera uma semana de acessos para as estatísticas
```

8. Para abrir a tela, rode a API num terminal e o Streamlit em outro:

```bash
uvicorn api.main:app --reload
```

```bash
streamlit run frontend/app.py
```

Para entrar como síndico use `sindico@acacias.exemplo` ou `sindico@monteazul.exemplo`, senha `zelo1234`. Para testar o voto dá para usar o código `ACA-B203` (Residencial Jardim das Acácias) ou `MAZ-31` (Edifício Monte Azul). As rotas da API podem ser testadas em http://localhost:8000/docs.

O `criar_banco.py` apaga o banco `zelo` e cria de novo, então pode rodar várias vezes. Depois dele, rode o `preparar_redis` e o `carregar_grafo` de novo, porque os ids mudam.
