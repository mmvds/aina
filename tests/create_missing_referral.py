#!/usr/bin/env python3
"""
Create missing referral code 2U1D09k8DleyjVZh manually
"""
import sys
import os

# Add current directory to path
sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'server'))

from server.database import SessionLocal
from server.database.crud import create_referral_code, mark_referral_used
from server.database.models import Vacancy, ReferralCode
from datetime import datetime, timedelta

def create_missing_referral():
    """Create the missing referral code"""
    db = SessionLocal()

    referral_code = "2U1D09k8DleyjVZh"
    candidate_telegram_id = 6818220005  # From logs

    print("🔧 Создание отсутствующего реферального кода 2U1D09k8DleyjVZh")
    print("=" * 70)

    try:
        # Check if referral code already exists
        existing_referral = db.query(ReferralCode).filter(ReferralCode.id == referral_code).first()
        if existing_referral:
            print(f"⚠️  Реферальный код '{referral_code}' уже существует!")
            print(f"   Вакансия: {existing_referral.vacancy_id}")
            print(f"   Использован: {existing_referral.used}")
            print(f"   Пользователь: {existing_referral.used_by}")
            return

        # Find a vacancy that might be related to the candidate
        # Let's check matching results for the candidate
        from server.database.models import MatchingResult
        matching_results = db.query(MatchingResult).filter(MatchingResult.candidate_id.isnot(None)).all()

        print(f"📊 Найдено результатов матчинга: {len(matching_results)}")

        # Find candidate that has matching results
        candidates_with_matches = set()
        for result in matching_results:
            candidates_with_matches.add(result.candidate_id)

        print(f"👥 Кандидатов с матчингом: {len(candidates_with_matches)}")

        # Try to find the vacancy that was matched
        if matching_results:
            # Take the first matching result to determine the vacancy
            first_result = matching_results[0]
            vacancy_id = first_result.vacancy_id

            print(f"🎯 Используем вакансию из первого матчинга: {vacancy_id}")

            # Check vacancy exists
            vacancy = db.query(Vacancy).filter(Vacancy.id == vacancy_id).first()
            if vacancy:
                print(f"🏢 Вакансия найдена: {vacancy.title}")

                # Create referral code
                expires = datetime.now() + timedelta(days=2)
                referral = create_referral_code(db, referral_code, 336186936, vacancy_id, expires)  # HR user ID

                if referral:
                    print(f"\n✅ Реферальный код успешно создан!")
                    print(f"   ID: {referral.id}")
                    print(f"   Вакансия: {referral.vacancy_id}")
                    print(f"   Пользователь (HR): {referral.user_id}")
                    print(f"   Истекает: {referral.expires_at}")

                    # Now mark it as used by the candidate
                    mark_referral_used(db, referral_code, candidate_telegram_id)

                    # Verify it's marked as used
                    updated_referral = db.query(ReferralCode).filter(ReferralCode.id == referral_code).first()
                    if updated_referral:
                        print(f"\n✅ Реферальный код помечен как использованный!")
                        print(f"   Использован: {updated_referral.used}")
                        print(f"   Использовал пользователь: {updated_referral.used_by}")
                    else:
                        print(f"\n❌ Не удалось обновить статус реферального кода")
                else:
                    print(f"\n❌ Не удалось создать реферальный код")
            else:
                print(f"❌ Вакансия {vacancy_id} не найдена")
        else:
            print("❌ Не найдено результатов матчинга для определения вакансии")

    except Exception as e:
        print(f"❌ Ошибка: {e}")
        import traceback
        traceback.print_exc()

    finally:
        db.close()

if __name__ == "__main__":
    create_missing_referral()
