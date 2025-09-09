#!/usr/bin/env python3
"""
Test script for referral code creation
"""
import sys
import os

# Add current directory to path
sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'server'))

from server.database import SessionLocal
from server.database.crud import create_referral_code
from datetime import datetime, timedelta

def test_referral_creation():
    """Test referral code creation"""
    db = SessionLocal()

    print("🧪 Тестирование создания реферального кода")
    print("=" * 50)

    try:
        # Test data
        test_code = "TEST1234"
        test_user_id = 123456
        test_vacancy_id = "test_vacancy_123"
        test_expires = datetime.now() + timedelta(days=2)

        print(f"📝 Создаем реферальный код:")
        print(f"   Код: {test_code}")
        print(f"   Пользователь: {test_user_id}")
        print(f"   Вакансия: {test_vacancy_id}")
        print(f"   Истекает: {test_expires}")

        # Create referral code
        referral = create_referral_code(db, test_code, test_user_id, test_vacancy_id, test_expires)

        if referral:
            print(f"\n✅ Реферальный код успешно создан!")
            print(f"   ID: {referral.id}")
            print(f"   Пользователь: {referral.user_id}")
            print(f"   Вакансия: {referral.vacancy_id}")
            print(f"   Использован: {referral.used}")
            print(f"   Истекает: {referral.expires_at}")

            # Verify it's in database
            from server.database.models import ReferralCode
            saved_referral = db.query(ReferralCode).filter(ReferralCode.id == test_code).first()
            if saved_referral:
                print(f"\n✅ Код найден в базе данных!")
                print(f"   Сохраненный ID: {saved_referral.id}")
            else:
                print(f"\n❌ Код НЕ найден в базе данных после создания!")
        else:
            print(f"\n❌ create_referral_code вернул None")

        # Check all referral codes in database
        all_referrals = db.query(ReferralCode).all()
        print(f"\n📊 Всего реферальных кодов в базе: {len(all_referrals)}")

        for ref in all_referrals:
            print(f"   - {ref.id} (вакансия: {ref.vacancy_id}, пользователь: {ref.user_id}, использован: {ref.used})")

    except Exception as e:
        print(f"❌ Ошибка при тестировании: {e}")
        import traceback
        traceback.print_exc()

    finally:
        db.close()

if __name__ == "__main__":
    test_referral_creation()
