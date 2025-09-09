#!/usr/bin/env python3
"""
Create missing referral code hOVlwZ9mAAO89NP9 manually
"""
import sys
import os

# Add current directory to path
sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'server'))

from server.database import SessionLocal
from server.database.crud import create_referral_code, mark_referral_used
from server.database.models import Candidate, ReferralCode, Vacancy, MatchingResult
from datetime import datetime, timedelta

def create_missing_referral():
    """Create the missing referral code hOVlwZ9mAAO89NP9"""
    db = SessionLocal()

    referral_code = "hOVlwZ9mAAO89NP9"
    candidate_id = "candidate_c6532ca7"
    vacancy_id = "vac_3df9145b"  # From matching result
    telegram_user_id = 6818220005  # From candidate

    print("🔧 Создание отсутствующего реферального кода hOVlwZ9mAAO89NP9")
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

        print(f"📝 Создаем реферальный код:")
        print(f"   Код: {referral_code}")
        print(f"   Вакансия: {vacancy_id} (Бизнес-аналитик)")
        print(f"   Кандидат: {candidate_id}")
        print(f"   Telegram пользователь: {telegram_user_id}")

        # Create referral code
        expires = datetime.now() + timedelta(days=2)
        referral = create_referral_code(db, referral_code, telegram_user_id, vacancy_id, expires)  # HR created it

        if referral:
            print(f"\n✅ Реферальный код успешно создан!")
            print(f"   ID: {referral.id}")
            print(f"   Вакансия: {referral.vacancy_id}")
            print(f"   Пользователь (создатель): {referral.user_id}")
            print(f"   Истекает: {referral.expires_at}")

            # Mark as used by the candidate
            mark_referral_used(db, referral_code, telegram_user_id)

            # Verify it's marked as used
            updated_referral = db.query(ReferralCode).filter(ReferralCode.id == referral_code).first()
            if updated_referral:
                print(f"\n✅ Реферальный код помечен как использованный!")
                print(f"   Использован: {updated_referral.used}")
                print(f"   Использовал пользователь: {updated_referral.used_by}")

                # Now test the voice interview access logic
                print(f"\n🎤 Тестирование доступа к голосовым собеседованиям:")

                # Get candidate
                candidate = db.query(Candidate).filter(Candidate.id == candidate_id).first()

                if candidate:
                    # Get all matching results for this candidate
                    matching_results = db.query(MatchingResult).filter(MatchingResult.candidate_id == candidate.id).all()

                    # Check for completed matching with high percentage
                    available_voice_interviews = []
                    matched_vacancy_ids = set()

                    for result in matching_results:
                        should_show = False
                        if (result.stage == "file_matching" and
                            result.match_percentage is not None and
                            result.match_percentage >= 30):
                            should_show = True
                        elif (result.stage == "file_matching" and
                              result.status == "completed" and
                              result.match_percentage is not None and
                              result.match_percentage >= 30):
                            should_show = True

                        if should_show:
                            available_voice_interviews.append(result.vacancy_id)
                            matched_vacancy_ids.add(result.vacancy_id)
                            print(f"   ✅ Доступ через матчинг к вакансии {result.vacancy_id}")

                    # Also check for used referral codes
                    used_referrals = db.query(ReferralCode).filter(
                        ReferralCode.used == True,
                        ReferralCode.used_by == telegram_user_id
                    ).all()

                    print(f"   📋 Найдено использованных реферальных кодов: {len(used_referrals)}")

                    for ref in used_referrals:
                        if ref.vacancy_id not in matched_vacancy_ids:
                            available_voice_interviews.append(ref.vacancy_id)
                            matched_vacancy_ids.add(ref.vacancy_id)
                            print(f"   ✅ Доступ через реферальный код к вакансии {ref.vacancy_id}")
                        else:
                            print(f"   ℹ️  Вакансия {ref.vacancy_id} уже доступна через матчинг")

                    print(f"\n📋 Итоговый список доступных вакансий: {len(available_voice_interviews)}")
                    for vac_id in available_voice_interviews:
                        vacancy = db.query(Vacancy).filter(Vacancy.id == vac_id).first()
                        vacancy_name = vacancy.title if vacancy else vac_id
                        print(f"   - {vacancy_name} ({vac_id})")

                    if available_voice_interviews:
                        print(f"\n✅ КАНДИДАТ СЕЙЧАС ДОЛЖЕН ВИДЕТЬ ГОЛОСОВЫЕ СОБЕСЕДОВАНИЯ!")
                    else:
                        print(f"\n❌ Кандидат НЕ увидит голосовые собеседования")
                else:
                    print(f"\n❌ Кандидат не найден")
            else:
                print(f"\n❌ Не удалось обновить статус реферального кода")
        else:
            print(f"\n❌ Не удалось создать реферальный код")

    except Exception as e:
        print(f"❌ Ошибка: {e}")
        import traceback
        traceback.print_exc()

    finally:
        db.close()

if __name__ == "__main__":
    create_missing_referral()
