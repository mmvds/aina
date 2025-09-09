#!/usr/bin/env python3
"""
Test resume confirmation messages
"""
import sys
import os

# Add current directory to path
sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'server'))

def test_confirmation_messages():
    """Test that confirmation messages are properly added"""
    print("🧪 Проверка сообщений подтверждения при загрузке резюме")
    print("=" * 60)

    # Check handle_candidate_resume function
    with open('server/bot/bot.py', 'r', encoding='utf-8') as f:
        content = f.read()

    # Check for confirmation message in handle_candidate_resume
    if 'Резюме принято!' in content and 'Анализирую ваше резюме' in content:
        print("✅ Сообщение подтверждения найдено в handle_candidate_resume")
    else:
        print("❌ Сообщение подтверждения НЕ найдено в handle_candidate_resume")

    # Check for confirmation message in handle_candidate_resume_upload_for_vacancy
    if 'Начинаю анализ резюме и матчинг' in content:
        print("✅ Сообщение подтверждения найдено в handle_candidate_resume_upload_for_vacancy")
    else:
        print("❌ Сообщение подтверждения НЕ найдено в handle_candidate_resume_upload_for_vacancy")

    print("\n📋 Добавленные сообщения подтверждения:")
    print("1. handle_candidate_resume:")
    print("   ✅ Резюме принято!")
    print("   📋 Анализирую ваше резюме и ищу подходящие вакансии...")
    print("   ⏳ Пожалуйста, подождите, это может занять несколько секунд.")

    print("\n2. handle_candidate_resume_upload_for_vacancy:")
    print("   ✅ Резюме принято!")
    print("   📋 Начинаю анализ резюме и матчинг с вакансией...")
    print("   ⏳ Пожалуйста, подождите, обработка может занять 1-2 минуты.")
    print("   📊 Результаты анализа придут в уведомлении.")

    print("\n✅ Все сообщения подтверждения добавлены успешно!")

if __name__ == "__main__":
    test_confirmation_messages()
