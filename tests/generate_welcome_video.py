#!/usr/bin/env python3
"""
Generate welcome video message for voice interview using Yandex SpeechKit TTS
"""
import asyncio
import os
import sys
from pathlib import Path

# Add current directory to path
sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'server'))

from server.app.services.tts_stub import synthesize_speech_yandex

async def generate_welcome_audio():
    """Generate welcome audio using Yandex SpeechKit"""

    # Welcome text
    text = ("Привет, меня зовут Аина, я голосовой HR помощник, "
            "я хотела бы пообщаться с вами перед следующем этапом. "
            "Когда будете готовы, просто скажите мне 'готов', или наберите текстом")

    print("🎤 Генерация приветственного аудио...")
    print(f"📝 Текст: {text}")

    # Generate audio with female voice
    audio_data = await synthesize_speech_yandex(
        text=text,
        voice="alena",  # Female voice
        emotion="good"  # Friendly emotion
    )

    if not audio_data:
        print("❌ Не удалось сгенерировать аудио")
        return None

    # Save audio file
    audio_path = "../videos/welcome_audio.mp3"
    with open(audio_path, "wb") as f:
        f.write(audio_data)

    print(f"✅ Аудио сохранено: {audio_path}")
    print(f"📊 Размер файла: {len(audio_data)} байт")

    return audio_path

def create_video_circle():
    """Create video circle with audio using ffmpeg"""

    video_input = "../videos/main1.mp4"
    audio_input = "../videos/welcome_audio.mp3"
    output_video = "../videos/welcome_circle.mp4"

    # Check if files exist (with updated paths)
    video_input_abs = os.path.join(os.path.dirname(__file__), "..", "videos", "main1.mp4")
    audio_input_abs = os.path.join(os.path.dirname(__file__), "..", "videos", "welcome_audio.mp3")

    if not os.path.exists(video_input_abs):
        print(f"❌ Видео файл не найден: {video_input_abs}")
        return None

    if not os.path.exists(audio_input_abs):
        print(f"❌ Аудио файл не найден: {audio_input_abs}")
        return None

    # Use ffmpeg to combine video and audio, and create a circle crop
    # This creates a video suitable for Telegram video notes
    import subprocess

    # Parameters for better centering (480x480 input video)
    crop_x = 60  # Center horizontally: (480-360)/2 = 60
    crop_y = 0   # Keep top alignment

    cmd = [
        "ffmpeg",
        "-stream_loop", "-1",   # Loop video infinitely (before input)
        "-i", video_input,      # Video input
        "-i", audio_input,      # Audio input
        "-c:v", "libx264",      # Video codec
        "-c:a", "aac",          # Audio codec
        "-vf", f"crop=360:360:{crop_x}:{crop_y},scale=360:360",  # Crop center and scale
        "-t", "12",             # Duration matches audio (12 seconds)
        "-shortest",            # End when shortest input ends
        "-y",                   # Overwrite output
        output_video
    ]

    print("🎬 Создание видео-кружка...")
    print(f"📹 Входное видео: {video_input}")
    print(f"🎵 Входное аудио: {audio_input}")
    print(f"📤 Выходное видео: {output_video}")

    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)

        if result.returncode == 0:
            print("✅ Видео-кружок создан успешно!")
            return output_video
        else:
            print("❌ Ошибка при создании видео:")
            print(f"stdout: {result.stdout}")
            print(f"stderr: {result.stderr}")
            return None

    except subprocess.TimeoutExpired:
        print("❌ Таймаут при создании видео")
        return None
    except Exception as e:
        print(f"❌ Ошибка: {e}")
        return None

async def main():
    """Main function"""
    print("🚀 Генерация приветственного видео-кружка для голосового собеседования")
    print("=" * 70)

    # Check if videos directory exists
    videos_dir = Path("videos")
    if not videos_dir.exists():
        print("📁 Создание директории videos...")
        videos_dir.mkdir(exist_ok=True)

    # Generate audio
    audio_path = await generate_welcome_audio()
    if not audio_path:
        return

    # Create video circle
    video_path = create_video_circle()
    if not video_path:
        return

    print("\n" + "=" * 70)
    print("🎉 Приветственное видео-кружок готов!")
    print(f"📍 Расположение: {video_path}")
    print("📱 Можно использовать в Telegram как видео-сообщение")
    print("⏱️ Длительность: 12 секунд (зациклено)")
    print("=" * 70)

if __name__ == "__main__":
    asyncio.run(main())
