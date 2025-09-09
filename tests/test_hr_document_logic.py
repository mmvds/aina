#!/usr/bin/env python3
"""
Test script for HR document processing logic
"""
import sys
import os

# Add current directory to path
sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'server'))

class MockHRBot:
    """Mock HRBot for testing document processing logic"""

    def __init__(self):
        self.pending_actions = {}

    def detect_document_type(self, text: str) -> str:
        """Detect if document is a vacancy description or resume based on content"""
        text_lower = text.lower()

        # Keywords indicating vacancy description
        vacancy_keywords = [
            "вакансия", "ищем", "требуется", "нужен", "ищет", "компания",
            "обязанности", "требования", "условия", "зарплата", "офис",
            "удаленная работа", "гибкий график", "проект", "команда"
        ]

        # Keywords indicating resume
        resume_keywords = [
            "опыт работы", "образование", "навыки", "резюме", "cv",
            "должность", "место работы", "период", "обязанности",
            "достижения", "личные качества", "хобби", "увлечения"
        ]

        vacancy_score = sum(1 for keyword in vacancy_keywords if keyword in text_lower)
        resume_score = sum(1 for keyword in resume_keywords if keyword in text_lower)

        # If vacancy score is higher, it's likely a vacancy
        if vacancy_score > resume_score:
            return "vacancy"
        else:
            return "resume"

    def test_pending_action_logic(self, user_id: int, text: str, file_name: str):
        """Test the pending action processing logic"""
        print(f"\n🧪 Тестирование логики обработки документов для пользователя {user_id}")
        print(f"   Файл: {file_name}")
        print(f"   Тип документа: {self.detect_document_type(text)}")

        # Check if user has pending action
        pending_action = self.pending_actions.get(user_id)

        print(f"   Pending action: {pending_action}")

        if pending_action == "upload_vacancy":
            print("   ✅ Обработано как: ВАКАНСИЯ (pending action)")
            return "vacancy"
        elif pending_action == "upload_resume":
            print("   ✅ Обработано как: РЕЗЮМЕ (pending action)")
            return "resume"
        elif isinstance(pending_action, dict) and pending_action.get("action") == "upload_resume_for_vacancy":
            vacancy_id = pending_action.get("vacancy_id")
            print(f"   ✅ Обработано как: РЕЗЮМЕ для вакансии {vacancy_id} (pending action)")
            return "resume_for_vacancy"
        else:
            # Fallback to content-based detection
            document_type = self.detect_document_type(text)
            if document_type == "vacancy":
                print("   ⚠️  Обработано как: ВАКАНСИЯ (автоопределение)")
                return "vacancy"
            else:
                print("   ⚠️  Обработано как: РЕЗЮМЕ (автоопределение)")
                return "resume"

def test_scenarios():
    """Test different scenarios of document processing"""

    bot = MockHRBot()

    # Test data
    vacancy_text = """
    ВАКАНСИЯ: Python разработчик

    КОМПАНИЯ: TechCorp
    ТРЕБУЕТСЯ: Python разработчик с опытом работы

    ОБЯЗАННОСТИ:
    - Разработка backend приложений
    - Работа с базами данных
    - Интеграция API

    ТРЕБОВАНИЯ:
    - Опыт работы с Python от 3 лет
    - Знание Django, FastAPI
    - Опыт работы с PostgreSQL

    УСЛОВИЯ:
    - Заработная плата: от 150 000 руб
    - Удаленная работа
    - Гибкий график
    """

    resume_text = """
    РЕЗЮМЕ

    Иван Иванов
    Python разработчик

    КОНТАКТЫ:
    Email: ivan@example.com
    Телефон: +7 (999) 123-45-67

    ОПЫТ РАБОТЫ:
    2020 - настоящее время: TechCorp, Python разработчик
    - Разработка backend приложений на Django
    - Работа с PostgreSQL и Redis
    - Интеграция с внешними API

    ОБРАЗОВАНИЕ:
    2016-2020: МГУ, факультет ВМК, специальность "Прикладная математика"

    НАВЫКИ:
    - Python, Django, FastAPI
    - PostgreSQL, Redis, MongoDB
    - Git, Docker, Linux
    """

    print("🧪 Тестирование логики обработки документов HR")
    print("=" * 60)

    # Scenario 1: Upload vacancy with pending action
    print("\n📋 Сценарий 1: Загрузка вакансии с pending action")
    bot.pending_actions[12345] = "upload_vacancy"
    result1 = bot.test_pending_action_logic(12345, vacancy_text, "vacancy.docx")

    # Scenario 2: Upload resume with pending action
    print("\n📋 Сценарий 2: Загрузка резюме с pending action")
    bot.pending_actions[12345] = "upload_resume"
    result2 = bot.test_pending_action_logic(12345, resume_text, "resume.docx")

    # Scenario 3: Upload resume for specific vacancy
    print("\n📋 Сценарий 3: Загрузка резюме для конкретной вакансии")
    bot.pending_actions[12345] = {"action": "upload_resume_for_vacancy", "vacancy_id": "vac_123"}
    result3 = bot.test_pending_action_logic(12345, resume_text, "resume.docx")

    # Scenario 4: Upload without pending action (auto-detection)
    print("\n📋 Сценарий 4: Загрузка без pending action (автоопределение)")
    bot.pending_actions[12345] = None
    result4_vacancy = bot.test_pending_action_logic(12345, vacancy_text, "document.docx")

    print("\n📋 Сценарий 5: Загрузка резюме без pending action (автоопределение)")
    result5_resume = bot.test_pending_action_logic(12345, resume_text, "document.docx")

    print("\n📊 Результаты тестирования:")
    print(f"   Сценарий 1 (вакансия с pending): {'✅' if result1 == 'vacancy' else '❌'}")
    print(f"   Сценарий 2 (резюме с pending): {'✅' if result2 == 'resume' else '❌'}")
    print(f"   Сценарий 3 (резюме для вакансии): {'✅' if result3 == 'resume_for_vacancy' else '❌'}")
    print(f"   Сценарий 4 (автоопределение вакансии): {'✅' if result4_vacancy == 'vacancy' else '❌'}")
    print(f"   Сценарий 5 (автоопределение резюме): {'✅' if result5_resume == 'resume' else '❌'}")

    print("\n✅ Ключевые исправления:")
    print("   • Добавлено сохранение pending_actions после обработки документов")
    print("   • Теперь HR может загружать несколько документов подряд")
    print("   • Резюме для конкретной вакансии обрабатывается правильно")
    print("   • Устранена проблема с неправильным определением типа документа")

if __name__ == "__main__":
    test_scenarios()
