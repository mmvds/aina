#!/usr/bin/env python3
"""
Database integrity checker for LLMployer
"""
import sys
import os

# Add current directory to path
sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'server'))

from server.database import SessionLocal
from server.database.models import Vacancy, Candidate, MatchingResult, InterviewSession, ReferralCode, User
# from server.database.crud import get_all_vacancies, get_all_candidates
import json

def check_database_integrity():
    """Check database for orphaned records and inconsistencies"""
    db = SessionLocal()

    print("🔍 Проверка целостности базы данных LLMployer")
    print("=" * 60)

    issues_found = []

    try:
        # 1. Check for orphaned matching results
        print("\n1. Проверка результатов матчинга...")
        matching_results = db.query(MatchingResult).all()
        orphaned_matches = []

        for match in matching_results:
            vacancy = db.query(Vacancy).filter(Vacancy.id == match.vacancy_id).first()
            candidate = db.query(Candidate).filter(Candidate.id == match.candidate_id).first()

            if not vacancy:
                orphaned_matches.append({
                    'id': match.id,
                    'vacancy_id': match.vacancy_id,
                    'candidate_id': match.candidate_id,
                    'issue': 'vacancy_not_found'
                })
            elif not candidate:
                orphaned_matches.append({
                    'id': match.id,
                    'vacancy_id': match.vacancy_id,
                    'candidate_id': match.candidate_id,
                    'issue': 'candidate_not_found'
                })

        if orphaned_matches:
            print(f"❌ Найдено {len(orphaned_matches)} 'сиротских' результатов матчинга:")
            for match in orphaned_matches:
                print(f"   ID: {match['id']}, Вакансия: {match['vacancy_id']}, Кандидат: {match['candidate_id']}, Проблема: {match['issue']}")
            issues_found.extend(orphaned_matches)
        else:
            print("✅ Все результаты матчинга имеют соответствующие вакансии и кандидатов")

        # 2. Check for orphaned interview sessions
        print("\n2. Проверка сессий собеседований...")
        interview_sessions = db.query(InterviewSession).all()
        orphaned_sessions = []

        for session in interview_sessions:
            vacancy = db.query(Vacancy).filter(Vacancy.id == session.vacancy_id).first()
            user = db.query(User).filter(User.id == session.user_id).first()

            if not vacancy:
                orphaned_sessions.append({
                    'id': session.id,
                    'vacancy_id': session.vacancy_id,
                    'user_id': session.user_id,
                    'issue': 'vacancy_not_found'
                })
            elif not user:
                orphaned_sessions.append({
                    'id': session.id,
                    'vacancy_id': session.vacancy_id,
                    'user_id': session.user_id,
                    'issue': 'user_not_found'
                })

        if orphaned_sessions:
            print(f"❌ Найдено {len(orphaned_sessions)} 'сиротских' сессий собеседований:")
            for session in orphaned_sessions:
                print(f"   ID: {session['id']}, Вакансия: {session['vacancy_id']}, Пользователь: {session['user_id']}, Проблема: {session['issue']}")
            issues_found.extend(orphaned_sessions)
        else:
            print("✅ Все сессии собеседований имеют соответствующие вакансии и пользователей")

        # 3. Check for orphaned referral codes
        print("\n3. Проверка реферальных кодов...")
        referral_codes = db.query(ReferralCode).all()
        orphaned_codes = []

        for code in referral_codes:
            vacancy = db.query(Vacancy).filter(Vacancy.id == code.vacancy_id).first()
            user = db.query(User).filter(User.id == code.user_id).first()

            if not vacancy:
                orphaned_codes.append({
                    'id': code.id,
                    'vacancy_id': code.vacancy_id,
                    'user_id': code.user_id,
                    'issue': 'vacancy_not_found'
                })
            elif not user:
                orphaned_codes.append({
                    'id': code.id,
                    'vacancy_id': code.vacancy_id,
                    'user_id': code.user_id,
                    'issue': 'user_not_found'
                })

        if orphaned_codes:
            print(f"❌ Найдено {len(orphaned_codes)} 'сиротских' реферальных кодов:")
            for code in orphaned_codes:
                print(f"   Код: {code['id']}, Вакансия: {code['vacancy_id']}, Пользователь: {code['user_id']}, Проблема: {code['issue']}")
            issues_found.extend(orphaned_codes)
        else:
            print("✅ Все реферальные коды имеют соответствующие вакансии и пользователей")

        # 4. Check candidates with invalid referral codes
        print("\n4. Проверка кандидатов с реферальными кодами...")
        candidates_with_codes = db.query(Candidate).filter(Candidate.referral_code.isnot(None)).all()
        invalid_codes = []

        for candidate in candidates_with_codes:
            if candidate.referral_code:
                referral = db.query(ReferralCode).filter(ReferralCode.id == candidate.referral_code).first()
                if not referral:
                    invalid_codes.append({
                        'candidate_id': candidate.id,
                        'referral_code': candidate.referral_code,
                        'issue': 'referral_code_not_found'
                    })

        if invalid_codes:
            print(f"❌ Найдено {len(invalid_codes)} кандидатов с недействительными реферальными кодами:")
            for item in invalid_codes:
                print(f"   Кандидат: {item['candidate_id']}, Код: {item['referral_code']}, Проблема: {item['issue']}")
            issues_found.extend(invalid_codes)
        else:
            print("✅ Все реферальные коды кандидатов действительны")

        # 5. Check for orphaned analysis files
        print("\n5. Проверка файлов анализа...")
        orphaned_files = []
        analysis_dir = "uploads/analysis"

        if os.path.exists(analysis_dir):
            for filename in os.listdir(analysis_dir):
                if filename.endswith('.docx'):
                    file_path = os.path.join(analysis_dir, filename)
                    # Try to find matching result for this file
                    match = db.query(MatchingResult).filter(
                        MatchingResult.analysis_file_path == file_path
                    ).first()

                    if not match:
                        orphaned_files.append(file_path)

        if orphaned_files:
            print(f"❌ Найдено {len(orphaned_files)} 'сиротских' файлов анализа:")
            for file_path in orphaned_files:
                print(f"   Файл: {file_path}")
            issues_found.extend([{'file_path': f, 'issue': 'orphaned_analysis_file'} for f in orphaned_files])
        else:
            print("✅ Все файлы анализа имеют соответствующие записи в БД")

        # 6. Summary
        print("\n" + "=" * 60)
        if issues_found:
            print(f"🚨 Найдено {len(issues_found)} проблем с целостностью данных!")
            print("\nРекомендации:")
            print("1. Запустите очистку базы данных")
            print("2. Удалите 'сиротские' файлы")
            print("3. Проверьте логи на наличие ошибок")
        else:
            print("✅ База данных в хорошем состоянии! Проблем не найдено.")

        return issues_found

    except Exception as e:
        print(f"❌ Ошибка при проверке базы данных: {e}")
        return []

    finally:
        db.close()

def cleanup_orphaned_data(issues_found):
    """Clean up orphaned data found during integrity check"""
    if not issues_found:
        print("✅ Нет данных для очистки")
        return

    db = SessionLocal()

    try:
        print("\n🧹 Начинаем очистку данных...")

        # Clean up orphaned matching results
        orphaned_matches = [item for item in issues_found if 'vacancy_id' in item and 'candidate_id' in item]
        for match in orphaned_matches:
            db.query(MatchingResult).filter(MatchingResult.id == match['id']).delete()
            print(f"Удален 'сиротский' результат матчинга: {match['id']}")

        # Clean up orphaned interview sessions
        orphaned_sessions = [item for item in issues_found if 'vacancy_id' in item and 'user_id' in item and 'id' in item]
        for session in orphaned_sessions:
            db.query(InterviewSession).filter(InterviewSession.id == session['id']).delete()
            print(f"Удалена 'сиротская' сессия собеседования: {session['id']}")

        # Clean up orphaned referral codes
        orphaned_codes = [item for item in issues_found if 'vacancy_id' in item and 'user_id' in item and len(item) == 4]
        for code in orphaned_codes:
            db.query(ReferralCode).filter(ReferralCode.id == code['id']).delete()
            print(f"Удален 'сиротский' реферальный код: {code['id']}")

        # Clean up invalid referral codes in candidates
        invalid_codes = [item for item in issues_found if 'candidate_id' in item and 'referral_code' in item]
        for item in invalid_codes:
            candidate = db.query(Candidate).filter(Candidate.id == item['candidate_id']).first()
            if candidate:
                candidate.referral_code = None
                print(f"Очищен недействительный реферальный код у кандидата: {item['candidate_id']}")

        # Clean up orphaned files
        orphaned_files = [item['file_path'] for item in issues_found if 'file_path' in item]
        for file_path in orphaned_files:
            if os.path.exists(file_path):
                try:
                    os.remove(file_path)
                    print(f"Удален 'сиротский' файл: {file_path}")
                except Exception as e:
                    print(f"Ошибка при удалении файла {file_path}: {e}")

        db.commit()
        print("✅ Очистка завершена успешно!")

    except Exception as e:
        db.rollback()
        print(f"❌ Ошибка при очистке: {e}")

    finally:
        db.close()

if __name__ == "__main__":
    issues = check_database_integrity()

    if issues:
        print(f"\nНайдено {len(issues)} проблем. Запускаем автоматическую очистку...")
        cleanup_orphaned_data(issues)
    else:
        print("\nПроверка завершена. Проблем не найдено.")
