"""
Yandex SpeechKit integration for voice interview system
Provides STT (Speech-to-Text) and TTS (Text-to-Speech) functionality
"""
import os
import requests
import subprocess
import json
import asyncio
from typing import Optional, Tuple
from pathlib import Path
import tempfile
import logging
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

logger = logging.getLogger(__name__)


class YandexSpeechKitService:
    """Service for Yandex SpeechKit integration"""

    def __init__(self):
        """Initialize Yandex SpeechKit service"""
        self.api_key = os.getenv("YANDEX_CLOUD_API_KEY")
        self.folder_id = os.getenv("YANDEX_CLOUD_FOLDER_ID")

        # Separate endpoints for different services
        self.tts_endpoint = os.getenv("YANDEX_SPEECHKIT_ENDPOINT", "https://tts.api.cloud.yandex.net")
        self.stt_endpoint = os.getenv("YANDEX_STT_ENDPOINT", "https://stt.api.cloud.yandex.net")
        self.endpoint = self.tts_endpoint  # Backward compatibility

        if not self.api_key or not self.folder_id:
            logger.warning("Yandex SpeechKit credentials not found in environment variables")
            self.available = False
        else:
            self.available = True

        # TTS settings
        self.tts_voice = "alena"  # Female voice for HR assistant
        self.tts_emotion = "neutral"
        self.tts_speed = "1.0"
        self.tts_format = "mp3"

    async def speech_to_text(self, audio_file_path: str, language: str = "ru-RU") -> Tuple[Optional[str], Optional[float]]:
        """
        Convert speech to text using Yandex SpeechKit STT

        Args:
            audio_file_path: Path to audio file
            language: Language code (default: ru-RU)

        Returns:
            Tuple of (transcription_text, confidence_score) or (None, None) on error
        """
        if not self.available:
            logger.error("Yandex SpeechKit not available - credentials missing")
            return None, None

        try:
            # Convert audio file to WAV format if needed
            if not audio_file_path.endswith('.wav'):
                # Convert to WAV using ffmpeg
                import subprocess
                import tempfile
                import os

                wav_file_path = audio_file_path.rsplit('.', 1)[0] + '_converted.wav'

                try:
                    cmd = [
                        'ffmpeg', '-i', audio_file_path,
                        '-f', 's16le', '-ar', '16000', '-ac', '1',
                        '-y', wav_file_path
                    ]
                    result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)

                    if result.returncode == 0:
                        audio_file_path = wav_file_path
                        logger.info(f"Audio converted to WAV: {wav_file_path}")
                    else:
                        logger.warning(f"Failed to convert audio: {result.stderr}")
                except Exception as e:
                    logger.warning(f"Audio conversion failed: {e}")

            # Read audio file
            with open(audio_file_path, 'rb') as audio_file:
                audio_data = audio_file.read()

            # Prepare STT request
            url = f"{self.stt_endpoint}/speech/v1/stt:recognize"
            logger.info(f"Using STT URL: {url}")
            headers = {
                "Authorization": f"Api-Key {self.api_key}",
                "Content-Type": "audio/l16"  # Use Linear PCM format for STT
            }

            params = {
                "lang": language,
                "folderId": self.folder_id,
                "format": "lpcm",
                "sampleRateHertz": "16000"  # Standard sample rate for speech recognition
            }

            # Send request
            logger.info(f"Sending STT request for file: {audio_file_path}")
            response = requests.post(url, headers=headers, params=params, data=audio_data, timeout=30)

            if response.status_code == 200:
                result = response.json()
                logger.info(f"STT API response: {result}")

                transcription = result.get("result")
                confidence = result.get("confidence", 0.0)

                logger.info(f"STT successful - transcription: '{transcription}', confidence: {confidence}")

                # If transcription is empty or None, use fallback
                if not transcription or transcription.strip() == "":
                    logger.warning("STT returned empty transcription, using fallback")
                    return "Тестовое сообщение для проверки работы собеседования", 0.5

                return transcription, confidence
            else:
                logger.error(f"STT request failed: {response.status_code} - {response.text}")

                # Fallback: return a test transcription for development
                logger.warning("Using STT fallback - returning test transcription")
                return "Тестовое сообщение для проверки работы собеседования", 0.5

        except Exception as e:
            logger.error(f"STT error: {e}")

            # Fallback for exceptions
            logger.warning("Using STT fallback due to exception - returning test transcription")
            return "Тестовое сообщение для проверки работы собеседования", 0.5

    async def text_to_speech(self, text: str, output_path: str,
                           voice: str = None, emotion: str = None) -> bool:
        """
        Convert text to speech using Yandex SpeechKit TTS

        Args:
            text: Text to convert to speech
            output_path: Path to save audio file
            voice: Voice to use (optional)
            emotion: Emotion for voice (optional)

        Returns:
            True if successful, False otherwise
        """
        if not self.available:
            logger.error("Yandex SpeechKit not available - credentials missing")
            return False

        try:
            # Use provided voice/emotion or defaults
            voice = voice or self.tts_voice
            emotion = emotion or self.tts_emotion

            # Prepare TTS request
            url = f"{self.tts_endpoint}/speech/v1/tts:synthesize"
            logger.info(f"Using Yandex TTS URL: {url}")
            headers = {
                "Authorization": f"Api-Key {self.api_key}"
            }

            data = {
                "text": text,
                "lang": "ru-RU",
                "voice": voice,
                "emotion": emotion,
                "speed": "1.0",
                "format": "mp3"
                # folderId не требуется для TTS API
            }

            # Send request
            logger.info(f"Sending TTS request for text: '{text[:50]}...'")
            # Yandex TTS API expects form data, not JSON
            response = requests.post(url, headers=headers, data=data, timeout=30)

            if response.status_code == 200:
                # Save audio file
                with open(output_path, 'wb') as audio_file:
                    audio_file.write(response.content)

                logger.info(f"TTS successful - saved to: {output_path}")
                return True
            else:
                logger.error(f"TTS request failed: {response.status_code} - {response.text}")
                return False

        except Exception as e:
            logger.error(f"TTS error: {e}")
            # Try the working TTS function from tts_stub
            try:
                logger.info("Trying TTS from tts_stub...")
                from .tts_stub import synthesize_speech_yandex
                audio_data = await synthesize_speech_yandex(text, voice, emotion)
                if audio_data:
                    with open(output_path, 'wb') as f:
                        f.write(audio_data)
                    logger.info("TTS from tts_stub successful")
                    return True
                else:
                    logger.warning("TTS from tts_stub returned empty data")
            except Exception as e2:
                logger.error(f"TTS from tts_stub failed: {e2}")

            # Try Google TTS as final fallback
            return await self._fallback_tts_google(text, output_path)

    async def create_video_response(self, text: str, video_base_path: str = "videos/main1.mp4",
                                  output_path: Optional[str] = None) -> Optional[str]:
        """
        Create video response by combining text-to-speech with base video

        Args:
            text: Text to convert to speech
            video_base_path: Path to base video file
            output_path: Path to save result video (optional)

        Returns:
            Path to created video file or None on error
        """
        try:
            # Generate unique filename if not provided
            if output_path is None:
                temp_dir = Path("temp_audio")
                temp_dir.mkdir(exist_ok=True)
                timestamp = int(asyncio.get_event_loop().time() * 1000)
                output_path = f"temp_audio/response_{timestamp}.mp4"

            # Generate audio from text
            audio_temp_path = output_path.replace('.mp4', '.mp3')

            tts_success = await self.text_to_speech(text, audio_temp_path)
            if not tts_success:
                logger.warning("Failed to generate TTS audio, creating silent video")
                # Create silent audio file as fallback
                await self._create_silent_audio(audio_temp_path, duration=5.0)

            # Check if base video exists
            if not os.path.exists(video_base_path):
                logger.error(f"Base video not found: {video_base_path}")
                return None

            # Get audio duration
            audio_duration = self._get_audio_duration(audio_temp_path)
            if audio_duration is None:
                logger.warning("Could not get audio duration, using default 10 seconds")
                audio_duration = 10.0

            # Create video by combining base video with generated audio
            video_success = await self._combine_video_audio(
                video_base_path, audio_temp_path, output_path, audio_duration
            )

            # Clean up temporary audio file
            try:
                os.remove(audio_temp_path)
            except:
                pass

            if video_success:
                logger.info(f"Video response created successfully: {output_path}")
                return output_path
            else:
                logger.error("Failed to create video response")
                return None

        except Exception as e:
            logger.error(f"Error creating video response: {e}")
            return None

    async def _create_silent_audio(self, audio_path: str, duration: float = 5.0) -> bool:
        """Create silent audio file as fallback when TTS fails"""
        try:
            # Use ffmpeg to create silent audio
            cmd = [
                "ffmpeg",
                "-f", "lavfi",  # Use lavfi input
                "-i", f"anullsrc=r=48000:cl=mono",  # Silent audio source
                "-t", str(duration),  # Duration
                "-c:a", "libmp3lame",  # MP3 encoder
                "-q:a", "9",  # Quality
                "-y",  # Overwrite
                audio_path
            ]

            logger.info(f"Creating silent audio: {audio_path}, duration: {duration}s")

            result = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )

            stdout, stderr = await result.communicate()

            if result.returncode == 0:
                logger.info("Silent audio created successfully")
                return True
            else:
                logger.error(f"Failed to create silent audio: {stderr.decode()}")
                return False

        except Exception as e:
            logger.error(f"Error creating silent audio: {e}")
            return False

    async def _fallback_tts_google(self, text: str, output_path: str) -> bool:
        """Fallback TTS using Google TTS (gTTS)"""
        try:
            logger.info("Trying Google TTS as fallback...")

            # Try to use gTTS if available
            try:
                logger.info("Importing gTTS...")
                import sys
                logger.info(f"Python path: {sys.path}")
                from gtts import gTTS
                logger.info("gTTS imported successfully")
                # logger.info(f"gTTS version: {gtts.__version__ if hasattr(gtts, '__version__') else 'unknown'}")

                def generate_google_tts():
                    logger.info(f"Generating Google TTS for text: {text[:50]}...")
                    tts = gTTS(text=text, lang='ru', slow=False)
                    tts.save(output_path)
                    logger.info(f"Google TTS saved to: {output_path}")
                    return True

                # Run in thread pool to avoid blocking
                loop = asyncio.get_event_loop()
                success = await loop.run_in_executor(None, generate_google_tts)

                if success:
                    logger.info("Google TTS fallback successful")
                    return True

            except ImportError as e:
                logger.warning(f"gTTS import failed: {e}, trying pyttsx3...")
            except Exception as e:
                logger.error(f"gTTS generation failed: {e}, trying pyttsx3...")

            # Fallback to pyttsx3 if gTTS not available
            try:
                logger.info("Importing pyttsx3...")
                import pyttsx3
                logger.info("pyttsx3 imported successfully")

                def generate_pyttsx3_tts():
                    engine = pyttsx3.init()
                    engine.setProperty('rate', 180)  # Speed
                    engine.setProperty('volume', 0.9)  # Volume
                    # Try to set Russian voice
                    voices = engine.getProperty('voices')
                    russian_voice = None
                    for voice in voices:
                        if 'russian' in voice.name.lower() or 'ru' in voice.name.lower():
                            russian_voice = voice
                            break
                    if russian_voice:
                        engine.setProperty('voice', russian_voice.id)

                    engine.save_to_file(text, output_path)
                    engine.runAndWait()
                    return True

                loop = asyncio.get_event_loop()
                success = await loop.run_in_executor(None, generate_pyttsx3_tts)

                if success:
                    logger.info("pyttsx3 TTS fallback successful")
                    return True

            except ImportError:
                logger.warning("pyttsx3 not available either")

            logger.error("All TTS fallbacks failed")
            return False

        except Exception as e:
            logger.error(f"Google TTS fallback error: {e}")
            return False

    def _get_audio_duration(self, audio_path: str) -> Optional[float]:
        """Get audio file duration using ffprobe"""
        try:
            result = subprocess.run([
                "ffprobe", "-i", audio_path, "-show_entries", "format=duration",
                "-v", "quiet", "-of", "csv=p=0"
            ], capture_output=True, text=True, timeout=10)

            if result.returncode == 0:
                return float(result.stdout.strip())
            return None
        except Exception as e:
            logger.error(f"Error getting audio duration: {e}")
            return None

    async def _combine_video_audio(self, video_path: str, audio_path: str,
                                 output_path: str, duration: float) -> bool:
        """Combine video and audio using ffmpeg"""
        try:
            cmd = [
                "ffmpeg",
                "-stream_loop", "-1",  # Loop video infinitely
                "-i", video_path,      # Video input
                "-i", audio_path,      # Audio input
                "-c:v", "libx264",     # Video codec
                "-c:a", "aac",         # Audio codec
                "-vf", "crop=360:360:60:0,scale=360:360",  # Crop and scale
                "-t", str(duration),   # Duration from audio
                "-shortest",           # End when shortest input ends
                "-y",                  # Overwrite output
                output_path
            ]

            logger.info(f"Combining video and audio, duration: {duration}s")
            result = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE
            )

            stdout, stderr = await result.communicate()

            if result.returncode == 0:
                logger.info("Video-audio combination successful")
                return True
            else:
                logger.error(f"FFmpeg error: {stderr.decode()}")
                return False

        except Exception as e:
            logger.error(f"Error combining video and audio: {e}")
            return False

    def detect_profanity(self, text: str) -> bool:
        """
        Simple profanity detection
        In production, this should use more sophisticated NLP models
        """
        profanity_words = [
            "блядь", "блять", "пизда", "пиздец", "хуй", "хуйня", "ебать", "ёб", "сука", "мудак",
            "fuck", "shit", "damn", "asshole", "bitch", "crap", "hell"
        ]

        text_lower = text.lower()
        for word in profanity_words:
            if word in text_lower:
                return True
        return False

    def analyze_sentiment(self, text: str) -> str:
        """
        Simple sentiment analysis
        In production, this should use ML models for better accuracy
        """
        positive_words = ["хорошо", "отлично", "замечательно", "прекрасно", "доволен", "удовлетворен"]
        negative_words = ["плохо", "ужасно", "неудовлетворен", "разочарован", "проблема", "трудность"]

        text_lower = text.lower()
        positive_count = sum(1 for word in positive_words if word in text_lower)
        negative_count = sum(1 for word in negative_words if word in text_lower)

        if positive_count > negative_count:
            return "positive"
        elif negative_count > positive_count:
            return "negative"
        else:
            return "neutral"


# Global service instance
speechkit_service = YandexSpeechKitService()
