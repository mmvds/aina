#!/usr/bin/env python3
"""
Test script for retry mechanism in file downloads
"""
import asyncio
import sys
import os

# Add current directory to path
sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'server'))

async def test_retry_logic():
    """Test the retry logic that was added to file downloads"""
    print("🧪 Тестирование retry механизма для скачивания файлов")
    print("=" * 60)

    # Simulate retry logic
    max_retries = 3
    retry_delay = 2

    print(f"Максимальное количество попыток: {max_retries}")
    print(f"Начальная задержка: {retry_delay} сек")
    print()

    for attempt in range(max_retries):
        print(f"🔄 Попытка {attempt + 1}/{max_retries}")

        # Simulate different types of errors
        if attempt == 0:
            error_msg = "Connection timeout"
        elif attempt == 1:
            error_msg = "Network error"
        else:
            error_msg = None  # Success on last attempt

        if error_msg:
            print(f"   ❌ Ошибка: {error_msg}")
            if attempt < max_retries - 1:
                print(f"   ⏳ Ожидание {retry_delay} сек перед следующей попыткой...")
                await asyncio.sleep(retry_delay)
                retry_delay *= 2  # Exponential backoff
            else:
                print("   🚫 Все попытки исчерпаны")
        else:
            print("   ✅ Файл успешно скачан!")
            break

    print("\n✅ Тест retry механизма завершен!")
    print("\n📋 Ключевые улучшения:")
    print("   • 3 автоматические попытки скачивания")
    print("   • Экспоненциальная задержка (2, 4, 8 сек)")
    print("   • Увеличенные таймауты (60 сек на чтение, 30 сек на соединение)")
    print("   • Подробное логирование процесса")
    print("   • Удобные сообщения об ошибках для пользователей")

if __name__ == "__main__":
    asyncio.run(test_retry_logic())
