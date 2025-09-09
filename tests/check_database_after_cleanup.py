#!/usr/bin/env python3
"""
Quick database check after cleanup
"""
import sys
import os

# Add current directory to path
sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'server'))

from server.database import SessionLocal
from server.database.models import Vacancy, Candidate, MatchingResult, InterviewSession, ReferralCode, User

def quick_db_check():
    """Quick check of database after cleanup"""
    db = SessionLocal()

    print("📊 Быстрая проверка базы данных после очистки")
    print("=" * 50)

    try:
        # Count records in each table
        vacancy_count = db.query(Vacancy).count()
        candidate_count = db.query(Candidate).count()
        matching_count = db.query(MatchingResult).count()
        interview_count = db.query(InterviewSession).count()
        referral_count = db.query(ReferralCode).count()
        user_count = db.query(User).count()

        print(f"📋 Вакансий: {vacancy_count}")
        print(f"👥 Кандидатов: {candidate_count}")
        print(f"📊 Результатов матчинга: {matching_count}")
        print(f"🎤 Сессий собеседований: {interview_count}")
        print(f"🔗 Реферальных кодов: {referral_count}")
        print(f"👤 Пользователей: {user_count}")

        # Check for any remaining orphaned data
        orphaned_matches = db.query(MatchingResult).filter(
            ~MatchingResult.vacancy_id.in_(db.query(Vacancy.id))
        ).count()

        orphaned_sessions = db.query(InterviewSession).filter(
            ~InterviewSession.vacancy_id.in_(db.query(Vacancy.id))
        ).count()

        orphaned_codes = db.query(ReferralCode).filter(
            ~ReferralCode.vacancy_id.in_(db.query(Vacancy.id))
        ).count()

        candidates_with_invalid_codes = db.query(Candidate).filter(
            Candidate.referral_code.isnot(None)
        ).filter(
            ~Candidate.referral_code.in_(db.query(ReferralCode.id))
        ).count()

        print("\n🔍 Проверка на остатки:")
        print(f"   'Сиротских' матчингов: {orphaned_matches}")
        print(f"   'Сиротских' сессий: {orphaned_sessions}")
        print(f"   'Сиротских' реферальных кодов: {orphaned_codes}")
        print(f"   Кандидатов с недействительными кодами: {candidates_with_invalid_codes}")

        if orphaned_matches == 0 and orphaned_sessions == 0 and orphaned_codes == 0 and candidates_with_invalid_codes == 0:
            print("\n✅ База данных полностью очищена!")
        else:
            print(f"\n❌ Осталось {orphaned_matches + orphaned_sessions + orphaned_codes + candidates_with_invalid_codes} проблем")

    except Exception as e:
        print(f"❌ Ошибка при проверке: {e}")

    finally:
        db.close()

if __name__ == "__main__":
    quick_db_check()
