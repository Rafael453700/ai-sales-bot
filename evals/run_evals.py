import csv
import os
import time
import traceback
import sys
from datetime import datetime

print("1. Начинаем запуск...")

try:
    print("2. Настраиваем пути...")
    current_dir = os.path.dirname(os.path.abspath(__file__))
    root_dir = os.path.dirname(current_dir)
    
    # Переходим в корень, чтобы graph.py нашел PDF и Прайс
    os.chdir(root_dir)
    sys.path.append(root_dir)
    
    print("3. Импортируем бота (ждем загрузки PDF и ChromaDB, это может занять время)...")
    from graph import app as bot_app
    
    # Возвращаемся в папку evals, чтобы читать dataset.csv
    os.chdir(current_dir)
    
    print("4. Импортируем судей...")
    from judge import judge_faithfulness, judge_relevancy, judge_numeric_match
    
    print("5. Все импорты прошли успешно!")
except Exception as e:
    print("\n[КРИТИЧЕСКАЯ ОШИБКА НА ЭТАПЕ ИМПОРТА]:")
    traceback.print_exc()
    sys.exit(1)

DATASET_PATH = "dataset.csv"
RESULTS_DIR = "results"

def run_evaluation():
    if not os.path.exists(RESULTS_DIR):
        os.makedirs(RESULTS_DIR)
        
    timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    output_path = os.path.join(RESULTS_DIR, f"report_{timestamp}.csv")
    
    print(f"6. Читаем датасет: {DATASET_PATH}")
    try:
        with open(DATASET_PATH, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            questions = list(reader)
    except Exception as e:
        print(f"[ОШИБКА ЧТЕНИЯ ДАТАСЕТА]: {e}")
        return
        
    print(f"7. Найдено вопросов: {len(questions)}. Начинаем прогон...\n")
    
    results = []
    
    for i, row in enumerate(questions, 1):
        q_id = row["id"]
        question = row["question"]
        ground_truth = row["ground_truth_answer"]
        
        print(f"[{i}/{len(questions)}] Вопрос {q_id}: {question[:50]}...")
        
        # Создаем уникальную сессию для каждого вопроса, чтобы бот не путался в истории
        config = {"configurable": {"thread_id": f"eval_thread_{q_id}_{timestamp}"}}
        
        # Передаем чистый вопрос без костылей!
        initial_state = {"messages": [question]}
        
        try:
            start_time = time.time()
            final_state = bot_app.invoke(initial_state, config=config)
            elapsed = time.time() - start_time
            
            bot_answer = final_state["messages"][-1]
            # Теперь graph.py возвращает retrieved_context, судья сможет проверить faithfulness
            context = final_state.get("retrieved_context", "Контекст не сохранен")
            
            print(f"   [OK] Ответ получен за {elapsed:.1f} сек. Длина: {len(bot_answer)} симв.")
            
        except Exception as e:
            print(f"   [ОШИБКА БОТА]: {e}")
            traceback.print_exc()
            bot_answer = f"ОШИБКА: {e}"
            context = ""
            elapsed = 0
            
        print("   [ОЦЕНКА] Отправляем судьям...")
        
        try:
            faith_res = judge_faithfulness(context, bot_answer)
            rel_res = judge_relevancy(question, bot_answer)
            num_res = judge_numeric_match(ground_truth, bot_answer)
            
            print(f"   [РЕЗУЛЬТАТ] F: {faith_res['score']} | R: {rel_res['score']} | N: {num_res['score']}")
        except Exception as e:
            print(f"   [ОШИБКА СУДЬИ]: {e}")
            faith_res = {"score": 0.0, "reason": f"Ошибка: {e}"}
            rel_res = {"score": 0.0, "reason": f"Ошибка: {e}"}
            num_res = {"score": 0.0, "reason": f"Ошибка: {e}"}
        
        results.append({
            "id": q_id, 
            "question": question, 
            "ground_truth": ground_truth, 
            "bot_answer": bot_answer,
            "faithfulness": faith_res["score"], 
            "faithfulness_reason": faith_res.get("reason", ""),
            "relevancy": rel_res["score"], 
            "relevancy_reason": rel_res.get("reason", ""),
            "numeric_match": num_res["score"], 
            "numeric_reason": num_res.get("reason", ""),
            "time_sec": round(elapsed, 2)
        })
        print("-" * 40)
        
    print(f"\n[СОХРАНЕНИЕ] Записываем результаты в {output_path}...")
    try:
        with open(output_path, "w", encoding="utf-8", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=results[0].keys())
            writer.writeheader()
            writer.writerows(results)
        print("[ГОТОВО] Прогон завершен успешно!")
    except Exception as e:
        print(f"[ОШИБКА СОХРАНЕНИЯ]: {e}")

if __name__ == "__main__":
    try:
        run_evaluation()
    except Exception as e:
        print("\n[КРИТИЧЕСКАЯ ОШИБКА В ПРОЦЕССЕ]:")
        traceback.print_exc()
