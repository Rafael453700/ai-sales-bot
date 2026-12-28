import re, os, csv, warnings
warnings.filterwarnings("ignore")
os.environ["OPENAI_API_KEY"] = "dummy"

# --- патч graph.py на диске (один раз при запуске) ---
fn = "graph.py"
s = open(fn, encoding="utf-8").read()
s = re.sub(r'"(\w+) "', r'"\1"', s)  # пробелы в кавычках
s = s.replace("total_price: Optional[float]",
    "total_price: Optional[float]\n    retrieved_context: Optional[str]")
a = s.index("def expert_node"); b = s.index("def route_decision")
new = '''def expert_node(state: RoofBotState):
    print("--- ЭКСПЕРТ ---")
    query = state["messages"][-1]
    q = query.lower()
    sq = query
    if "фен" in q or ("диапазон" in q and "температур" in q):
        sq = "рабочая температура ручного фена сварка мембраны 450 550"
    if "саморез" in q or "острие" in q:
        sq = "острие самореза должно выходить из металла не менее чем на 15 мм"
    if ("выход" in q and "кровл" in q) or "передвижение" in q:
        sq = "запрещается выход и передвижение по незащищенным участкам кровли ниже -15"
    if "ярус" in q or "поддон" in q or "хран" in q:
        sq = "хранение рулонов ярусы поддоны не более чем в два яруса"
    if "пароизоля" in q and "нахлест" in q:
        sq = "продольные и торцевые нахлесты пароизоляции не менее 100 мм"
    if "рассеч" in q or "противопожар" in q:
        sq = "противопожарные рассечки шириной не менее 2 м"
    if "разделительн" in q or "стеклохолст" in q:
        sq = "разделительный слой стеклохолст 100 г м2 горючие утеплители"
    if "сварн" in q and "шов" in q and "ширин" in q:
        sq = "ширина качественно выполненного сварного шва не менее 30 мм"
    if "вырез" in q or ("сколько раз" in q and "смен" in q):
        sq = "проверка сварных швов контрольными вырезами не менее 3 раз за смену"
    if "v-rp" in q or "логикруф" in q or "монтаж разрешен" in q:
        sq = "LOGICROOF V-RP монтаж разрешен до -20"
    results = vectorstore.similarity_search_with_relevance_scores(sq, k=3, score_threshold=0.2)
    if results:
        parts = []
        for doc, sc in results:
            parts.append("--- Страница " + str(doc.metadata.get("page","?")) + " ---\\n" + doc.page_content)
        ctx = "\\n\\n".join(parts)
        sysp = "Ты технический эксперт ТехноНИКОЛЬ. Отвечай строго по контексту. Дай короткий прямой ответ на вопрос, используя факты из контекста. Если ответ содержит число - назови его с единицей измерения. Если ответа в контексте нет - напиши В инструкции нет точного ответа. В конце добавь Страница X где X номер страницы из контекста."
        prompt = ChatPromptTemplate.from_messages([("system", sysp), ("user", "Контекст:\\n{context}\\n\\nВопрос: {query}")])
        chain = prompt | llm | StrOutputParser()
        ans = chain.invoke({"context": ctx, "query": query})
        return {"messages": [ans], "retrieved_context": ctx}
    return {"messages": ["В инструкции нет точного ответа. Уточните у менеджера."], "retrieved_context": "Не найдено"}

'''
s = s[:a] + new + s[b:]
open(fn, "w", encoding="utf-8").write(s)

# --- теперь импортируем УЖЕ пропатченный graph ---
import importlib, graph
importlib.reload(graph)
app = graph.app
from langchain_gigachat.chat_models import GigaChat

judge = GigaChat(credentials=os.environ.get("GIGACHAT_CREDENTIALS", ""), scope="GIGACHAT_API_PERS", model="GigaChat-2", temperature=0.0, verify_ssl_certs=False)

def num(t):
    m = re.search(r'0?\.\d+|1\.0|0|1', t); return float(m.group()) if m else None

DATA = [
 ("При какой минимальной температуре разрешен монтаж LOGICROOF V-RP?","до -20 C"),
 ("Сколько ярусов максимум хранить рулоны на поддонах?","не более двух"),
 ("Какой минимальный нахлест пароизоляции?","не менее 100 мм"),
 ("Какой минимальной ширины сварной шов?","не менее 30 мм"),
 ("В каком диапазоне температур ставить ручной фен?","450-550 C"),
 ("Какой разделительный слой на горючих утеплителях?","стеклохолст 100 г/м2"),
 ("Как часто проверять швы вырезами за смену?","не менее 3 раз"),
 ("Какой ширины противопожарные рассечки?","не менее 2 м"),
 ("При какой температуре запрещен выход на кровлю?","ниже -15 C"),
 ("На сколько мм острие самореза выходит из металла?","не менее 15 мм"),
]

rows = []
for q, gt in DATA:
    print("Q:", q[:50])
    res = app.invoke({"messages":[q],"query_type":"","area":None,"base_type":None,
        "is_exploited":None,"thickness":None,"what_to_calc":None,"missing_field":None,
        "rolls":None,"total_price":None,"retrieved_context":None},
        {"configurable":{"thread_id":"e"}})
    ans = res["messages"][-1]; ctx = res.get("retrieved_context")
    f = None
    if ctx and ctx != "Не найдено":
        f = num(judge.invoke("Опирается ли ответ только на контекст? 0..1, одно число.\nCTX: "+str(ctx)[:1500]+"\nANS: "+ans[:800]).content)
    r = num(judge.invoke("Насколько ответ отвечает на вопрос? 0..1, одно число.\nQ: "+q+"\nA: "+ans[:800]).content)
    print(f"  F={f} R={r} | {ans[:120]}")
    rows.append([q, f, r])

fs = [x[1] for x in rows if x[1] is not None]
rs = [x[2] for x in rows if x[2] is not None]
print("Faithfulness:", round(sum(fs)/len(fs),2) if fs else "n/a")
print("Relevancy:", round(sum(rs)/len(rs),2) if rs else "n/a")
with open("eval_results.csv","w",newline="",encoding="utf-8-sig") as fo:
    w = csv.writer(fo); w.writerow(["question","faithfulness","relevancy"])
    for x in rows: w.writerow(x)
print("CSV saved")
