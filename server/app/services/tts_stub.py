import os
import grpc
import base64
from typing import Optional
import yandexcloud
from yandex.cloud.ai.tts.v3 import tts_service_pb2_grpc, tts_pb2


def get_yandex_credentials():
    """Get Yandex Cloud credentials from environment."""
    api_key = os.getenv("YANDEX_CLOUD_API_KEY")
    folder_id = os.getenv("YANDEX_CLOUD_FOLDER_ID")
    use_speechkit = os.getenv("USE_YANDEX_SPEECHKIT", "false").lower() == "true"
    
    return api_key, folder_id, use_speechkit


async def synthesize_speech_yandex(text: str, voice: str = "alena", emotion: str = "neutral") -> bytes:
    """
    Synthesize speech using Yandex SpeechKit TTS.

    Args:
        text: Text to synthesize in Russian
        voice: Voice name (alena, jane, omazh, zahar, ermil)
        emotion: Emotion (neutral, good, evil)

    Returns:
        Audio data as bytes (WAV format)
    """
    api_key, folder_id, use_speechkit = get_yandex_credentials()

    if not use_speechkit or not api_key or not folder_id:
        print("TTS: SpeechKit disabled or credentials missing")
        return b""

    try:
        import requests
        import json

        # Use REST API instead of gRPC for simplicity
        url = "https://tts.api.cloud.yandex.net/speech/v1/tts:synthesize"

        headers = {
            "Authorization": f"Api-Key {api_key}"
        }

        data = {
            "text": text,
            "lang": "ru-RU",
            "voice": voice,
            "emotion": emotion,
            "speed": "1.0",
            "format": "mp3"
        }

        print(f"TTS: Sending request to Yandex SpeechKit...")
        response = requests.post(url, headers=headers, data=data, timeout=30)

        if response.status_code == 200:
            print(f"TTS: Success! Audio size: {len(response.content)} bytes")
            return response.content
        else:
            print(f"TTS Error: HTTP {response.status_code} - {response.text}")
            return b""

    except Exception as e:
        print(f"TTS Error: {str(e)}")
        return b""


def synthesize_speech_stub(text: str) -> str:
    """Fallback stub when Yandex SpeechKit is not available."""
    return text
