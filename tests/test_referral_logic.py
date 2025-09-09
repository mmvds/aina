#!/usr/bin/env python3
"""
Test script for referral link logic and voice interview access
"""
import sys
import os

# Add current directory to path
sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'server'))

from server.database import SessionLocal
from server.database.models import ReferralCode, Candidate
from server.database.crud import get_candidate_by_referral_code, get_referral_code

def test_referral_logic():
    """Test referral link processing logic"""
    db = SessionLocal()

    print("🔗 Тестирование логики реферальных ссылок")
    print("=" * 50)

    try:
        # Get all referral codes
        referral_codes = db.query(ReferralCode).all()
        print(f"📋 Найдено реферальных кодов: {len(referral_codes)}")

        for code in referral_codes[:5]:  # Test first 5 codes
            print(f"\n🔍 Код: {code.id}")
            print(f"   Вакансия: {code.vacancy_id}")
            print(f"   Использован: {code.used}")
            print(f"   Использован пользователем: {code.used_by}")

            # Test getting candidate by referral code
            candidate = get_candidate_by_referral_code(db, code.id)
            if candidate:
                print(f"   ✅ Найден кандидат: {candidate.full_name or candidate.id}")
                print(f"   Реферальный код кандидата: {candidate.referral_code}")
                print(f"   Telegram ID: {candidate.telegram_user_id}")

                # Test voice interview access logic
                has_voice_access = False

                # Check if candidate has referral code for this vacancy
                if candidate.referral_code:
                    referral = get_referral_code(db, candidate.referral_code)
                    if referral and referral.vacancy_id == code.vacancy_id and referral.used:
                        has_voice_access = True
                        print("   🎤 Доступ к голосовому собеседованию: ✅ (через реферальный код)")

                if not has_voice_access:
                    print("   🎤 Доступ к голосовому собеседованию: ❌")
            else:
                print("   ❌ Кандидат не найден")

        print("\n📊 Статистика:")
        used_codes = db.query(ReferralCode).filter(ReferralCode.used == True).count()
        unused_codes = db.query(ReferralCode).filter(ReferralCode.used == False).count()

        linked_candidates = db.query(Candidate).filter(Candidate.telegram_user_id.isnot(None)).count()
        unlinked_candidates = db.query(Candidate).filter(Candidate.telegram_user_id.is_(None)).count()

        print(f"   Использованных кодов: {used_codes}")
        print(f"   Неиспользованных кодов: {unused_codes}")
        print(f"   Связанных кандидатов: {linked_candidates}")
        print(f"   Несвязанных кандидатов: {unlinked_candidates}")

    except Exception as e:
        print(f"❌ Ошибка при тестировании: {e}")

    finally:
        db.close()

if __name__ == "__main__":
    test_referral_logic()
