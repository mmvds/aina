#!/usr/bin/env python3
"""
Test script for voice interview logic
"""
import sys
import os

# Add current directory to path
sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'server'))

from server.database import SessionLocal
from server.database.crud import get_candidate_by_telegram_user, get_matching_results_by_candidate

def test_voice_logic():
    """Test voice interview detection logic"""
    db = SessionLocal()

    # Test with existing data
    user_id = 6818220005  # existing Telegram user
    vacancy_id = "vac_781817c5"  # Ведущий специалист

    print(f"Testing voice interview logic for user {user_id}, vacancy {vacancy_id}")

    # Test database functions
    candidate = get_candidate_by_telegram_user(db, user_id)
    if candidate:
        print(f"Found candidate: {candidate.id}, telegram_user_id: {candidate.telegram_user_id}")
        matching_results = get_matching_results_by_candidate(db, candidate.id)
        print(f"Matching results count: {len(matching_results)}")

        for result in matching_results:
            print(f"Matching: vacancy={result.vacancy_id}, percentage={result.match_percentage}, status={result.status}")
            if result.vacancy_id == vacancy_id and result.match_percentage and result.match_percentage >= 30:
                print(f"  -> Voice interview should be available!")
    else:
        print(f"No candidate found for user_id {user_id}")

        # Check if there are any matchings for this vacancy
        from server.database.crud import get_matching_results_by_vacancy
        vacancy_matchings = get_matching_results_by_vacancy(db, vacancy_id)
        print(f"Matchings for vacancy {vacancy_id}: {len(vacancy_matchings)}")

        for result in vacancy_matchings:
            print(f"Vacancy matching: candidate={result.candidate_id}, percentage={result.match_percentage}, status={result.status}")

    db.close()

if __name__ == "__main__":
    test_voice_logic()
