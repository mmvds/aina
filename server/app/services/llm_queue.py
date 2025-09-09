#!/usr/bin/env python3
"""
LLM Queue Service for processing resume matching requests
"""
import asyncio
import json
import time
import os
from typing import Dict, List, Any, Optional
from dataclasses import dataclass
from datetime import datetime
import aiohttp
from telegram import Bot
from ...database import SessionLocal
from ...database.crud import (
    update_matching_result, update_candidate_info,
    get_matching_result
)


@dataclass
class LLMRequest:
    """LLM processing request"""
    matching_id: str
    candidate_text: str
    vacancy_text: str
    vacancy_requirements: List[str]
    user_id: int
    vacancy_title: str
    candidate_id: str
    vacancy_id: str
    callback_url: Optional[str] = None


class LLMQueue:
    """Queue for processing LLM requests with rate limiting"""

    def __init__(self):
        self.queue: asyncio.Queue = asyncio.Queue()
        self.processing = False
        self.rate_limit_delay = 1.0  # 1 request per second
        self.bot_token = os.getenv("TELEGRAM_BOT_TOKEN")
        self.processing_timeout = 300  # 5 minutes timeout for processing
        self.retry_attempts = 3  # Maximum retry attempts
        self.active_requests: Dict[str, Dict] = {}  # Track active requests with metadata

    async def _send_completion_notification(self, request: LLMRequest, result: Dict[str, Any]):
        """Send completion notification to user"""
        if not self.bot_token:
            print("Bot token not found, skipping notification")
            return

        if request.user_id == 0:
            print(f"No valid user_id for notification, skipping for request {request.matching_id}")
            return

        try:
            from telegram import InlineKeyboardMarkup, InlineKeyboardButton
            bot = Bot(token=self.bot_token)

            match_percentage = result.get("match_percentage", 0)
            full_name = result.get("full_name", "Неизвестно")

            # Determine if user is HR or candidate
            # Check user role by looking for candidate with this telegram_user_id
            from ...database import SessionLocal
            from ...database.crud import get_candidate_by_telegram_user

            db = SessionLocal()
            try:
                candidate = get_candidate_by_telegram_user(db, request.user_id)
                is_candidate = candidate is not None
            finally:
                db.close()

            if is_candidate:
                message = f"""✅ Анализ резюме завершен!

🎯 Вакансия: {request.vacancy_title}
👤 Кандидат: {full_name}
📊 Процент соответствия: {match_percentage}%

📋 Результаты доступны в списке кандидатов вакансии."""
            else:
                message = f"""✅ Анализ резюме завершен!

🎯 Вакансия: {request.vacancy_title}
👤 Кандидат: {full_name}
📊 Процент соответствия: {match_percentage}%

📋 Результаты доступны в панели HR."""

            # Create inline keyboard based on user role and match percentage
            keyboard_buttons = []

            # Always add button to view vacancy (different callback for HR vs candidate)
            if is_candidate:
                callback_data = f"candidate_vacancy_{request.vacancy_id}"
            else:
                callback_data = f"vacancy_{request.vacancy_id}"

            keyboard_buttons.append([InlineKeyboardButton("💼 Перейти к вакансии", callback_data=callback_data)])

            # Add voice interview button if match percentage is high enough (>= 30%) and user is candidate
            if is_candidate and match_percentage >= 30:
                keyboard_buttons.append([InlineKeyboardButton("🎤 Голосовое собеседование", callback_data=f"start_voice_interview_{request.vacancy_id}")])

            keyboard = InlineKeyboardMarkup(keyboard_buttons)

            await bot.send_message(
                chat_id=request.user_id,
                text=message,
                parse_mode='HTML',
                reply_markup=keyboard
            )

            print(f"Notification sent to user {request.user_id} with vacancy and voice interview buttons")

        except Exception as e:
            print(f"Error sending notification: {e}")

    async def _notify_admin_llm_error(self, request: LLMRequest, error_message: str):
        """Notify admin about LLM processing errors"""
        try:
            # Find admin user ID from environment or database
            admin_username = os.getenv('ADMIN_USERNAME', 'vitek_ru')

            # For now, we'll log the error - in production you'd want to send a message to admin
            print(f"🚨 LLM ERROR ALERT for admin:")
            print(f"   Vacancy: {request.vacancy_title}")
            print(f"   Candidate ID: {request.candidate_id}")
            print(f"   Matching ID: {request.matching_id}")
            print(f"   Error: {error_message}")
            print(f"   Time: {time.strftime('%Y-%m-%d %H:%M:%S')}")

            # TODO: Send actual Telegram message to admin
            # This would require getting admin's Telegram ID from database

        except Exception as e:
            print(f"Error notifying admin: {e}")

    async def add_request(self, request: LLMRequest):
        """Add request to processing queue"""
        await self.queue.put(request)
        print(f"LLM Request {request.matching_id} added to queue. Current queue size: {self.queue.qsize()}")

    def _track_request(self, request: LLMRequest):
        """Track active request with metadata"""
        import time
        self.active_requests[request.matching_id] = {
            'request': request,
            'start_time': time.time(),
            'retry_count': 0
        }

    def _untrack_request(self, matching_id: str):
        """Remove request from tracking"""
        if matching_id in self.active_requests:
            del self.active_requests[matching_id]

    def get_queue_info(self):
        """Get detailed queue information"""
        return {
            'queue_size': self.queue.qsize(),
            'active_requests': len(self.active_requests),
            'processing': self.processing
        }

    def get_request_position(self, matching_id: str):
        """Get position of request in queue (approximate)"""
        # This is approximate since we can't directly access queue internal order
        # We'll use active requests count + queue size to estimate
        if matching_id in self.active_requests:
            return 0  # Currently being processed
        else:
            # Position is the number of active requests + 1 (for the current request) + remaining queue
            return len(self.active_requests) + 1

    async def _check_timeouts(self):
        """Check for timed out requests and retry them"""
        import time
        current_time = time.time()

        timed_out_requests = []
        for matching_id, metadata in self.active_requests.items():
            if current_time - metadata['start_time'] > self.processing_timeout:
                timed_out_requests.append((matching_id, metadata))

        for matching_id, metadata in timed_out_requests:
            request = metadata['request']
            retry_count = metadata['retry_count']

            if retry_count < self.retry_attempts:
                print(f"Request {matching_id} timed out, retrying (attempt {retry_count + 1})")
                metadata['retry_count'] = retry_count + 1
                metadata['start_time'] = current_time

                # Mark as processing again and retry
                db = SessionLocal()
                try:
                    update_matching_result(db, matching_id, status="processing")
                finally:
                    db.close()

                # Re-queue the request
                await self.queue.put(request)
            else:
                print(f"Request {matching_id} failed after {self.retry_attempts} attempts")
                self._untrack_request(matching_id)

                # Mark as failed in database
                db = SessionLocal()
                try:
                    update_matching_result(db, matching_id, status="failed")
                finally:
                    db.close()

    async def recover_pending_requests(self):
        """Recover pending requests on bot restart"""
        from ...database.crud import get_matching_results_by_status, get_vacancy
        import json
        import logging

        logging.info("🔄 Начинаем восстановление незавершенных запросов...")

        db = SessionLocal()
        try:
            # Get all processing requests
            processing_results = get_matching_results_by_status(db, "processing")
            logging.info(f"📊 Найдено {len(processing_results)} запросов в обработке")

            for result in processing_results:
                try:
                    # Get vacancy information
                    vacancy = get_vacancy(db, result.vacancy_id)
                    if not vacancy:
                        logging.warning(f"⚠️ Вакансия {result.vacancy_id} не найдена, пропускаем {result.id}")
                        continue

                    # Parse vacancy requirements
                    vacancy_requirements = []
                    if vacancy.requirements:
                        try:
                            requirements_data = json.loads(vacancy.requirements)
                            vacancy_requirements = requirements_data if isinstance(requirements_data, list) else []
                        except Exception as e:
                            logging.warning(f"⚠️ Ошибка парсинга требований вакансии {vacancy.id}: {e}")
                            vacancy_requirements = []

                    # Create request from database data
                    request = LLMRequest(
                        matching_id=result.id,
                        candidate_text=result.candidate.resume_text or "",
                        vacancy_text=vacancy.description or "",
                        vacancy_requirements=vacancy_requirements,
                        user_id=result.candidate.telegram_user_id or result.candidate.created_by or 0,
                        vacancy_title=vacancy.title or "Восстановленная вакансия",
                        candidate_id=result.candidate_id
                    )

                    # Add to queue for reprocessing
                    await self.queue.put(request)
                    logging.info(f"✅ Восстановлен запрос {result.id} для повторной обработки")

                except Exception as e:
                    logging.error(f"❌ Ошибка восстановления запроса {result.id}: {e}")
                    continue

        except Exception as e:
            logging.error(f"❌ Ошибка восстановления запросов: {e}")
        finally:
            db.close()

        logging.info("🎯 Восстановление завершено")

    async def start_processing(self):
        """Start processing queue"""
        if self.processing:
            return

        self.processing = True

        # Recover pending requests on startup
        await self.recover_pending_requests()

        # Start the processing loop
        asyncio.create_task(self._process_queue())
        print("LLM Queue processing started with recovery")

    async def _process_queue(self):
        """Process requests from queue"""
        import time
        last_timeout_check = time.time()

        while True:
            try:
                # Check for timeouts every 30 seconds
                current_time = time.time()
                if current_time - last_timeout_check > 30:
                    await self._check_timeouts()
                    last_timeout_check = current_time

                # Try to get request with timeout
                try:
                    request = await asyncio.wait_for(self.queue.get(), timeout=5.0)
                except asyncio.TimeoutError:
                    continue  # No requests, continue loop

                # Process the request
                await self._process_llm_request(request)

                # Rate limiting
                await asyncio.sleep(self.rate_limit_delay)

            except Exception as e:
                print(f"Error processing LLM request: {e}")
                # Continue processing other requests
                continue

    async def _process_llm_request(self, request: LLMRequest):
        """Process single LLM request"""
        try:
            # Track the request
            self._track_request(request)
            print(f"Started processing request {request.matching_id}")

            # Call LLM API
            result = await self._call_llm_api(request)

            if result:
                # Update database with results
                await self._update_database_with_results(request, result)
                print(f"Successfully processed request {request.matching_id}")
            else:
                # Mark as failed if no result
                db = SessionLocal()
                try:
                    update_matching_result(db, request.matching_id, status="failed")
                finally:
                    db.close()
                print(f"Request {request.matching_id} failed: no result from API")
                # Notify admin about LLM failure
                await self._notify_admin_llm_error(request, "no result from API")

        except Exception as e:
            print(f"Error in LLM processing for {request.matching_id}: {e}")
            # Mark as failed in database
            db = SessionLocal()
            try:
                update_matching_result(db, request.matching_id, status="failed")
            finally:
                db.close()
            # Notify admin about LLM failure
            await self._notify_admin_llm_error(request, str(e))
        finally:
            # Always untrack the request when done
            self._untrack_request(request.matching_id)

    async def _call_llm_api(self, request: LLMRequest) -> Optional[Dict[str, Any]]:
        """Call LLM API for resume matching"""
        # OpenRouter API configuration
        api_key = os.getenv("OPENROUTER_API_KEY", "")
        use_openrouter = os.getenv("USE_OPENROUTER", "false").lower() == "true"
        url = os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1") + "/chat/completions"
        model = os.getenv("OPENROUTER_MODEL", "openai/gpt-4o-mini")

        # Check if LLM integration is enabled
        if not use_openrouter or not api_key or api_key == "your_openrouter_api_key_here":
            print("LLM integration is disabled or API key not configured")
            return None

        # Prepare prompt for LLM
        prompt = self._create_matching_prompt(
            request.candidate_text,
            request.vacancy_text,
            request.vacancy_requirements
        )

        payload = {
            "model": model,
            "messages": [
                {
                    "role": "user",
                    "content": prompt
                }
            ],
            "max_tokens": 2000,
            "temperature": 0.1
        }

        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json"
        }

        async with aiohttp.ClientSession() as session:
            async with session.post(url, json=payload, headers=headers) as response:
                if response.status == 200:
                    data = await response.json()
                    content = data["choices"][0]["message"]["content"]

                    # Parse LLM response
                    return self._parse_llm_response(content)
                elif response.status == 401:
                    print(f"LLM API error: 401 Unauthorized - API key may be invalid or expired")
                    return None
                elif response.status == 429:
                    print(f"LLM API error: 429 Rate limit exceeded")
                    return None
                else:
                    print(f"LLM API error: {response.status}")
                    return None

    def _create_matching_prompt(self, candidate_text: str, vacancy_text: str,
                               requirements: List[str]) -> str:
        """Create prompt for LLM matching"""
        requirements_text = "\n".join(f"- {req}" for req in requirements)

        prompt = f"""
Ты - HR специалист. Проанализируй резюме кандидата и вакансию.

ВАКАНСИЯ:
{vacancy_text}

ТРЕБОВАНИЯ К КАНДИДАТУ:
{requirements_text}

РЕЗЮМЕ КАНДИДАТА:
{candidate_text}

ЗАДАНИЕ:
1. Извлеки ФИО кандидата
2. Извлеки контактные данные (телефон, email, если есть)
3. Оцени соответствие кандидата требованиям вакансии по шкале 0-100%
4. Дай подробный анализ соответствия
5. Опиши сильные и слабые стороны кандидата

ОТВЕТ В ФОРМАТЕ JSON:
{{
    "full_name": "ФИО кандидата",
    "contacts": {{
        "phone": "телефон или null",
        "email": "email или null"
    }},
    "match_percentage": 85,
    "analysis": "Подробный анализ соответствия требованиям",
    "strengths": ["сила 1", "сила 2"],
    "weaknesses": ["слабость 1", "слабость 2"]
}}
"""

        return prompt

    def _parse_llm_response(self, content: str) -> Optional[Dict[str, Any]]:
        """Parse LLM response JSON"""
        try:
            # Try to extract JSON from response
            start_idx = content.find('{')
            end_idx = content.rfind('}') + 1

            if start_idx != -1 and end_idx != -1:
                json_str = content[start_idx:end_idx]
                return json.loads(json_str)
            else:
                print(f"Could not find JSON in LLM response: {content[:200]}...")
                return None

        except json.JSONDecodeError as e:
            print(f"JSON parsing error: {e}")
            print(f"Content: {content[:500]}...")
            return None

    async def _update_database_with_results(self, request: LLMRequest, result: Dict[str, Any]):
        """Update database with LLM analysis results"""
        db = SessionLocal()
        try:
            # Update candidate info
            full_name = result.get("full_name")
            contacts = result.get("contacts")

            if full_name or contacts:
                update_candidate_info(db, request.candidate_id, full_name, contacts)

            # Update matching result
            match_percentage = result.get("match_percentage")
            analysis = result.get("analysis", "")

            update_matching_result(
                db,
                request.matching_id,
                match_percentage=match_percentage,
                analysis_text=analysis,
                status="completed"
            )

            print(f"Updated matching result {request.matching_id} with LLM analysis")

            # Create analysis files in both DOCX (for HR) and TXT (for voice assistant) formats
            docx_file_path = await self._create_analysis_docx_file(request, result)
            txt_file_path = await self._create_analysis_txt_file(request, result)

            # Update matching result with file paths
            update_fields = {}
            if docx_file_path:
                update_fields['analysis_file_path'] = docx_file_path
                print(f"Created DOCX analysis file: {docx_file_path}")
            if txt_file_path:
                # For now, store TXT path in analysis_text field or create a new field
                # We'll use a simple approach: store both paths in analysis_text as JSON
                import json
                file_paths = {
                    'docx': docx_file_path,
                    'txt': txt_file_path
                }
                update_fields['analysis_text'] = json.dumps(file_paths)
                print(f"Created TXT analysis file: {txt_file_path}")

            if update_fields:
                update_matching_result(
                    db,
                    request.matching_id,
                    **update_fields
                )

            # Send notification to user
            await self._send_completion_notification(request, result)

        except Exception as e:
            print(f"Error updating database: {e}")
        finally:
            db.close()

    async def _create_analysis_docx_file(self, request: LLMRequest, result: Dict[str, Any]) -> Optional[str]:
        """Create DOCX analysis file and return file path"""
        try:
            import os
            from datetime import datetime

            # Create analysis directory if not exists
            analysis_dir = "uploads/analysis"
            os.makedirs(analysis_dir, exist_ok=True)

            # Generate filename with hash for uniqueness
            import hashlib
            content_hash = hashlib.md5(
                f"{request.matching_id}{request.vacancy_title}{datetime.now().isoformat()}".encode()
            ).hexdigest()[:16]

            filename = f"analysis_{content_hash}.docx"
            file_path = os.path.join(analysis_dir, filename)

            # Create DOCX content
            self._generate_analysis_docx_content(request, result, file_path)

            print(f"Created analysis DOCX file: {file_path}")
            return file_path

        except Exception as e:
            print(f"Error creating analysis DOCX file: {e}")
            return None

    async def _create_analysis_txt_file(self, request: LLMRequest, result: Dict[str, Any]) -> Optional[str]:
        """Create analysis TXT file for voice assistant processing"""
        try:
            # Create analysis directory if not exists
            analysis_dir = "uploads/analysis"
            os.makedirs(analysis_dir, exist_ok=True)

            # Generate filename with hash for uniqueness
            import hashlib
            content_hash = hashlib.md5(
                f"{request.matching_id}{request.vacancy_title}{datetime.now().isoformat()}".encode()
            ).hexdigest()[:16]

            filename = f"analysis_{content_hash}.txt"
            file_path = os.path.join(analysis_dir, filename)

            # Create text analysis content
            with open(file_path, 'w', encoding='utf-8') as f:
                f.write("АНАЛИЗ СООТВЕТСТВИЯ КАНДИДАТА ВАКАНСИИ\n")
                f.write("=" * 50 + "\n\n")

                # Basic information
                f.write("ОСНОВНАЯ ИНФОРМАЦИЯ:\n")
                f.write("-" * 20 + "\n")
                f.write(f"Вакансия: {request.vacancy_title}\n")
                f.write(f"Кандидат: {result.get('full_name', 'Не указано')}\n")
                f.write(f"ID матчинга: {request.matching_id}\n")
                f.write(f"Дата анализа: {datetime.now().strftime('%d.%m.%Y %H:%M')}\n")
                f.write(f"Процент соответствия: {result.get('match_percentage', 0)}%\n\n")

                # Contact information
                contacts = result.get("contacts", {})
                if contacts:
                    f.write("КОНТАКТНАЯ ИНФОРМАЦИЯ:\n")
                    f.write("-" * 20 + "\n")
                    phone = contacts.get("phone", "Не указан")
                    email = contacts.get("email", "Не указан")
                    f.write(f"Телефон: {phone}\n")
                    f.write(f"Email: {email}\n\n")

                # Analysis
                analysis = result.get('analysis', '')
                if analysis:
                    f.write("ПОДРОБНЫЙ АНАЛИЗ:\n")
                    f.write("-" * 20 + "\n")
                    f.write(f"{analysis}\n\n")

                # Skills
                skills = result.get('skills', [])
                if skills:
                    f.write("НАВЫКИ КАНДИДАТА:\n")
                    f.write("-" * 20 + "\n")
                    for skill in skills:
                        f.write(f"• {skill}\n")
                    f.write("\n")

                # Strengths
                strengths = result.get('strengths', [])
                if strengths:
                    f.write("СИЛЬНЫЕ СТОРОНЫ:\n")
                    f.write("-" * 20 + "\n")
                    for strength in strengths:
                        f.write(f"• {strength}\n")
                    f.write("\n")

                # Weaknesses
                weaknesses = result.get('weaknesses', [])
                if weaknesses:
                    f.write("СЛАБЫЕ СТОРОНЫ:\n")
                    f.write("-" * 20 + "\n")
                    for weakness in weaknesses:
                        f.write(f"• {weakness}\n")
                    f.write("\n")

                # Recommendations
                recommendations = result.get('recommendations', '')
                if recommendations:
                    f.write("РЕКОМЕНДАЦИИ:\n")
                    f.write("-" * 20 + "\n")
                    f.write(f"{recommendations}\n")

            return file_path

        except Exception as e:
            print(f"Error creating analysis TXT file: {e}")
            return None

    def _generate_analysis_docx_content(self, request: LLMRequest, result: Dict[str, Any], file_path: str):
        """Generate DOCX content for analysis file"""
        try:
            from docx import Document
            from docx.shared import Inches, Pt
            from docx.enum.text import WD_ALIGN_PARAGRAPH
            from datetime import datetime

            doc = Document()

            # Title
            title = doc.add_heading('Анализ соответствия кандидата вакансии', 0)
            title.alignment = WD_ALIGN_PARAGRAPH.CENTER

            # Basic info
            doc.add_paragraph()
            info_table = doc.add_table(rows=5, cols=2)
            info_table.style = 'Table Grid'

            # Fill table with basic info
            cells = info_table.rows[0].cells
            cells[0].text = 'Вакансия:'
            cells[1].text = request.vacancy_title

            cells = info_table.rows[1].cells
            cells[0].text = 'Кандидат:'
            cells[1].text = result.get("full_name", "Не указано")

            cells = info_table.rows[2].cells
            cells[0].text = 'ID матчинга:'
            cells[1].text = request.matching_id

            cells = info_table.rows[3].cells
            cells[0].text = 'Дата анализа:'
            cells[1].text = datetime.now().strftime("%d.%m.%Y %H:%M")

            cells = info_table.rows[4].cells
            cells[0].text = 'Процент соответствия:'
            cells[1].text = f"{result.get('match_percentage', 0)}%"

            # Contacts section
            doc.add_paragraph()
            doc.add_heading('Контактная информация', level=2)

            contacts = result.get("contacts", {})
            phone = contacts.get("phone", "Не указан")
            email = contacts.get("email", "Не указан")

            contacts_para = doc.add_paragraph()
            contacts_para.add_run("Телефон: ").bold = True
            contacts_para.add_run(phone)
            contacts_para.add_run("\n")
            contacts_para.add_run("Email: ").bold = True
            contacts_para.add_run(email)

            # Analysis section
            doc.add_paragraph()
            doc.add_heading('Подробный анализ', level=2)

            analysis_text = result.get("analysis", "")
            analysis_para = doc.add_paragraph()
            analysis_para.add_run(analysis_text)

            # Strengths section
            strengths = result.get("strengths", [])
            if strengths:
                doc.add_paragraph()
                doc.add_heading('Сильные стороны', level=2)

                for strength in strengths:
                    para = doc.add_paragraph()
                    para.add_run("• ").bold = True
                    para.add_run(strength)

            # Weaknesses section
            weaknesses = result.get("weaknesses", [])
            if weaknesses:
                doc.add_paragraph()
                doc.add_heading('Слабые стороны', level=2)

                for weakness in weaknesses:
                    para = doc.add_paragraph()
                    para.add_run("• ").bold = True
                    para.add_run(weakness)


            # Save document
            doc.save(file_path)

        except Exception as e:
            print(f"Error generating DOCX content: {e}")
            raise  # Re-raise to be handled by caller


# Global queue instance
llm_queue = LLMQueue()
