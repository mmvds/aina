"""
Voice Interview Service - Main service for managing voice interviews
Coordinates all components: STT, TTS, question generation, analysis, and moderation
"""
import asyncio
import logging
import os
from datetime import datetime
from typing import Dict, List, Optional, Tuple, Any
from pathlib import Path

from ...database.crud import (
    create_voice_interview_session, get_voice_interview_session,
    get_active_voice_session_by_candidate, update_voice_session_status,
    update_voice_session_scores, create_voice_message, get_voice_messages_by_session,
    create_interview_analysis, create_interview_report,
    increment_profanity_warnings, update_session_duration
)
from .yandex_speechkit import speechkit_service
from .question_generator import create_question_generator
from .report_generator import report_generator

logger = logging.getLogger(__name__)


class VoiceInterviewService:
    """Main service for managing voice interviews"""

    def __init__(self, db_session, llm_service):
        """Initialize voice interview service"""
        self.db = db_session
        self.llm_service = llm_service
        self.question_generator = create_question_generator(llm_service)

        # Create temp directory for audio files
        self.temp_dir = Path("temp_audio")
        self.temp_dir.mkdir(exist_ok=True)

    async def start_interview(self, candidate_id: str, vacancy_id: str,
                            matching_result_id: str) -> Optional[str]:
        """
        Start a new voice interview session

        Args:
            candidate_id: Candidate ID
            vacancy_id: Vacancy ID
            matching_result_id: Matching result ID

        Returns:
            Session ID if successful, None otherwise
        """
        try:
            # Create new session
            session = create_voice_interview_session(
                self.db, candidate_id, vacancy_id, matching_result_id
            )

            logger.info(f"Started voice interview session: {session.id}")
            return session.id

        except Exception as e:
            logger.error(f"Error starting voice interview: {e}")
            return None

    async def process_voice_message(self, session_id: str, telegram_user_id: int,
                                  voice_file_path: str, duration: float = None) -> Dict:
        """
        Process voice message from candidate

        Args:
            session_id: Voice interview session ID
            telegram_user_id: Telegram user ID
            voice_file_path: Path to voice file
            duration: Voice message duration in seconds

        Returns:
            Response dictionary with status and data
        """
        try:
            # Get session
            session = get_voice_interview_session(self.db, session_id)
            if not session:
                return {"status": "error", "message": "Session not found"}

            # Check if session is active or paused
            if session.status not in ["active", "paused"]:
                return {"status": "error", "message": "Session is not active"}

            # If session was paused, resume it
            if session.status == "paused":
                update_voice_session_status(self.db, session_id, "active")

            # Check if candidate name is known (before transcription to avoid unnecessary work)
            from ...database.models import Candidate
            candidate = self.db.query(Candidate).filter(Candidate.id == session.candidate_id).first()
            if not candidate:
                return {"status": "error", "message": "Candidate not found"}
            if not candidate.full_name:
                # Convert speech to text first to get the name
                transcription, confidence = await speechkit_service.speech_to_text(voice_file_path)

                if transcription and len(transcription.strip()) > 1:
                    # Save the name
                    from ..database.crud import update_candidate_info
                    update_candidate_info(self.db, candidate.id, full_name=transcription.strip())

                    # Send confirmation and continue with interview
                    confirmation_text = f"Спасибо, {transcription.strip()}! Теперь продолжим собеседование."
                    return {
                        "status": "info",
                        "message": confirmation_text,
                        "session_id": session_id,
                        "continue_interview": True
                    }
                else:
                    # Ask for name again
                    return {
                        "status": "info",
                        "message": "Я не расслышала ваше имя. Пожалуйста, произнесите его четче или напишите текстом.",
                        "ask_name_again": True
                    }

            # Convert speech to text
            transcription, confidence = await speechkit_service.speech_to_text(voice_file_path)

            if not transcription:
                return {"status": "error", "message": "Could not transcribe audio"}

            # Save voice message to database
            voice_message = create_voice_message(
                self.db, session_id, "candidate_voice",
                content=transcription,
                audio_file_path=voice_file_path,
                duration_seconds=duration,
                confidence_score=confidence
            )

            # Check for profanity
            has_profanity = speechkit_service.detect_profanity(transcription)
            if has_profanity:
                profanity_count = increment_profanity_warnings(self.db, session_id)
                if profanity_count >= 2:
                    # Terminate interview for repeated profanity
                    update_voice_session_status(
                        self.db, session_id, "terminated",
                        "Interview terminated due to inappropriate language"
                    )
                    return {
                        "status": "terminated",
                        "message": "Собеседование завершено из-за нецензурной лексики",
                        "reason": "inappropriate_language"
                    }

                # Send warning
                warning_text = "Пожалуйста, следите за речью. Это первое предупреждение."
                warning_video_path = await speechkit_service.create_video_response(warning_text)

                return {
                    "status": "warning",
                    "message": warning_text,
                    "video_path": warning_video_path,
                    "profanity_warning": True
                }

            # Analyze sentiment
            sentiment = speechkit_service.analyze_sentiment(transcription)
            voice_message.sentiment = sentiment
            self.db.commit()

            # Generate next question based on conversation history
            session_data = await self._build_session_data(session_id)
            question_text, question_type = await self.question_generator.generate_next_question(session_data)

            # Special handling for name collection - don't save as regular question
            if question_type == "name_collection":
                return {
                    "status": "success",
                    "question": question_text,
                    "question_type": question_type,
                    "video_path": await speechkit_service.create_video_response(question_text)
                }

            if not question_text:
                # Interview is complete
                await self._complete_interview(session_id)
                completion_message = "Спасибо за участие в собеседовании! Результаты будут отправлены вам позже."
                completion_video_path = await speechkit_service.create_video_response(completion_message)

                return {
                    "status": "completed",
                    "message": completion_message,
                    "video_path": completion_video_path,
                    "interview_complete": True
                }

            # Save bot question to database
            create_voice_message(
                self.db, session_id, "bot_question",
                content=question_text
            )

            # Generate video response with question
            question_video_path = await speechkit_service.create_video_response(question_text)

            # Update session progress
            session.current_question += 1
            session.total_questions = max(session.total_questions, session.current_question)
            self.db.commit()

            return {
                "status": "success",
                "question": question_text,
                "question_type": question_type,
                "video_path": question_video_path,
                "confidence": confidence,
                "sentiment": sentiment
            }

        except Exception as e:
            logger.error(f"Error processing voice message: {e}")
            return {"status": "error", "message": "Internal error processing voice message"}

    async def process_text_message(self, session_id: str, telegram_user_id: int,
                                 text: str) -> Dict:
        """
        Process text message from candidate

        Args:
            session_id: Voice interview session ID
            telegram_user_id: Telegram user ID
            text: Text message content

        Returns:
            Response dictionary with status and data
        """
        try:
            # Get session
            session = get_voice_interview_session(self.db, session_id)
            if not session:
                return {"status": "error", "message": "Session not found"}

            # Check if session is active or paused
            if session.status not in ["active", "paused"]:
                return {"status": "error", "message": "Session is not active"}

            # If session was paused, resume it
            if session.status == "paused":
                update_voice_session_status(self.db, session_id, "active")

            # Check if candidate name is known
            from ...database.models import Candidate
            candidate = self.db.query(Candidate).filter(Candidate.id == session.candidate_id).first()
            if not candidate:
                return {"status": "error", "message": "Candidate not found"}
            if not candidate.full_name:
                # This is likely the answer to "Как вас зовут?"
                if len(text.strip()) > 1:  # Basic validation
                    # Save the name
                    from ..database.crud import update_candidate_info
                    update_candidate_info(self.db, candidate.id, full_name=text.strip())

                    # Send confirmation and continue with interview
                    confirmation_text = f"Спасибо, {text.strip()}! Теперь продолжим собеседование."
                    return {
                        "status": "info",
                        "message": confirmation_text,
                        "session_id": session_id,
                        "continue_interview": True
                    }
                else:
                    # Ask for name again
                    return {
                        "status": "info",
                        "message": "Пожалуйста, укажите ваше полное имя.",
                        "ask_name_again": True
                    }

            # Check for profanity in text
            has_profanity = speechkit_service.detect_profanity(text)
            if has_profanity:
                profanity_count = increment_profanity_warnings(self.db, session_id)
                if profanity_count >= 2:
                    # Terminate interview for repeated profanity
                    update_voice_session_status(
                        self.db, session_id, "terminated",
                        "Interview terminated due to inappropriate language"
                    )
                    return {
                        "status": "terminated",
                        "message": "Собеседование завершено из-за нецензурной лексики",
                        "reason": "inappropriate_language"
                    }

                # Send warning
                warning_text = "Пожалуйста, следите за речью. Это первое предупреждение."
                return {
                    "status": "warning",
                    "message": warning_text,
                    "profanity_warning": True
                }

            # Save text message to database
            text_message = create_voice_message(
                self.db, session_id, "candidate_text",
                content=text
            )

            # Analyze sentiment
            sentiment = speechkit_service.analyze_sentiment(text)
            text_message.sentiment = sentiment
            self.db.commit()

            # Generate next question based on conversation history
            session_data = await self._build_session_data(session_id)
            question_text, question_type = await self.question_generator.generate_next_question(session_data)

            # Special handling for name collection - don't save as regular question
            if question_type == "name_collection":
                return {
                    "status": "success",
                    "question": question_text,
                    "question_type": question_type,
                    "video_path": await speechkit_service.create_video_response(question_text)
                }

            if not question_text:
                # Interview is complete
                await self._complete_interview(session_id)
                completion_message = "Спасибо за участие в собеседовании! Результаты будут отправлены вам позже."
                completion_video_path = await speechkit_service.create_video_response(completion_message)

                return {
                    "status": "completed",
                    "message": completion_message,
                    "video_path": completion_video_path,
                    "interview_complete": True
                }

            # Save bot question to database
            create_voice_message(
                self.db, session_id, "bot_question",
                content=question_text
            )

            # Generate video response with question
            question_video_path = await speechkit_service.create_video_response(question_text)

            # Update session progress
            session.current_question += 1
            session.total_questions = max(session.total_questions, session.current_question)
            self.db.commit()

            return {
                "status": "success",
                "question": question_text,
                "question_type": question_type,
                "video_path": question_video_path,
                "sentiment": sentiment
            }

        except Exception as e:
            logger.error(f"Error processing text message: {e}")
            return {"status": "error", "message": "Internal error processing text message"}

    async def _complete_interview(self, session_id: str) -> None:
        """Complete interview and generate final analysis"""
        try:
            # Update session status
            update_voice_session_status(self.db, session_id, "completed")

            # Generate final analysis
            session_data = await self._build_session_data(session_id)
            analysis_result = await self.question_generator.generate_interview_summary(session_data)

            # Update session with final scores
            update_voice_session_scores(
                self.db, session_id,
                match_percentage=analysis_result.get("overall_score"),
                overall_recommendation=analysis_result.get("recommendation")
            )

            # Create interview analysis records
            await self._save_analysis_results(session_id, analysis_result)

            # Generate and save interview report
            report_data = await self._build_session_data(session_id)
            report_data["analysis"] = analysis_result

            report_path = await report_generator.generate_interview_report(report_data)
            transcript_path = await report_generator.generate_transcript(report_data)

            # Update report record with file paths
            if report_path:
                update_interview_report_files(
                    self.db, session.reports[0].id if session.reports else None,
                    report_file_path=report_path,
                    transcript_file_path=transcript_path,
                    status="completed"
                )

            logger.info(f"Interview {session_id} completed with analysis and reports")

        except Exception as e:
            logger.error(f"Error completing interview {session_id}: {e}")

    async def _build_session_data(self, session_id: str) -> Dict:
        """Build session data for question generation"""
        session = get_voice_interview_session(self.db, session_id)
        messages = get_voice_messages_by_session(self.db, session_id)

        # Convert messages to conversation history format
        conversation_history = []
        for msg in messages:
            conversation_history.append({
                "message_type": msg.message_type,
                "content": msg.content,
                "created_at": msg.created_at.isoformat() if msg.created_at else None
            })

        return {
            "candidate": {
                "id": session.candidate.id,
                "resume_text": session.candidate.resume_text or "",
                "full_name": session.candidate.full_name
            },
            "vacancy": {
                "id": session.vacancy.id,
                "title": session.vacancy.title,
                "description": session.vacancy.description,
                "requirements": session.vacancy.requirements
            },
            "conversation_history": conversation_history,
            "current_question": session.current_question
        }

    async def _save_analysis_results(self, session_id: str, analysis_result: Dict) -> None:
        """Save detailed analysis results to database"""
        try:
            # Create analysis records for different aspects
            aspects = ["technical_skills", "experience", "communication", "overall"]

            for aspect in aspects:
                analysis_text = f"Analysis for {aspect}"
                score = analysis_result.get("overall_score", 50)  # Default score

                create_interview_analysis(
                    self.db, session_id, aspect,
                    analysis_text=analysis_text,
                    score=score,
                    weight=1.0
                )

        except Exception as e:
            logger.error(f"Error saving analysis results: {e}")

    def get_session_status(self, session_id: str) -> Optional[Dict]:
        """Get current session status"""
        session = get_voice_interview_session(self.db, session_id)
        if not session:
            return None

        return {
            "session_id": session.id,
            "status": session.status,
            "current_question": session.current_question,
            "total_questions": session.total_questions,
            "match_percentage": session.match_percentage,
            "recommendation": session.overall_recommendation,
            "profanity_warnings": session.profanity_warnings,
            "terminated_reason": session.terminated_reason
        }

    def get_candidate_active_session(self, candidate_id: str) -> Optional[str]:
        """Get active session ID for candidate"""
        session = get_active_voice_session_by_candidate(self.db, candidate_id)
        return session.id if session else None

    async def generate_interview_report(self, session_id: str) -> Optional[Dict]:
        """Generate comprehensive interview report"""
        try:
            session_data = await self._build_session_data(session_id)
            analysis_result = await self.question_generator.generate_interview_summary(session_data)

            # Build detailed report
            report = {
                "session_id": session_id,
                "candidate_name": session_data["candidate"]["full_name"],
                "vacancy_title": session_data["vacancy"]["title"],
                "overall_score": analysis_result.get("overall_score", 0),
                "recommendation": analysis_result.get("recommendation", "review"),
                "strengths": analysis_result.get("strengths", []),
                "gaps": analysis_result.get("gaps", []),
                "key_skills": analysis_result.get("key_skills", []),
                "feedback": analysis_result.get("feedback", ""),
                "conversation_summary": self._summarize_conversation(session_data["conversation_history"])
            }

            return report

        except Exception as e:
            logger.error(f"Error generating interview report: {e}")
            return None

    def get_candidate_reports(self, candidate_id: str) -> Dict:
        """Get all reports and transcripts for a candidate"""
        return {
            "reports": report_generator.get_report_list(candidate_id),
            "transcripts": report_generator.get_transcript_list(candidate_id)
        }

    def get_session_report_files(self, session_id: str) -> Optional[Dict]:
        """Get report and transcript file paths for a specific session"""
        try:
            # Get session
            session = get_voice_interview_session(self.db, session_id)
            if not session or not session.reports:
                return None

            report_record = session.reports[0]
            return {
                "report_path": report_record.report_file_path,
                "transcript_path": report_record.transcript_file_path,
                "report_file_id": report_record.report_file_id,
                "transcript_file_id": report_record.transcript_file_id
            }

        except Exception as e:
            logger.error(f"Error getting session report files: {e}")
            return None

    def _summarize_conversation(self, conversation_history: List[Dict]) -> str:
        """Create a summary of the conversation"""
        if not conversation_history:
            return "Нет данных о разговоре"

        # Count different types of messages
        bot_questions = sum(1 for msg in conversation_history if msg["message_type"] == "bot_question")
        candidate_responses = sum(1 for msg in conversation_history
                                if msg["message_type"] in ["candidate_voice", "candidate_text"])

        return f"Всего вопросов: {bot_questions}, ответов кандидата: {candidate_responses}"

    def cleanup_temp_files(self, older_than_hours: int = 24) -> None:
        """Clean up temporary audio/video files"""
        try:
            import time
            current_time = time.time()

            for file_path in self.temp_dir.glob("*"):
                if file_path.is_file():
                    # Check if file is older than specified hours
                    file_age_hours = (current_time - file_path.stat().st_mtime) / 3600
                    if file_age_hours > older_than_hours:
                        file_path.unlink()
                        logger.info(f"Cleaned up temp file: {file_path}")

        except Exception as e:
            logger.error(f"Error cleaning up temp files: {e}")


def create_voice_interview_service(db_session, llm_service):
    """Factory function to create voice interview service"""
    return VoiceInterviewService(db_session, llm_service)
