#!/usr/bin/env python3
"""
Regenerate welcome video circle using existing audio
"""
import os
import sys
import subprocess
from pathlib import Path

def create_video_circle():
    """Create video circle with existing audio using ffmpeg"""

    video_input = "../videos/main1.mp4"
    audio_input = "../videos/welcome_audio.mp3"
    output_video = "../videos/welcome_circle.mp4"

    # Check if files exist
    video_input_abs = os.path.join(os.path.dirname(__file__), "..", "videos", "main1.mp4")
    audio_input_abs = os.path.join(os.path.dirname(__file__), "..", "videos", "welcome_audio.mp3")

    if not os.path.exists(video_input_abs):
        print(f"❌ Видео файл не найден: {video_input_abs}")
        return None

    if not os.path.exists(audio_input_abs):
        print(f"❌ Аудио файл не найден: {audio_input_abs}")
        return None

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

    print("🎬 Перегенерация видео-кружка с новым main1.mp4...")
    print(f"📹 Входное видео: {video_input}")
    print(f"🎵 Входное аудио: {audio_input} (существующее)")
    print(f"📤 Выходное видео: {output_video}")

    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)

        if result.returncode == 0:
            print("✅ Видео-кружок перегенерирован успешно!")

            # Check file size
            if os.path.exists(output_video.replace("../", "")):
                size = os.path.getsize(output_video.replace("../", "")) / (1024 * 1024)
                print(f"📊 Размер файла: {size:.1f} MB")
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

def main():
    """Main function"""
    print("🔄 Перегенерация приветственного видео-кружка")
    print("=" * 55)
    print("📹 Используем НОВОЕ видео: main1.mp4")
    print("🎵 Используем СУЩЕСТВУЮЩЕЕ аудио: welcome_audio.mp3")
    print("=" * 55)

    # Create video circle
    video_path = create_video_circle()
    if not video_path:
        return

    print("\n" + "=" * 55)
    print("🎉 Видео-кружок успешно перегенерирован!")
    print(f"📍 Расположение: {video_path}")
    print("📱 Готово к использованию в Telegram")
    print("=" * 55)

if __name__ == "__main__":
    main()
