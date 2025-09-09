#!/usr/bin/env python3
"""
Test script for document upload logic
"""
import sys
import os
import asyncio

# Add current directory to path
sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'server'))

from server.database import SessionLocal
from server.database.crud import get_candidate_by_resume_hash, get_candidate_by_telegram_user

def test_document_logic():
    """Test document upload logic"""
    db = SessionLocal()

    print("=== Testing document upload logic ===")

    # Test data
    user_id = 6818220005  # existing Telegram user
    file_hash = 'eacfb17a0d17b5baddb9c65432fb66d2401a762af49babba2ead09e1e2dc5ebf'  # hash of test file

    print(f"User ID: {user_id}")
    print(f"File hash: {file_hash}")

    # 1. Check if user has candidate profile
    candidate = get_candidate_by_telegram_user(db, user_id)
    print(f"1. User has candidate profile: {candidate is not None}")
    if candidate:
        print(f"   Candidate ID: {candidate.id}")
        print(f"   Telegram user ID: {candidate.telegram_user_id}")

    # 2. Check if file hash exists in database
    existing_candidate = get_candidate_by_resume_hash(db, file_hash)
    print(f"2. File hash exists in database: {existing_candidate is not None}")
    if existing_candidate:
        print(f"   Existing candidate ID: {existing_candidate.id}")
        print(f"   Existing candidate telegram_user_id: {existing_candidate.telegram_user_id}")

    # 3. Test the logic flow
    if existing_candidate:
        print("3. File exists - checking if user needs to be linked")
        if existing_candidate.telegram_user_id is None:
            print("   -> User needs to be linked to existing candidate")
        else:
            print(f"   -> User already linked to candidate {existing_candidate.id}")
    else:
        print("3. File doesn't exist - will create new candidate")

    db.close()
    print("=== Test completed ===")

if __name__ == "__main__":
    test_document_logic()
