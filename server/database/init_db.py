#!/usr/bin/env python3
"""
Database initialization script
"""
from . import engine, Base
from .models import User, HRSettings, ReferralCode, InterviewSession, SystemSettings, Vacancy, Candidate, MatchingResult
from .crud import set_system_setting
from sqlalchemy.orm import sessionmaker
import os

def init_database():
    """Create all tables"""
    print("🔧 Creating database tables...")
    Base.metadata.create_all(bind=engine)
    print("✅ Database tables created successfully")

    # Initialize default system settings
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = SessionLocal()

    try:
        # Set default global match threshold if not exists
        if not set_system_setting(db, "global_match_threshold", "30", "Default match threshold for all users"):
            print("⚠️  Global match threshold already exists")
        else:
            print("✅ Default global match threshold set to 30%")

        # Set admin username from environment
        admin_username = os.getenv("ADMIN_USERNAME")
        if admin_username:
            if not set_system_setting(db, "admin_username", admin_username, "Administrator username"):
                print(f"⚠️  Admin username already set to {admin_username}")
            else:
                print(f"✅ Admin username set to {admin_username}")

    finally:
        db.close()

if __name__ == "__main__":
    init_database()
