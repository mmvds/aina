#!/usr/bin/env python3
"""
Test script for referral access to voice interviews
"""
import sys
import os

# Add current directory to path
sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'server'))

from server.database import SessionLocal
from server.database.models import Candidate, ReferralCode
from server.database.crud import get_referral_code

def test_referral_access_logic():
    """Test referral access logic for voice interviews"""
    db = SessionLocal()

    print("🔗 Тестирование доступа к голосовым собеседованиям по реферальным ссылкам")
    print("=" * 70)

    try:
        # Get all used referral codes
        used_referrals = db.query(ReferralCode).filter(ReferralCode.used == True).all()
        print(f"📋 Найдено использованных реферальных кодов: {len(used_referrals)}")

        for referral in used_referrals[:3]:  # Test first 3 codes
            print(f"\n🔍 Реферальный код: {referral.id}")
            print(f"   Вакансия: {referral.vacancy_id}")
            print(f"   Использован пользователем: {referral.used_by}")

            # Check if user has candidate linked
            candidate = db.query(Candidate).filter(Candidate.telegram_user_id == referral.used_by).first()
            if candidate:
                print(f"   ✅ Найден кандидат: {candidate.full_name or candidate.id}")
                print(f"   Реферальный код кандидата: {candidate.referral_code}")

                # Test voice interview access logic
                has_voice_access = False

                # Check if there's a used referral code for this vacancy linked to this user
                used_referral_check = db.query(ReferralCode).filter(
                    ReferralCode.vacancy_id == referral.vacancy_id,
                    ReferralCode.used == True,
                    ReferralCode.used_by == referral.used_by
                ).first()

                if used_referral_check:
                    has_voice_access = True
                    print("   🎤 Доступ к голосовому собеседованию: ✅ (через использованный реферальный код)")

                if not has_voice_access:
                    print("   🎤 Доступ к голосовому собеседованию: ❌")
            else:
                print("   ❌ Кандидат не найден")

        print("\n📊 Статистика:")
        total_candidates = db.query(Candidate).count()
        linked_candidates = db.query(Candidate).filter(Candidate.telegram_user_id.isnot(None)).count()
        candidates_with_codes = db.query(Candidate).filter(Candidate.referral_code.isnot(None)).count()

        print(f"   Всего кандидатов: {total_candidates}")
        print(f"   Связанных кандидатов: {linked_candidates}")
        print(f"   Кандидатов с реферальными кодами: {candidates_with_codes}")

        print("\n✅ Новая логика:")
        print("   • Доступ к голосовому собеседованию дается сразу после использования реферальной ссылки")
        print("   • Не требуется ждать завершения матчинга")
        print("   • Проверка происходит по таблице ReferralCode (used_by поле)")
        print("   • Реферальный код сохраняется в профиле кандидата для будущих ссылок")

    except Exception as e:
        print(f"❌ Ошибка при тестировании: {e}")

    finally:
        db.close()

if __name__ == "__main__":
    test_referral_access_logic()
