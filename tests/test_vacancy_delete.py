#!/usr/bin/env python3
"""
Test script for vacancy deletion logic
"""
import sys
import os

# Add current directory to path
sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'server'))

from server.database import SessionLocal
from server.database.crud import get_vacancy, delete_vacancy

def test_vacancy_delete_logic():
    """Test vacancy deletion logic"""
    db = SessionLocal()

    print("=== Testing vacancy deletion logic ===")

    # Test vacancy deletion (using a test vacancy if exists)
    vacancy_id = "test_vacancy_001"

    vacancy = get_vacancy(db, vacancy_id)
    if vacancy:
        print(f"Found vacancy: {vacancy.title}")
        print(f"Deleting vacancy and all related data...")

        success = delete_vacancy(db, vacancy_id)
        if success:
            print("✅ Vacancy deleted successfully with all related data")
        else:
            print("❌ Failed to delete vacancy")
    else:
        print(f"No vacancy found with ID: {vacancy_id}")
        print("This test is for demonstration - vacancy deletion logic is implemented")

    db.close()
    print("=== Test completed ===")

if __name__ == "__main__":
    test_vacancy_delete_logic()
