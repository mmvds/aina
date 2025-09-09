import os
import grpc
from typing import Optional, BinaryIO
import yandexcloud
from yandex.cloud.ai.stt.v3 import stt_service_pb2_grpc, stt_pb2


def get_yandex_credentials():
    """Get Yandex Cloud credentials from environment."""
    api_key = os.getenv("YANDEX_CLOUD_API_KEY")
    folder_id = os.getenv("YANDEX_CLOUD_FOLDER_ID")
    use_speechkit = os.getenv("USE_YANDEX_SPEECHKIT", "false").lower() == "true"
    
    return api_key, folder_id, use_speechkit


async def transcribe_audio_yandex(audio_data: bytes, content_type: str = "audio/wav") -> str:
    """
    Transcribe audio using Yandex SpeechKit STT.
    
    Args:
        audio_data: Raw audio bytes
        content_type: MIME type of audio (audio/wav, audio/mp3, etc.)
    
    Returns:
        Transcribed text in Russian
    """
    api_key, folder_id, use_speechkit = get_yandex_credentials()
    
    if not use_speechkit or not api_key or not folder_id:
        return "[Yandex SpeechKit ASR is not configured. Enable USE_YANDEX_SPEECHKIT and set credentials.]"
    
    try:
        # Initialize Yandex Cloud SDK
        sdk = yandexcloud.SDK(token=api_key)
        
        # Create gRPC channel for SpeechKit
        channel = grpc.secure_channel(
            'stt.api.cloud.yandex.net:443',
            grpc.ssl_channel_credentials()
        )
        
        stub = stt_service_pb2_grpc.RecognizerStub(channel)
        
        # Configure recognition settings
        recognition_config = stt_pb2.RecognitionConfig(
            specification=stt_pb2.RecognitionSpec(
                language_code='ru-RU',
                model='general',
                audio_encoding=stt_pb2.RecognitionSpec.AudioEncoding.LINEAR16_PCM,
                sample_rate_hertz=16000,
                audio_channel_count=1
            ),
            folder_id=folder_id
        )
        
        # Create recognition request
        request = stt_pb2.RecognizeRequest(
            config=recognition_config,
            audio=stt_pb2.AudioContent(content=audio_data)
        )
        
        # Add authentication metadata
        metadata = [('authorization', f'Api-Key {api_key}')]
        
        # Perform recognition
        response = stub.Recognize(request, metadata=metadata)
        
        # Extract transcribed text
        if response.results:
            return response.results[0].alternatives[0].text
        else:
            return "[Не удалось распознать речь]"
            
    except Exception as e:
        return f"[Ошибка ASR: {str(e)}]"


def transcribe_audio_stub() -> str:
    """Fallback stub when Yandex SpeechKit is not available."""
    return "[ASR is disabled in this stub. Provide text input instead.]"
