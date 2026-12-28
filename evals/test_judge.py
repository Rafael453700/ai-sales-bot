from judge import judge_faithfulness, judge_relevancy, judge_numeric_match

print("=== ТЕСТИРУЕМ СУДЕЙ ===")

print("\n1. Проверяем Faithfulness (должно быть 1.0)...")
res1 = judge_faithfulness("Монтаж разрешен до -20°С", "Монтаж можно делать при -20°С.")
print(f"Результат: {res1}")

print("\n2. Проверяем Relevancy (должно быть 0.0)...")
res2 = judge_relevancy("Какая температура фена?", "Монтаж разрешен до -20°С.")
print(f"Результат: {res2}")

print("\n3. Проверяем Numeric (должно быть 0.0, так как 15 != 20)...")
res3 = judge_numeric_match("не менее 15 мм", "Саморез выходит на 20 мм.")
print(f"Результат: {res3}")

print("\n=== ТЕСТ ЗАВЕРШЕН ===")
input("Нажми Enter, чтобы закрыть окно...")
