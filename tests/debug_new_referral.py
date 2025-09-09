#!/usr/bin/env python3
"""
Debug new referral code hOVlwZ9mAAO89NP9
"""
import sys
import os

# Add current directory to path
sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'server'))

from server.database import SessionLocal
from server.database.models import Candidate, ReferralCode, Vacancy, MatchingResult

def debug_new_referral():
    """Debug new referral code hOVlwZ9mAAO89NP9"""
    db = SessionLocal()

    referral_code = "hOVlwZ9mAAO89NP9"
    candidate_id = "candidate_c6532ca7"

    print("🔍 Отладка нового реферального кода hOVlwZ9mAAO89NP9")
    print("=" * 65)

    try:
        # Check referral code
        referral = db.query(ReferralCode).filter(ReferralCode.id == referral_code).first()
        if not referral:
            print(f"❌ Реферальный код '{referral_code}' не найден в базе данных")

            # Check all referral codes to see if there's a similar one
            all_referrals = db.query(ReferralCode).all()
            print(f"\n🔍 Все реферальные коды в базе: {len(all_referrals)}")

            for ref in all_referrals[-5:]:  # Show last 5 codes
                print(f"   ID: {ref.id}, Вакансия: {ref.vacancy_id}, Использован: {ref.used}, Пользователь: {ref.used_by}")
            return

        print(f"📋 Реферальный код найден:")
        print(f"   ID: {referral.id}")
        print(f"   Вакансия ID: {referral.vacancy_id}")
        print(f"   Использован: {referral.used}")
        print(f"   Использован пользователем: {referral.used_by}")

        # Check vacancy
        vacancy = db.query(Vacancy).filter(Vacancy.id == referral.vacancy_id).first()
        if vacancy:
            print(f"\n🏢 Вакансия:")
            print(f"   Название: {vacancy.title}")
        else:
            print(f"\n❌ Вакансия с ID {referral.vacancy_id} не найдена")

        # Check candidate
        candidate = db.query(Candidate).filter(Candidate.id == candidate_id).first()
        if candidate:
            print(f"\n👤 Кандидат найден:")
            print(f"   ID: {candidate.id}")
            print(f"   ФИО: {candidate.full_name}")
            print(f"   Telegram ID: {candidate.telegram_user_id}")
            print(f"   Реферальный код: {candidate.referral_code}")
            print(f"   Создан: {candidate.created_at}")
        else:
            print(f"\n❌ Кандидат с ID {candidate_id} не найден")

        # Check if referral code was used by someone
        if referral.used and referral.used_by:
            print(f"\n✅ Реферальный код использован пользователем: {referral.used_by}")

            # Check if this user has a candidate linked
            linked_candidate = db.query(Candidate).filter(Candidate.telegram_user_id == referral.used_by).first()
            if linked_candidate:
                print(f"✅ Найден связанный кандидат: {linked_candidate.id}")
                candidate = linked_candidate  # Use this candidate for further checks
            else:
                print(f"❌ Пользователь {referral.used_by} не имеет связанного кандидата")

        # Check matching results for this candidate
        if candidate:
            matching_results = db.query(MatchingResult).filter(MatchingResult.candidate_id == candidate.id).all()
            print(f"\n📊 Результаты матчинга для кандидата: {len(matching_results)}")

            for result in matching_results:
                print(f"   Вакансия: {result.vacancy_id}")
                print(f"   Процент: {result.match_percentage}")
                print(f"   Стадия: {result.stage}")
                print(f"   Статус: {result.status}")

                # Check if this is the vacancy from referral
                if result.vacancy_id == referral.vacancy_id:
                    print(f"   🎯 Это вакансия из реферальной ссылки!")
                    has_voice_access = False

                    if (result.stage == "file_matching" and
                        result.match_percentage is not None and
                        result.match_percentage >= 30):
                        has_voice_access = True
                        print(f"   ✅ Доступ через матчинг (процент {result.match_percentage}%)")
                    elif (result.stage == "file_matching" and
                          result.status == "completed" and
                          result.match_percentage is not None and
                          result.match_percentage >= 30):
                        has_voice_access = True
                        print(f"   ✅ Доступ через матчинг (завершен, процент {result.match_percentage}%)")

                    if not has_voice_access:
                        print(f"   ❌ Нет доступа через матчинг")

        # Check all referral codes for this user
        if candidate and candidate.telegram_user_id:
            user_referrals = db.query(ReferralCode).filter(ReferralCode.used_by == candidate.telegram_user_id).all()
            print(f"\n🔗 Все использованные реферальные коды пользователя {candidate.telegram_user_id}: {len(user_referrals)}")
            for ref in user_referrals:
                print(f"   Код: {ref.id}, Вакансия: {ref.vacancy_id}")

        # Simulate voice interview access check
        print(f"\n🎤 Проверка доступа к голосовым собеседованиям:")

        if candidate and candidate.telegram_user_id:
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
                ReferralCode.used_by == candidate.telegram_user_id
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
            for vacancy_id in available_voice_interviews:
                vacancy = db.query(Vacancy).filter(Vacancy.id == vacancy_id).first()
                vacancy_name = vacancy.title if vacancy else vacancy_id
                print(f"   - {vacancy_name} ({vacancy_id})")

            if available_voice_interviews:
                print(f"\n✅ Кандидат ДОЛЖЕН видеть голосовые собеседования")
            else:
                print(f"\n❌ Кандидат НЕ увидит голосовые собеседования")

        print(f"\n🔧 Диагностика завершена")

    except Exception as e:
        print(f"❌ Ошибка при отладке: {e}")
        import traceback
        traceback.print_exc()

    finally:
        db.close()

if __name__ == "__main__":
    debug_new_referral()
