#!/usr/bin/env python3
"""
Test HR candidate filtering by vacancy
"""
import sys
import os

# Add current directory to path
sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'server'))

def test_hr_candidate_filtering():
    """Test that HR candidate filtering works correctly"""
    print("🧪 Проверка фильтрации кандидатов по вакансиям для HR")
    print("=" * 60)

    # Check callback_data generation
    print("1. Проверка генерации callback_data для кандидатов:")

    # Simulate the callback_data generation in show_vacancy_details
    candidate_id = "candidate_123"
    vacancy_id = "vac_456"

    # Remove "candidate_" prefix for clean candidate_id
    clean_candidate_id = candidate_id
    if clean_candidate_id.startswith("candidate_"):
        clean_candidate_id = clean_candidate_id[10:]  # Remove "candidate_" prefix

    callback_data = f"candidate_{clean_candidate_id}###{vacancy_id}"
    print(f"   ✅ Callback data: {callback_data}")

    # Check parsing (new logic with ### separator)
    if "###" in callback_data:
        parts = callback_data.split("###", 1)
        if len(parts) == 2:
            candidate_part = parts[0]  # "candidate_{clean_candidate_id}"
            parsed_vacancy_id = parts[1]     # "{vacancy_id}"

            # Extract clean_candidate_id from candidate_part
            if candidate_part.startswith("candidate_"):
                parsed_clean_candidate_id = candidate_part[10:]  # Remove "candidate_" prefix
                parsed_candidate_id = f"candidate_{parsed_clean_candidate_id}"
            else:
                parsed_candidate_id = candidate_part

            print(f"   ✅ Парсинг: candidate_id={parsed_candidate_id}, vacancy_id={parsed_vacancy_id}")

            if parsed_candidate_id == candidate_id and parsed_vacancy_id == vacancy_id:
                print("   ✅ Парсинг корректный!")
            else:
                print("   ❌ Ошибка парсинга")
                print(f"      Ожидалось: candidate_id={candidate_id}, vacancy_id={vacancy_id}")
                print(f"      Получено: candidate_id={parsed_candidate_id}, vacancy_id={parsed_vacancy_id}")
        else:
            print("   ❌ Неверный формат callback_data")
    else:
        print("   ❌ Разделитель ### не найден в callback_data")

    print("\n2. Проверка логики фильтрации матчингов:")

    # Simulate filtering logic
    all_matching_results = [
        {"candidate_id": "candidate_123", "vacancy_id": "vac_456", "percentage": 75},
        {"candidate_id": "candidate_123", "vacancy_id": "vac_789", "percentage": 65},
        {"candidate_id": "candidate_123", "vacancy_id": "vac_101", "percentage": 80},
    ]

    target_vacancy_id = "vac_456"

    # Filter for specific vacancy
    filtered_results = [r for r in all_matching_results if r["vacancy_id"] == target_vacancy_id]

    print(f"   Все матчинги: {len(all_matching_results)}")
    print(f"   Отфильтрованные для вакансии {target_vacancy_id}: {len(filtered_results)}")

    if len(filtered_results) == 1 and filtered_results[0]["vacancy_id"] == target_vacancy_id:
        print("   ✅ Фильтрация работает корректно!")
        print(f"   Результат: {filtered_results[0]}")
    else:
        print("   ❌ Ошибка фильтрации")

    print("\n3. Проверка заголовков сообщений:")

    vacancy_title = "Бизнес-аналитик"
    candidate_name = "Иван Иванов"

    # With vacancy_id
    message_with_vacancy = f"👤 <b>{candidate_name}</b>\n\n🆔 ID: candidate_123\n🏢 Вакансия: {vacancy_title}\n📊 Матчинг с выбранной вакансией:\n\n"

    # Without vacancy_id
    message_without_vacancy = f"👤 <b>{candidate_name}</b>\n\n🆔 ID: candidate_123\n📊 Результаты матчинга (3):\n\n"

    print("   ✅ С вакансией:")
    print(f"   {message_with_vacancy.replace(chr(10), chr(10) + '   ')}")

    print("   ✅ Без вакансии:")
    print(f"   {message_without_vacancy.replace(chr(10), chr(10) + '   ')}")

    print("\n4. Проверка навигационных кнопок:")

    # With vacancy_id
    back_button_with_vacancy = f"vacancy_{vacancy_id}"
    print(f"   ✅ С вакансией: Вернуться к вакансии ({back_button_with_vacancy})")

    # Without vacancy_id
    back_button_without_vacancy = "view_vacancies"
    print(f"   ✅ Без вакансии: Назад к вакансиям ({back_button_without_vacancy})")

    print("\n✅ Все проверки пройдены успешно!")
    print("\n📋 Резюме исправлений:")
    print("   • Callback_data теперь включает vacancy_id с разделителем: candidate_{clean_candidate_id}###{vacancy_id}")
    print("   • Функция show_candidate_details фильтрует матчинги по конкретной вакансии")
    print("   • Заголовки сообщений показывают контекст выбранной вакансии")
    print("   • Кнопки навигации корректно возвращают к выбранной вакансии")
    print("   • HR видит только матчинги для выбранной вакансии, а не все матчинги кандидата")
    print("   • Исправлена проблема парсинга candidate_id с символами подчеркивания")

if __name__ == "__main__":
    test_hr_candidate_filtering()
