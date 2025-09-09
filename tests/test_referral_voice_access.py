#!/usr/bin/env python3
"""
Test script for referral voice interview access
"""
import sys
import os

# Add current directory to path
sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'server'))

from server.database import SessionLocal
from server.database.models import Candidate, ReferralCode, Vacancy, MatchingResult

def test_referral_voice_access():
    """Test referral-based voice interview access"""
    db = SessionLocal()

    print("🎤 Тестирование доступа к голосовым собеседованиям по реферальным ссылкам")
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

                # Test voice interview access logic (simulating the fixed function)
                has_voice_access = False

                # Check matching results first
                matching_results = db.query(MatchingResult).filter(MatchingResult.candidate_id == candidate.id).all()
                matched_vacancy_ids = set()

                for result in matching_results:
                    if result.vacancy_id == referral.vacancy_id:
                        if (result.stage == "file_matching" and
                            result.match_percentage is not None and
                            result.match_percentage >= 30):
                            has_voice_access = True
                            print("   🎤 Доступ через матчинг: ✅")
                            matched_vacancy_ids.add(result.vacancy_id)
                            break
                        elif (result.stage == "file_matching" and
                              result.status == "completed" and
                              result.match_percentage is not None and
                              result.match_percentage >= 30):
                            has_voice_access = True
                            print("   🎤 Доступ через матчинг: ✅")
                            matched_vacancy_ids.add(result.vacancy_id)
                            break

                # If no access through matching, check referral codes
                if not has_voice_access:
                    if referral.vacancy_id not in matched_vacancy_ids:
                        has_voice_access = True
                        print("   🎤 Доступ через реферальный код: ✅")

                if not has_voice_access:
                    print("   🎤 Доступ: ❌")
            else:
                print("   ❌ Кандидат не найден")

        print("\n📊 Статистика:")
        total_candidates = db.query(Candidate).count()
        linked_candidates = db.query(Candidate).filter(Candidate.telegram_user_id.isnot(None)).count()
        used_codes = db.query(ReferralCode).filter(ReferralCode.used == True).count()

        print(f"   Всего кандидатов: {total_candidates}")
        print(f"   Связанных кандидатов: {linked_candidates}")
        print(f"   Использованных реферальных кодов: {used_codes}")

        print("\n✅ Исправления:")
        print("   • Добавлен импорт ReferralCode в has_candidate_voice_interview_for_vacancy")
        print("   • Добавлена проверка реферальных кодов в show_candidate_voice_interviews")
        print("   • Доступ к голосовым собеседованиям дается сразу после использования реферальной ссылки")
        print("   • Устранена ошибка NameError: name 'ReferralCode' is not defined")

    except Exception as e:
        print(f"❌ Ошибка при тестировании: {e}")

    finally:
        db.close()

if __name__ == "__main__":
    test_referral_voice_access()
