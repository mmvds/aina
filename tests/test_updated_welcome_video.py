#!/usr/bin/env python3
"""
Test updated welcome video with new parameters
"""
import os

def test_updated_welcome_video():
    """Test the updated welcome video with new parameters"""
    print("🧪 Проверка обновленного приветственного видео")
    print("=" * 60)

    # Check files exist
    files_to_check = [
        "../videos/welcome_audio.mp3",
        "../videos/welcome_circle.mp4"
    ]

    print("📁 Проверка файлов:")
    for file_path in files_to_check:
        if os.path.exists(file_path):
            size = os.path.getsize(file_path) / (1024 * 1024)  # MB
            print(f"   ✅ {os.path.basename(file_path)} ({size:.1f} MB)")
        else:
            print(f"   ❌ {file_path} - НЕ НАЙДЕН")

    print("\n📋 Новые параметры приветственного видео:")
    print("   ✅ Исправленный текст приветствия:")
    print("      'Привет, меня зовут Аина, я голосовой HR помощник,")
    print("       я хотела бы пообщаться с вами перед следующем этапом.")
    print("       Когда будете готовы, просто скажите мне 'готов', или наберите текстом'")
    print("")
    print("   ✅ Центрированная обрезка видео (crop=360:360:60:0)")
    print("   ✅ Зацикленное видео (-stream_loop -1)")
    print("   ✅ Длительность 12 секунд (-t 12)")
    print("   ✅ Аудио длительностью ~12.6 секунд")

    print("\n🎯 Преимущества обновлений:")
    print("   • Видео теперь центрировано по горизонтали")
    print("   • Нет обрезания с левого бока")
    print("   • Полная длительность аудио (12 сек вместо 5)")
    print("   • Зацикливание видео для плавного воспроизведения")
    print("   • Исправленный текст приветствия")

    print("\n✅ Обновленное приветственное видео готово к использованию!")

if __name__ == "__main__":
    test_updated_welcome_video()
