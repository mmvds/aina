"""
Question generation service for voice interviews
Generates dynamic questions based on resume, vacancy requirements, and conversation history
"""
import json
import logging
from typing import List, Dict, Optional, Tuple
from datetime import datetime
import re

logger = logging.getLogger(__name__)


class QuestionGeneratorService:
    """Service for generating interview questions using LLM"""

    def __init__(self, llm_service):
        """Initialize question generator with LLM service"""
        self.llm_service = llm_service

    async def generate_next_question(self, session_data: Dict) -> Tuple[Optional[str], Optional[str]]:
        """
        Generate the next question for voice interview

        Args:
            session_data: Dictionary containing session information

        Returns:
            Tuple of (question_text, question_type) or (None, None) if interview should end
        """
        try:
            # Extract session information
            candidate_info = session_data.get("candidate", {})
            vacancy_info = session_data.get("vacancy", {})
            conversation_history = session_data.get("conversation_history", [])
            current_question_num = session_data.get("current_question", 0)

            # Check if candidate name is known
            candidate_name = candidate_info.get("full_name", "").strip()
            if not candidate_name and current_question_num == 1:
                # First question should be about the name
                question_text = "Как вас зовут? Пожалуйста, скажите ваше полное имя."
                question_type = "name_collection"
                return question_text, question_type

            # Check if interview should end
            if self._should_end_interview(conversation_history, current_question_num):
                return None, "interview_complete"

            # Generate question based on context
            question_text = await self._generate_question_with_llm(
                candidate_info, vacancy_info, conversation_history, current_question_num
            )

            # Determine question type
            question_type = self._classify_question_type(question_text)

            return question_text, question_type

        except Exception as e:
            logger.error(f"Error generating question: {e}")
            return self._get_fallback_question(current_question_num), "fallback"

    def _should_end_interview(self, conversation_history: List[Dict], current_question: int) -> bool:
        """Determine if interview should end based on conversation"""
        # End after 8-12 questions
        if current_question >= 12:
            return True

        # Check for completion signals
        if len(conversation_history) >= 6:  # At least 3 question-answer pairs
            last_responses = [msg.get("content", "") for msg in conversation_history[-6:]
                             if msg.get("message_type") == "candidate_text"]

            # Check for "that's all" or similar completion signals
            completion_signals = [
                "это все", "больше ничего", "вопросов нет", "закончили",
                "that's all", "no more questions", "finished"
            ]

            for response in last_responses:
                response_lower = response.lower()
                for signal in completion_signals:
                    if signal in response_lower:
                        return True

        return False

    async def _generate_question_with_llm(self, candidate_info: Dict, vacancy_info: Dict,
                                        conversation_history: List[Dict], question_num: int) -> str:
        """Generate question using LLM based on context"""

        # Build conversation context
        context = self._build_conversation_context(conversation_history)

        # Create prompt for LLM
        prompt = self._create_question_prompt(
            candidate_info, vacancy_info, context, question_num
        )

        # Generate question using LLM
        try:
            response = await self.llm_service.generate_response(prompt, max_tokens=200)

            # Extract clean question from response
            question = self._extract_question_from_response(response)

            if question and len(question) > 10:  # Minimum question length
                return question
            else:
                logger.warning("LLM generated invalid question, using fallback")
                return self._get_fallback_question(question_num)

        except Exception as e:
            logger.error(f"LLM question generation failed: {e}")
            return self._get_fallback_question(question_num)

    def _build_conversation_context(self, conversation_history: List[Dict]) -> str:
        """Build conversation context from history"""
        if not conversation_history:
            return "Это начало собеседования."

        context_parts = []
        for i, msg in enumerate(conversation_history[-10:]):  # Last 10 messages for context
            msg_type = msg.get("message_type", "")
            content = msg.get("content", "")

            if msg_type == "bot_question":
                context_parts.append(f"Вопрос {i+1}: {content}")
            elif msg_type in ["candidate_voice", "candidate_text"]:
                context_parts.append(f"Ответ кандидата {i+1}: {content}")

        return "\n".join(context_parts)

    def _create_question_prompt(self, candidate_info: Dict, vacancy_info: Dict,
                               context: str, question_num: int) -> str:
        """Create detailed prompt for LLM question generation"""

        resume_text = candidate_info.get("resume_text", "")
        vacancy_title = vacancy_info.get("title", "")
        vacancy_description = vacancy_info.get("description", "")
        vacancy_requirements = vacancy_info.get("requirements", "")

        # Determine question phase
        if question_num <= 3:
            phase = "начало_собеседования"
            phase_desc = "Поприветствуйте кандидата и задайте вводные вопросы о его опыте"
        elif question_num <= 7:
            phase = "основная_часть"
            phase_desc = "Задайте технические вопросы по основным навыкам и опыту"
        elif question_num <= 10:
            phase = "углубление"
            phase_desc = "Уточните детали опыта, проектов и достижений"
        else:
            phase = "завершение"
            phase_desc = "Задайте вопросы о мотивации, ожиданиях и готовности к работе"

        # Get candidate name for personalization
        candidate_name = candidate_info.get("full_name", "").strip()
        name_part = f"имя кандидата: {candidate_name}" if candidate_name else "имя кандидата неизвестно"

        prompt = f"""Ты - Аина, HR специалист (женщина), проводящий техническое собеседование.
Всегда обращайся к кандидату на "Вы" и используй женский род в своих высказываниях.
{candidate_name and f'Имя кандидата: {candidate_name}. Обращайся к кандидату по имени в каждом вопросе.' or 'Имя кандидата неизвестно. Не используй имя в вопросах.'}

КОНТЕКСТ СОБЕСЕДОВАНИЯ:
- Вакансия: {vacancy_title}
- Описание вакансии: {vacancy_description}
- Требования: {vacancy_requirements}

ИНФОРМАЦИЯ О КАНДИДАТЕ:
{name_part}
{resume_text[:1000]}...

ИСТОРИЯ РАЗГОВОРА:
{context}

ЭТАП СОБЕСЕДОВАНИЯ: {phase}
ЦЕЛЬ ЭТАПА: {phase_desc}

ИНСТРУКЦИИ:
1. Задавай только один вопрос за раз
2. Вопрос должен быть релевантен вакансии и опыту кандидата
3. Избегай повторения предыдущих вопросов
4. Будь профессионален и дружелюбен
5. Если кандидат уже ответил на похожий вопрос, задай уточняющий
6. Адаптируй сложность под уровень кандидата
7. В конце можешь спросить о мотивации или ожиданиях

Сгенерируй следующий вопрос для собеседования:"""

        return prompt

    def _extract_question_from_response(self, llm_response: str) -> str:
        """Extract clean question from LLM response"""
        if not llm_response:
            return None

        # Remove common prefixes
        prefixes_to_remove = [
            "Вопрос:", "Следующий вопрос:", "Мой вопрос:", "Вопрос кандидату:",
            "Следующий вопрос для кандидата:"
        ]

        cleaned_response = llm_response.strip()

        for prefix in prefixes_to_remove:
            if cleaned_response.startswith(prefix):
                cleaned_response = cleaned_response[len(prefix):].strip()
                break

        # Remove quotes if present
        cleaned_response = cleaned_response.strip('"')

        # Basic validation
        if len(cleaned_response) < 10:
            return None

        # Check if it looks like a question
        question_markers = ['?', 'что', 'как', 'какой', 'почему', 'расскажите']
        has_question_marker = any(marker in cleaned_response.lower() for marker in question_markers)

        if not has_question_marker and not cleaned_response.endswith('?'):
            # Add question mark if missing
            cleaned_response += '?'

        return cleaned_response

    def _classify_question_type(self, question: str) -> str:
        """Classify question type for analysis purposes"""
        question_lower = question.lower()

        if any(word in question_lower for word in ['опыт', 'работа', 'проект', 'должность']):
            return "experience"
        elif any(word in question_lower for word in ['навык', 'технология', 'язык', 'инструмент']):
            return "technical_skills"
        elif any(word in question_lower for word in ['почему', 'мотивация', 'интерес']):
            return "motivation"
        elif any(word in question_lower for word in ['зарплата', 'условия', 'ожидания']):
            return "expectations"
        elif any(word in question_lower for word in ['команда', 'коллеги', 'руководство']):
            return "team_fit"
        else:
            return "general"

    def _get_fallback_question(self, question_num: int) -> str:
        """Get fallback question if LLM fails"""
        fallback_questions = [
            "Расскажите о вашем опыте работы в IT сфере?",
            "Какие технологии и инструменты вы используете в работе?",
            "Расскажите о вашем самом интересном проекте?",
            "Какие у вас сильные стороны в разработке?",
            "Как вы подходите к решению сложных технических задач?",
            "Расскажите о вашем опыте работы в команде?",
            "Какие у вас карьерные цели на ближайший год?",
            "Что для вас важно в рабочей среде?",
            "Готовы ли вы пройти дополнительное тестирование?",
            "Есть ли у вас вопросы ко мне или к компании?"
        ]

        # Cycle through questions
        question_index = (question_num - 1) % len(fallback_questions)
        return fallback_questions[question_index]

    async def generate_interview_summary(self, session_data: Dict) -> Dict:
        """
        Generate comprehensive interview summary and recommendations
        """
        try:
            candidate_info = session_data.get("candidate", {})
            vacancy_info = session_data.get("vacancy", {})
            conversation_history = session_data.get("conversation_history", [])

            # Build summary prompt
            summary_prompt = self._create_summary_prompt(
                candidate_info, vacancy_info, conversation_history
            )

            # Generate summary using LLM
            summary_response = await self.llm_service.generate_response(summary_prompt, max_tokens=500)

            # Parse and structure the summary
            return self._parse_summary_response(summary_response)

        except Exception as e:
            logger.error(f"Error generating interview summary: {e}")
            return self._get_default_summary()

    def _create_summary_prompt(self, candidate_info: Dict, vacancy_info: Dict,
                              conversation_history: List[Dict]) -> str:
        """Create prompt for interview summary generation"""

        resume_text = candidate_info.get("resume_text", "")
        vacancy_title = vacancy_info.get("title", "")
        vacancy_requirements = vacancy_info.get("requirements", "")

        # Build conversation transcript
        transcript = self._build_full_transcript(conversation_history)

        prompt = f"""Ты - HR специалист, анализирующий результаты технического собеседования.

ВАКАНСИЯ: {vacancy_title}
ТРЕБОВАНИЯ: {vacancy_requirements}

РЕЗЮМЕ КАНДИДАТА:
{resume_text[:800]}...

ТРАНСКРИПТ СОБЕСЕДОВАНИЯ:
{transcript}

ЗАДАЧА: Проанализируй собеседование и предоставь:
1. Общую оценку соответствия кандидата вакансии (в процентах)
2. Сильные стороны кандидата
3. Слабые стороны или пробелы
4. Рекомендацию (hire/reject/review)
5. Ключевые навыки, которые проявил кандидат
6. Обратная связь для кандидата

Формат ответа:
ОБЩАЯ ОЦЕНКА: [процент]
СИЛЬНЫЕ СТОРОНЫ: [список]
ПРОБЕЛЫ: [список]
РЕКОМЕНДАЦИЯ: [hire/reject/review]
КЛЮЧЕВЫЕ НАВЫКИ: [список]
ОБРАТНАЯ СВЯЗЬ: [текст для кандидата]"""

        return prompt

    def _build_full_transcript(self, conversation_history: List[Dict]) -> str:
        """Build full conversation transcript"""
        transcript_parts = []

        for i, msg in enumerate(conversation_history):
            timestamp = msg.get("created_at", "")
            msg_type = msg.get("message_type", "")
            content = msg.get("content", "")

            if msg_type == "bot_question":
                transcript_parts.append(f"Вопрос {i//2 + 1}: {content}")
            elif msg_type in ["candidate_voice", "candidate_text"]:
                transcript_parts.append(f"Ответ кандидата: {content}")

        return "\n".join(transcript_parts)

    def _parse_summary_response(self, response: str) -> Dict:
        """Parse LLM summary response into structured data"""
        summary = {
            "overall_score": 0,
            "strengths": [],
            "gaps": [],
            "recommendation": "review",
            "key_skills": [],
            "feedback": ""
        }

        try:
            lines = response.split('\n')
            current_section = None

            for line in lines:
                line = line.strip()
                if not line:
                    continue

                if line.startswith('ОБЩАЯ ОЦЕНКА:'):
                    score_text = line.replace('ОБЩАЯ ОЦЕНКА:', '').strip()
                    score_match = re.search(r'(\d+)', score_text)
                    if score_match:
                        summary["overall_score"] = int(score_match.group(1))

                elif line.startswith('СИЛЬНЫЕ СТОРОНЫ:'):
                    current_section = "strengths"
                elif line.startswith('ПРОБЕЛЫ:'):
                    current_section = "gaps"
                elif line.startswith('РЕКОМЕНДАЦИЯ:'):
                    rec_text = line.replace('РЕКОМЕНДАЦИЯ:', '').strip().lower()
                    if 'hire' in rec_text or 'принять' in rec_text:
                        summary["recommendation"] = "hire"
                    elif 'reject' in rec_text or 'отклонить' in rec_text:
                        summary["recommendation"] = "reject"
                elif line.startswith('КЛЮЧЕВЫЕ НАВЫКИ:'):
                    current_section = "skills"
                elif line.startswith('ОБРАТНАЯ СВЯЗЬ:'):
                    current_section = "feedback"

                elif current_section and line.startswith('-'):
                    item = line[1:].strip()
                    if current_section == "strengths":
                        summary["strengths"].append(item)
                    elif current_section == "gaps":
                        summary["gaps"].append(item)
                    elif current_section == "skills":
                        summary["key_skills"].append(item)

                elif current_section == "feedback" and not line.startswith(('ОБЩАЯ', 'СИЛЬНЫЕ', 'ПРОБЕЛЫ', 'РЕКОМЕНДАЦИЯ', 'КЛЮЧЕВЫЕ')):
                    summary["feedback"] += line + " "

        except Exception as e:
            logger.error(f"Error parsing summary response: {e}")

        return summary

    def _get_default_summary(self) -> Dict:
        """Get default summary if LLM fails"""
        return {
            "overall_score": 50,
            "strengths": ["Базовые технические навыки"],
            "gaps": ["Недостаточно информации для полной оценки"],
            "recommendation": "review",
            "key_skills": ["Не определены"],
            "feedback": "Требуется дополнительная информация для оценки."
        }


# Global service instance
def create_question_generator(llm_service):
    """Factory function to create question generator service"""
    return QuestionGeneratorService(llm_service)
