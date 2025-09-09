#!/usr/bin/env python3
"""
Check candidate and find associated vacancy
"""
import sys
import os

# Add current directory to path
sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'server'))

from server.database import SessionLocal
from server.database.models import Candidate, ReferralCode, Vacancy, MatchingResult

def check_candidate_and_vacancy():
    """Check candidate candidate_c6532ca7 and find associated vacancy"""
    db = SessionLocal()

    candidate_id = "candidate_c6532ca7"

    print("🔍 Проверка кандидата candidate_c6532ca7")
    print("=" * 50)

    try:
        # Check candidate
        candidate = db.query(Candidate).filter(Candidate.id == candidate_id).first()
        if not candidate:
            print(f"❌ Кандидат с ID {candidate_id} не найден")
            return

        print(f"👤 Кандидат найден:")
        print(f"   ID: {candidate.id}")
        print(f"   ФИО: {candidate.full_name}")
        print(f"   Telegram ID: {candidate.telegram_user_id}")
        print(f"   Реферальный код: {candidate.referral_code}")
        print(f"   Создан: {candidate.created_at}")

        # Check matching results for this candidate
        matching_results = db.query(MatchingResult).filter(MatchingResult.candidate_id == candidate.id).all()
        print(f"\n📊 Результаты матчинга для кандидата: {len(matching_results)}")

        if not matching_results:
            print("❌ Нет результатов матчинга для этого кандидата")
            print("Это означает, что либо:")
            print("1. Резюме еще не обработано")
            print("2. Матчинг еще не завершен")
            print("3. Произошла ошибка при матчинге")

            # Let's check if there are any matching results in the database
            all_matching = db.query(MatchingResult).all()
            print(f"\n📊 Всего результатов матчинга в базе: {len(all_matching)}")

            if all_matching:
                print("Последние 5 результатов матчинга:")
                for result in all_matching[-5:]:
                    print(f"   Кандидат: {result.candidate_id}, Вакансия: {result.vacancy_id}, Процент: {result.match_percentage}")

            return

        # Show matching results
        for i, result in enumerate(matching_results, 1):
            print(f"\n{i}. Результат матчинга:")
            print(f"   Вакансия ID: {result.vacancy_id}")
            print(f"   Процент совпадения: {result.match_percentage}")
            print(f"   Стадия: {result.stage}")
            print(f"   Статус: {result.status}")
            print(f"   Создан: {result.created_at}")

            # Check vacancy
            vacancy = db.query(Vacancy).filter(Vacancy.id == result.vacancy_id).first()
            if vacancy:
                print(f"   🏢 Название вакансии: {vacancy.title}")
            else:
                print(f"   ❌ Вакансия не найдена")

        # Find the best matching result (highest percentage)
        if matching_results:
            best_result = max(matching_results, key=lambda x: x.match_percentage or 0)
            print(f"\n🎯 Лучший результат матчинга:")
            print(f"   Вакансия: {best_result.vacancy_id}")
            print(f"   Процент: {best_result.match_percentage}")
            print(f"   Стадия: {best_result.stage}")
            print(f"   Статус: {best_result.status}")

            vacancy = db.query(Vacancy).filter(Vacancy.id == best_result.vacancy_id).first()
            if vacancy:
                print(f"   🏢 Название: {vacancy.title}")

                # Suggest creating referral code for this vacancy
                print(f"\n💡 Рекомендация: создать реферальный код для вакансии '{vacancy.title}' ({best_result.vacancy_id})")
                return best_result.vacancy_id, candidate.telegram_user_id

    except Exception as e:
        print(f"❌ Ошибка: {e}")
        import traceback
        traceback.print_exc()

    finally:
        db.close()

    return None, None

if __name__ == "__main__":
    vacancy_id, telegram_user_id = check_candidate_and_vacancy()

    if vacancy_id and telegram_user_id:
        print(f"\n📝 Для создания реферального кода используйте:")
        print(f"   Вакансия: {vacancy_id}")
        print(f"   Telegram пользователь: {telegram_user_id}")
    else:
        print("\n❌ Не удалось определить вакансию для создания реферального кода")
