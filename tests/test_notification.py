#!/usr/bin/env python3
"""
Test script for notification logic
"""
import sys
import os

# Add current directory to path
sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'server'))

from server.database import SessionLocal
from server.database.crud import get_candidate_by_telegram_user

def test_notification_logic():
    """Test notification logic"""
    db = SessionLocal()

    print("=== Testing notification logic ===")

    # Test data
    user_id = 6818220005  # existing Telegram user

    print(f"User ID: {user_id}")

    # Check if user has candidate profile
    candidate = get_candidate_by_telegram_user(db, user_id)
    print(f"User has candidate profile: {candidate is not None}")

    if candidate:
        print(f"Candidate ID: {candidate.id}")
        print(f"Telegram user ID: {candidate.telegram_user_id}")
        print(f"Created by: {candidate.created_by}")

        # Test notification logic
        if candidate.telegram_user_id and candidate.telegram_user_id != 0:
            print("✅ Notification should be sent to user")
        elif candidate.created_by and candidate.created_by != 0:
            print("⚠️ Notification should be sent using created_by field")
        else:
            print("❌ No valid user_id for notification")
    else:
        print("❌ User has no candidate profile")

    db.close()
    print("=== Test completed ===")

if __name__ == "__main__":
    test_notification_logic()
