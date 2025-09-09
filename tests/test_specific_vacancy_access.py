#!/usr/bin/env python3
"""
Test voice interview access for specific vacancy Бизнес-аналитик (vac_3df9145b)
"""
import sys
import os

# Add current directory to path
sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'server'))

from server.database import SessionLocal
from server.database.models import Candidate, ReferralCode, Vacancy, MatchingResult

def test_specific_vacancy_access():
    """Test voice interview access for vacancy vac_3df9145b"""
    db = SessionLocal()

    vacancy_id = "vac_3df9145b"  # Бизнес-аналитик
    telegram_user_id = 6818220005  # From candidate

    print("🎯 Тестирование доступа к вакансии Бизнес-аналитик (vac_3df9145b)")
    print("=" * 70)

    try:
        # Get vacancy
        vacancy = db.query(Vacancy).filter(Vacancy.id == vacancy_id).first()
        if vacancy:
            print(f"🏢 Вакансия: {vacancy.title}")
        else:
            print(f"❌ Вакансия {vacancy_id} не найдена")
            return

        # Get candidate by telegram user
        candidate = db.query(Candidate).filter(Candidate.telegram_user_id == telegram_user_id).first()
        if candidate:
            print(f"👤 Кандидат: {candidate.id} (Telegram ID: {candidate.telegram_user_id})")
        else:
            print(f"❌ Кандидат с Telegram ID {telegram_user_id} не найден")
            return

        print(f"\n🔍 Проверка доступа к голосовому собеседованию для вакансии {vacancy_id}:")

        # Simulate the has_candidate_voice_interview_for_vacancy function
        has_voice_access = False

        # First, try to get candidate linked to this Telegram user
        if candidate:
            # If candidate is linked, check their specific matchings
            matching_results = db.query(MatchingResult).filter(MatchingResult.candidate_id == candidate.id).all()

            print(f"📊 Результаты матчинга для кандидата: {len(matching_results)}")

            # Check if there's completed matching with high percentage (>=30%) for this vacancy
            for result in matching_results:
                print(f"   Вакансия: {result.vacancy_id}, Процент: {result.match_percentage}, Стадия: {result.stage}, Статус: {result.status}")

                if result.vacancy_id == vacancy_id:
                    print(f"   🎯 Найден результат матчинга для целевой вакансии!")

                    # More flexible check - allow any status if percentage is set and high enough
                    if (result.stage == "file_matching" and
                        result.match_percentage is not None and
                        result.match_percentage >= 30):
                        has_voice_access = True
                        print(f"   ✅ Доступ через матчинг (процент {result.match_percentage}%)")
                        break
                    elif (result.stage == "file_matching" and
                          result.status == "completed" and
                          result.match_percentage is not None and
                          result.match_percentage >= 30):
                        has_voice_access = True
                        print(f"   ✅ Доступ через матчинг (завершен, процент {result.match_percentage}%)")
                        break
                    else:
                        print(f"   ❌ Недостаточный процент матчинга: {result.match_percentage}")

            # Alternative check: if candidate has used a referral code for this vacancy, allow voice interview
            if not has_voice_access:
                print(f"\n🔗 Проверка реферальных кодов...")
                used_referral = db.query(ReferralCode).filter(
                    ReferralCode.vacancy_id == vacancy_id,
                    ReferralCode.used == True,
                    ReferralCode.used_by == telegram_user_id
                ).first()

                if used_referral:
                    has_voice_access = True
                    print(f"   ✅ Доступ через реферальный код: {used_referral.id}")
                    print(f"   Реферальный код: {used_referral.id}")
                    print(f"   Вакансия: {used_referral.vacancy_id}")
                    print(f"   Использован: {used_referral.used}")
                    print(f"   Использовал: {used_referral.used_by}")
                else:
                    print(f"   ❌ Реферальный код для вакансии {vacancy_id} не найден")

        else:
            print(f"❌ Кандидат не связан с Telegram пользователем {telegram_user_id}")

        print(f"\n🎤 ИТОГОВЫЙ РЕЗУЛЬТАТ:")
        if has_voice_access:
            print(f"✅ ДОСТУП К ГОЛОСОВОМУ СОБЕСЕДОВАНИЮ ЕСТЬ")
            print(f"   Кнопка должна быть: 🎤 Голосовое собеседование")
        else:
            print(f"❌ ДОСТУПА К ГОЛОСОВОМУ СОБЕСЕДОВАНИЮ НЕТ")
            print(f"   Кнопка будет: 📄 Загрузить резюме")

        # Check all referral codes for this user
        print(f"\n🔗 Все реферальные коды пользователя {telegram_user_id}:")
        all_user_referrals = db.query(ReferralCode).filter(ReferralCode.used_by == telegram_user_id).all()
        for ref in all_user_referrals:
            print(f"   Код: {ref.id}, Вакансия: {ref.vacancy_id}, Использован: {ref.used}")

    except Exception as e:
        print(f"❌ Ошибка: {e}")
        import traceback
        traceback.print_exc()

    finally:
        db.close()

if __name__ == "__main__":
    test_specific_vacancy_access()
