"""
Report generation service for voice interviews
Creates DOCX reports and transcripts for HR review
"""
import os
import logging
from datetime import datetime
from typing import Dict, List, Optional
from pathlib import Path

logger = logging.getLogger(__name__)


class InterviewReportGenerator:
    """Service for generating interview reports and transcripts"""

    def __init__(self):
        """Initialize report generator"""
        self.reports_dir = Path("reports")
        self.transcripts_dir = Path("transcripts")
        self.reports_dir.mkdir(exist_ok=True)
        self.transcripts_dir.mkdir(exist_ok=True)

    async def generate_interview_report(self, session_data: Dict) -> Optional[str]:
        """
        Generate comprehensive interview report in DOCX format

        Args:
            session_data: Dictionary containing session information

        Returns:
            Path to generated report file or None on error
        """
        try:
            from docx import Document
            from docx.shared import Inches, Pt
            from docx.enum.text import WD_PARAGRAPH_ALIGNMENT

            # Extract data
            candidate_info = session_data.get("candidate", {})
            vacancy_info = session_data.get("vacancy", {})
            analysis_result = session_data.get("analysis", {})
            conversation_history = session_data.get("conversation_history", [])

            # Create document
            doc = Document()
            doc.add_heading('Отчет о голосовом собеседовании', 0)

            # Basic information section
            doc.add_heading('Основная информация', level=1)

            info_table = doc.add_table(rows=4, cols=2)
            info_table.style = 'Table Grid'

            # Fill basic info
            cells = info_table.rows[0].cells
            cells[0].text = 'Кандидат:'
            cells[1].text = candidate_info.get("full_name", "Не указано")

            cells = info_table.rows[1].cells
            cells[0].text = 'Вакансия:'
            cells[1].text = vacancy_info.get("title", "Не указано")

            cells = info_table.rows[2].cells
            cells[0].text = 'Дата собеседования:'
            cells[1].text = datetime.now().strftime("%d.%m.%Y %H:%M")

            cells = info_table.rows[3].cells
            cells[0].text = 'Общая оценка:'
            cells[1].text = f"{analysis_result.get('overall_score', 0)}/100"

            # Analysis section
            doc.add_heading('Анализ компетенций', level=1)

            # Technical skills
            if analysis_result.get("key_skills"):
                doc.add_heading('Ключевые навыки кандидата', level=2)
                for skill in analysis_result["key_skills"]:
                    doc.add_paragraph(f"• {skill}", style='List Bullet')

            # Strengths and weaknesses
            if analysis_result.get("strengths"):
                doc.add_heading('Сильные стороны', level=2)
                for strength in analysis_result["strengths"]:
                    doc.add_paragraph(f"✓ {strength}", style='List Bullet')

            if analysis_result.get("gaps"):
                doc.add_heading('Области для развития', level=2)
                for gap in analysis_result["gaps"]:
                    doc.add_paragraph(f"⚠ {gap}", style='List Bullet')

            # Recommendation
            doc.add_heading('Рекомендация', level=1)
            recommendation = analysis_result.get("recommendation", "review")

            if recommendation == "hire":
                rec_text = "Рекомендуется принять кандидата на позицию"
                rec_color = "green"
            elif recommendation == "reject":
                rec_text = "Не рекомендуется принимать кандидата"
                rec_color = "red"
            else:
                rec_text = "Требуется дополнительное рассмотрение"
                rec_color = "yellow"

            p = doc.add_paragraph()
            p.add_run(rec_text).bold = True

            # Feedback for candidate
            if analysis_result.get("feedback"):
                doc.add_heading('Обратная связь кандидату', level=1)
                doc.add_paragraph(analysis_result["feedback"])

            # Save report
            report_filename = f"interview_report_{candidate_info.get('id', 'unknown')}_{int(datetime.now().timestamp())}.docx"
            report_path = self.reports_dir / report_filename

            doc.save(str(report_path))
            logger.info(f"Interview report generated: {report_path}")

            return str(report_path)

        except ImportError:
            logger.error("python-docx not installed, cannot generate DOCX reports")
            return None
        except Exception as e:
            logger.error(f"Error generating interview report: {e}")
            return None

    async def generate_transcript(self, session_data: Dict) -> Optional[str]:
        """
        Generate conversation transcript in DOCX format

        Args:
            session_data: Dictionary containing session information

        Returns:
            Path to generated transcript file or None on error
        """
        try:
            from docx import Document
            from docx.shared import Inches, Pt

            # Extract data
            candidate_info = session_data.get("candidate", {})
            vacancy_info = session_data.get("vacancy", {})
            conversation_history = session_data.get("conversation_history", [])

            # Create document
            doc = Document()
            doc.add_heading('Транскрибация голосового собеседования', 0)

            # Basic information
            doc.add_heading('Информация о собеседовании', level=1)

            info_table = doc.add_table(rows=3, cols=2)
            info_table.style = 'Table Grid'

            cells = info_table.rows[0].cells
            cells[0].text = 'Кандидат:'
            cells[1].text = candidate_info.get("full_name", "Не указано")

            cells = info_table.rows[1].cells
            cells[0].text = 'Вакансия:'
            cells[1].text = vacancy_info.get("title", "Не указано")

            cells = info_table.rows[2].cells
            cells[0].text = 'Дата:'
            cells[1].text = datetime.now().strftime("%d.%m.%Y %H:%M")

            # Transcript section
            doc.add_heading('Транскрибация беседы', level=1)

            question_count = 1
            for i, msg in enumerate(conversation_history):
                msg_type = msg.get("message_type", "")
                content = msg.get("content", "")
                timestamp = msg.get("created_at", "")

                if msg_type == "bot_question":
                    doc.add_heading(f'Вопрос {question_count}', level=2)
                    doc.add_paragraph(content)
                    question_count += 1

                elif msg_type in ["candidate_voice", "candidate_text"]:
                    doc.add_heading('Ответ кандидата', level=3)
                    doc.add_paragraph(content)

                    # Add sentiment if available
                    sentiment = msg.get("sentiment")
                    if sentiment:
                        doc.add_paragraph(f'Эмоциональная окраска: {sentiment}', style='Intense Quote')

            # Save transcript
            transcript_filename = f"interview_transcript_{candidate_info.get('id', 'unknown')}_{int(datetime.now().timestamp())}.docx"
            transcript_path = self.transcripts_dir / transcript_filename

            doc.save(str(transcript_path))
            logger.info(f"Interview transcript generated: {transcript_path}")

            return str(transcript_path)

        except ImportError:
            logger.error("python-docx not installed, cannot generate DOCX transcripts")
            return None
        except Exception as e:
            logger.error(f"Error generating transcript: {e}")
            return None

    def cleanup_old_files(self, older_than_days: int = 30) -> None:
        """Clean up old report and transcript files"""
        try:
            import time
            current_time = time.time()
            cutoff_time = current_time - (older_than_days * 24 * 60 * 60)

            # Clean reports
            for file_path in self.reports_dir.glob("*.docx"):
                if file_path.stat().st_mtime < cutoff_time:
                    file_path.unlink()
                    logger.info(f"Cleaned old report: {file_path}")

            # Clean transcripts
            for file_path in self.transcripts_dir.glob("*.docx"):
                if file_path.stat().st_mtime < cutoff_time:
                    file_path.unlink()
                    logger.info(f"Cleaned old transcript: {file_path}")

        except Exception as e:
            logger.error(f"Error cleaning up old files: {e}")

    def get_report_list(self, candidate_id: Optional[str] = None) -> List[Dict]:
        """Get list of available reports"""
        reports = []

        try:
            for file_path in self.reports_dir.glob("*.docx"):
                if candidate_id and candidate_id not in file_path.name:
                    continue

                reports.append({
                    "filename": file_path.name,
                    "path": str(file_path),
                    "size": file_path.stat().st_size,
                    "created": datetime.fromtimestamp(file_path.stat().st_mtime).isoformat()
                })

        except Exception as e:
            logger.error(f"Error getting report list: {e}")

        return sorted(reports, key=lambda x: x["created"], reverse=True)

    def get_transcript_list(self, candidate_id: Optional[str] = None) -> List[Dict]:
        """Get list of available transcripts"""
        transcripts = []

        try:
            for file_path in self.transcripts_dir.glob("*.docx"):
                if candidate_id and candidate_id not in file_path.name:
                    continue

                transcripts.append({
                    "filename": file_path.name,
                    "path": str(file_path),
                    "size": file_path.stat().st_size,
                    "created": datetime.fromtimestamp(file_path.stat().st_mtime).isoformat()
                })

        except Exception as e:
            logger.error(f"Error getting transcript list: {e}")

        return sorted(transcripts, key=lambda x: x["created"], reverse=True)


# Global instance
report_generator = InterviewReportGenerator()
