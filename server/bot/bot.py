import os
import asyncio
import json
import uuid
import hashlib
import logging
from typing import Dict, List, Set
from datetime import datetime, timedelta

# Load environment variables FIRST, before any imports that use them
from dotenv import load_dotenv
load_dotenv()

from telegram import Update, InlineKeyboardMarkup, InlineKeyboardButton
from telegram.error import BadRequest
from telegram.ext import Application, CommandHandler, MessageHandler, CallbackQueryHandler, ContextTypes, filters
from ..app.services.matching import compute_match
from ..app.services.llm import llm_service
from ..app.services.voice_interview_service import create_voice_interview_service
from ..app.utils.resume_parser import parse_pdf_bytes, parse_docx_bytes, parse_rtf_bytes, parse_vacancy_table_text
from ..database import SessionLocal, get_db
from ..database.crud import (
    get_user, create_user, update_user_role, get_users_by_role,
    get_hr_settings, update_hr_match_threshold,
    create_referral_code, get_referral_code, mark_referral_used,
    get_system_setting, set_system_setting,
    get_vacancy, get_all_vacancies, get_vacancy_by_hash, create_vacancy, delete_vacancy, migrate_vacancies_from_json,
    create_candidate, get_candidate, update_candidate_info, delete_candidate, create_matching_result, get_matching_result,
    get_matching_results_by_vacancy, update_matching_result,
    # Voice interview imports
    create_voice_interview_session, get_voice_interview_session,
    get_active_voice_session_by_candidate, get_voice_messages_by_session
)
from ..database.models import ReferralCode

# Constants
BOT_USERNAME = "AI_HR_moretech_bot"

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('bot.log'),
        logging.StreamHandler()
    ]
)

# Disable httpx logging to prevent token leakage
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)

logger = logging.getLogger(__name__)

# Data storage
USERS_FILE = os.path.join(os.path.dirname(__file__), "..", "app", "data", "users.json")
VACANCIES_FILE = os.path.join(os.path.dirname(__file__), "..", "app", "data", "vacancies.json")

class HRBot:
    def __init__(self):
        self.db = SessionLocal()
        self.vacancies = self.load_vacancies()
        self.pending_interviews = {}  # user_id -> {"vacancy_id": str, "resume_text": str}
        self.pending_actions = {}  # user_id -> action ("upload_vacancy", "upload_resume", None)

        # Initialize voice interview service
        self.voice_interview_service = create_voice_interview_service(self.db, llm_service)

    def load_users(self) -> Dict:
        """Load users data from file"""
        try:
            with open(USERS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                # Ensure hr_settings exists
                if "hr_settings" not in data:
                    data["hr_settings"] = {}
                return data
        except FileNotFoundError:
            return {"users": {}, "hr_list": [], "hr_settings": {}}

    def save_users(self):
        """Save users data to file"""
        with open(USERS_FILE, "w", encoding="utf-8") as f:
            json.dump(self.users, f, ensure_ascii=False, indent=2)

    def load_vacancies(self) -> Dict:
        """Load vacancies from database"""
        try:
            # Migrate from JSON if needed
            if os.path.exists(VACANCIES_FILE):
                migrated_count = migrate_vacancies_from_json(self.db, VACANCIES_FILE)
                if migrated_count > 0:
                    print(f"Migrated {migrated_count} vacancies from JSON to database")
                    # Backup and remove old JSON file
                    os.rename(VACANCIES_FILE, VACANCIES_FILE + ".backup")

            # Load from database
            vacancies = get_all_vacancies(self.db)
            return {
                "vacancies": [
                    {
                        "id": v.id,
                        "title": v.title,
                        "description_ru": v.description,
                        "requirements_ru": json.loads(v.requirements) if v.requirements else []
                    }
                    for v in vacancies
                ]
            }
        except Exception as e:
            print(f"Error loading vacancies: {e}")
            return {"vacancies": []}

    def get_user_role(self, user_id: int) -> str:
        """Get user role, default is candidate"""
        user = get_user(self.db, user_id)
        if user:
            # Check if admin by username
            admin_username = os.getenv("ADMIN_USERNAME", "admin")
            if user.username == admin_username:
                return "admin"
            return user.role
        return "candidate"

    def is_admin(self, user_id: int) -> bool:
        return self.get_user_role(user_id) == "admin"

    def is_hr(self, user_id: int) -> bool:
        return self.get_user_role(user_id) == "hr"

    def get_hr_match_threshold(self, user_id: int) -> int:
        """Get personal match threshold for HR, fallback to global"""
        hr_settings = get_hr_settings(self.db, user_id)
        if hr_settings:
            return hr_settings.match_threshold

        # Fallback to global threshold
        global_threshold = get_system_setting(self.db, "global_match_threshold")
        return int(global_threshold) if global_threshold else 30

    def set_hr_match_threshold(self, user_id: int, threshold: int):
        """Set personal match threshold for HR"""
        update_hr_match_threshold(self.db, user_id, threshold)

    def get_candidate_match_threshold(self) -> int:
        """Get global match threshold for candidates"""
        global_threshold = get_system_setting(self.db, "global_match_threshold")
        return int(global_threshold) if global_threshold else 30

    async def start_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle /start command"""
        user = update.effective_user
        args = context.args

        logger.info(f"User {user.username} (ID: {user.id}) started bot")

        # Clear any pending actions when starting fresh
        if user.id in self.pending_actions:
            del self.pending_actions[user.id]

        # Load admin username from environment
        admin_username = os.getenv("ADMIN_USERNAME", "admin")

        # Create or update user in database
        db_user = get_user(self.db, user.id)
        if not db_user:
            # Determine initial role based on username
            initial_role = "admin" if user.username == admin_username else "candidate"
            logger.info(f"Creating new user {user.username} with role {initial_role}")
            create_user(self.db, user.id, user.username, user.first_name, user.last_name)
            # Set the correct role
            update_user_role(self.db, user.id, initial_role)
        else:
            # Update user info if changed
            old_role = db_user.role
            db_user.username = user.username
            db_user.first_name = user.first_name
            db_user.last_name = user.last_name
            # Update role if admin username changed
            if user.username == admin_username and db_user.role != "admin":
                print(f"DEBUG: Updating user {user.username} role from {db_user.role} to admin")
                update_user_role(self.db, user.id, "admin")
            elif user.username != admin_username and db_user.role == "admin":
                print(f"DEBUG: Updating user {user.username} role from admin to candidate")
                update_user_role(self.db, user.id, "candidate")
            self.db.commit()

        # Debug: check final role
        final_role = self.get_user_role(user.id)
        print(f"DEBUG: Final role for {user.username}: {final_role}")

        welcome_text = f"Привет, {user.first_name}! 👋\n\n"

        # Check if user came via referral link
        if args and len(args) > 0:
            referral_code = args[0]
            from ..database.crud import get_candidate_by_referral_code, update_candidate_telegram_user, get_referral_code, mark_referral_used

            # Try to find candidate by referral code
            candidate = get_candidate_by_referral_code(self.db, referral_code)
            if candidate:
                # Link candidate to this Telegram user
                if update_candidate_telegram_user(self.db, candidate.id, user.id):
                    welcome_text += f"✅ Ваш профиль успешно связан с резюме!\n\n"
                    welcome_text += f"👤 Кандидат: {candidate.full_name or f'Кандидат {candidate.id}'}\n"

                    # Mark referral code as used
                    mark_referral_used(self.db, referral_code, user.id)

                    # Also assign the referral code to the candidate for future reference
                    if not candidate.referral_code:
                        candidate.referral_code = referral_code
                        self.db.commit()

                    # Try to auto-start matching process for the vacancy
                    referral = get_referral_code(self.db, referral_code)
                    if referral and candidate.resume_text:
                        try:
                            # Import required modules
                            from ..database.crud import create_matching_result
                            from ..app.services.llm_queue import llm_queue, LLMRequest
                            import uuid

                            # Create matching result
                            matching_id = f"matching_{uuid.uuid4().hex[:8]}"
                            matching_result = create_matching_result(
                                db=self.db,
                                matching_id=matching_id,
                                candidate_id=candidate.id,
                                vacancy_id=referral.vacancy_id,
                                stage="file_matching"
                            )

                            # Get vacancy for LLM processing
                            vacancy = next((v for v in self.vacancies["vacancies"] if v["id"] == referral.vacancy_id), None)
                            if vacancy:
                                # Parse vacancy requirements
                                vacancy_requirements = []
                                if vacancy.get('requirements_ru'):
                                    try:
                                        requirements_data = vacancy['requirements_ru']
                                        if isinstance(requirements_data, list):
                                            vacancy_requirements = requirements_data
                                        elif isinstance(requirements_data, str):
                                            vacancy_requirements = requirements_data.split('\n')
                                    except:
                                        vacancy_requirements = []

                                # Create LLM request
                                llm_request = LLMRequest(
                                    matching_id=matching_id,
                                    candidate_text=candidate.resume_text,
                                    vacancy_text=vacancy.get('description_ru', ''),
                                    vacancy_requirements=vacancy_requirements,
                                    user_id=user.id,
                                    vacancy_title=vacancy.get('title', ''),
                                    candidate_id=candidate.id,
                                    vacancy_id=referral.vacancy_id
                                )

                                # Add to queue
                                await llm_queue.add_request(llm_request)

                                welcome_text += f"🎯 Запущен анализ совместимости с вакансией '{vacancy.get('title', '')}'...\n"
                                welcome_text += f"📧 Вы получите уведомление, когда анализ будет готов.\n\n"
                            else:
                                welcome_text += f"🎯 Теперь у вас есть доступ к голосовому собеседованию.\n\n"
                        except Exception as e:
                            print(f"Error auto-starting matching: {e}")
                            welcome_text += f"🎯 Теперь у вас есть доступ к голосовому собеседованию.\n\n"
                    else:
                        welcome_text += f"🎯 Теперь у вас есть доступ к голосовому собеседованию.\n\n"
                else:
                    welcome_text += f"❌ Не удалось связать профиль. Попробуйте еще раз.\n\n"
            else:
                welcome_text += f"❌ Неверный или истекший код приглашения.\n\n"

        role = self.get_user_role(user.id)
        welcome_text += f"Ваша роль: {role.title()}\n\n"

        # Create keyboard with commands
        keyboard = []

        if role == "admin":
            keyboard = [
                [InlineKeyboardButton("👥 Список HR", callback_data="listhr")],
                [InlineKeyboardButton("⚙️ Настройки процентов", callback_data="getmatchsettings")],
                [InlineKeyboardButton("📋 Справка команд", callback_data="help_admin")]
            ]
            welcome_text += "Выберите действие:"
        elif role == "hr":
            keyboard = [
                [InlineKeyboardButton("📝 Добавить Вакансии", callback_data="upload_vacancy")],
                [InlineKeyboardButton("📋 Просмотр Вакансий", callback_data="view_vacancies")],
                [InlineKeyboardButton("📊 Настройки процентов", callback_data="getmatchsettings")],
                [InlineKeyboardButton("📋 Справка команд", callback_data="help_hr")]
            ]
            welcome_text += "Выберите действие или загрузите файл:"
        else:
            from ..database.crud import get_candidate_by_telegram_user
            linked_candidate = get_candidate_by_telegram_user(self.db, user.id)

            keyboard = []
            if linked_candidate:
                # Candidate is linked to a resume
                candidate_name = linked_candidate.full_name or f'Кандидат {linked_candidate.id}'
                welcome_text += f"🎯 Вы связаны с резюме: {candidate_name}\n\n"
                welcome_text += f"👤 Ваш профиль:\n"
                welcome_text += f"   📝 ФИО: {candidate_name}\n"
                welcome_text += f"   🆔 ID: {linked_candidate.id}\n"
                welcome_text += f"   📅 Создан: {linked_candidate.created_at.strftime('%d.%m.%Y %H:%M')}\n\n"

                keyboard.append([InlineKeyboardButton("🎤 Голосовые собеседования", callback_data="candidate_voice_interviews")])
                keyboard.append([InlineKeyboardButton("💼 Доступные вакансии", callback_data="candidate_vacancies")])
                welcome_text += "Доступные действия:"
            else:
                # Candidate is not linked to any resume
                keyboard.append([InlineKeyboardButton("💼 Доступные вакансии", callback_data="candidate_vacancies")])
                welcome_text += "Выберите действие или загрузите резюме:"

            keyboard.append([InlineKeyboardButton("📋 Справка команд", callback_data="help_candidate")])

        reply_markup = InlineKeyboardMarkup(keyboard) if keyboard else None
        await update.message.reply_text(welcome_text, reply_markup=reply_markup)

    async def handle_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle button callbacks"""
        query = update.callback_query
        await query.answer()

        user = query.from_user
        role = self.get_user_role(user.id)

        if query.data == "back":
            # Clear pending actions when returning to main menu
            user_id = query.from_user.id
            if user_id in self.pending_actions:
                del self.pending_actions[user_id]
            # Return to main menu
            await self.show_main_menu(query, role)
        elif query.data == "listhr" and role == "admin":
            await self.show_hr_list(query)
        elif query.data == "getmatchsettings":
            await self.show_match_settings(query, role)
        elif query.data == "help_admin" and role == "admin":
            await self.show_admin_help(query)
        elif query.data == "help_hr" and role == "hr":
            await self.show_hr_help(query)
        elif query.data == "help_candidate" and role == "candidate":
            await self.show_candidate_help(query)
        elif query.data == "upload_vacancy" and role == "hr":
            await self.show_upload_vacancy_menu(query)
        elif query.data == "view_vacancies" and role == "hr":
            await self.show_vacancies_list(query)
        elif query.data.startswith("setglobalmatch_") and role == "admin":
            await self.handle_setglobalmatch_callback(query, query.data)
        elif query.data.startswith("sethrmatch_") and role == "hr":
            await self.handle_sethrmatch_callback(query, query.data)
        elif query.data.startswith("vacancy_") and role == "hr":
            vacancy_id = query.data.split("_", 1)[1]
            await self.show_vacancy_details(query, vacancy_id)
        elif query.data.startswith("upload_resume_") and role == "hr":
            vacancy_id = query.data.split("_", 2)[2]
            await self.show_upload_resume_for_vacancy(query, vacancy_id)
        elif query.data.startswith("candidate_") and role == "hr":
            # Parse candidate_id and vacancy_id from callback_data: "candidate_{clean_candidate_id}###{vacancy_id}"
            callback_data = query.data
            if "###" in callback_data:
                # Split by "###" separator
                parts = callback_data.split("###", 1)
                if len(parts) == 2:
                    candidate_part = parts[0]  # "candidate_{clean_candidate_id}"
                    vacancy_id = parts[1]     # "{vacancy_id}"

                    # Extract clean_candidate_id from candidate_part
                    if candidate_part.startswith("candidate_"):
                        clean_candidate_id = candidate_part[10:]  # Remove "candidate_" prefix
                        candidate_id = f"candidate_{clean_candidate_id}"
                    else:
                        candidate_id = candidate_part

                    await self.show_candidate_details(query, candidate_id, vacancy_id)
                    return

            # Fallback for old format or parsing error
            candidate_id = query.data.split("_", 1)[1]
            await self.show_candidate_details(query, candidate_id)
        elif query.data.startswith("close_vacancy_") and role == "hr":
            vacancy_id = query.data.split("_", 2)[2]
            await self.close_vacancy(query, vacancy_id)
        elif query.data == "candidate_vacancies":
            await self.show_candidate_vacancies_list(query)
        elif query.data == "candidate_voice_interviews" and role == "candidate":
            await self.show_candidate_voice_interviews(query)
        elif query.data.startswith("candidate_vacancy_") and role == "candidate":
            vacancy_id = query.data.split("_", 2)[2]
            await self.show_candidate_vacancy_details(query, vacancy_id)
        elif query.data.startswith("candidate_upload_resume_") and role == "candidate":
            vacancy_id = query.data.split("_", 3)[3]
            await self.show_candidate_upload_resume_instructions(query, vacancy_id)
        elif query.data.startswith("delete_candidate_") and role == "hr":
            candidate_id = query.data.split("_", 2)[2]
            await self.delete_candidate(query, candidate_id)
        elif query.data.startswith("download_resume_") and role == "hr":
            candidate_id = query.data.split("_", 2)[2]
            await self.download_resume(query, candidate_id)
        elif query.data.startswith("download_analysis_") and role == "hr":
            matching_id = query.data.split("_", 2)[2]
            await self.download_analysis(query, matching_id)
        elif query.data.startswith("generate_referral_") and role == "hr":
            candidate_id = query.data.split("_", 2)[2]
            await self.generate_referral_link(query, candidate_id)
        elif query.data == "start_voice_interview" and role == "candidate":
            await self.start_voice_interview(query)
        elif query.data.startswith("start_voice_interview_") and role == "candidate":
            vacancy_id = query.data.split("_", 3)[3]
            await self.start_voice_interview(query, vacancy_id)
        elif query.data.startswith("voice_ready_") and role == "candidate":
            session_id = query.data.split("_", 2)[2] if len(query.data.split("_", 2)) > 2 else None
            await self.handle_voice_ready(query, session_id)
        elif query.data.startswith("ask_question_") and role == "candidate":
            session_id = query.data.split("_", 2)[2] if len(query.data.split("_", 2)) > 2 else None
            await self.ask_interview_question(query, session_id)
        elif query.data.startswith("pause_interview_") and role == "candidate":
            session_id = query.data.split("_", 2)[2] if len(query.data.split("_", 2)) > 2 else None
            await self.pause_interview(query, session_id)
        elif query.data.startswith("end_interview_") and role == "candidate":
            session_id = query.data.split("_", 2)[2] if len(query.data.split("_", 2)) > 2 else None
            await self.end_interview(query, session_id)
        elif query.data == "end_interview" and role == "candidate":
            await self.end_interview(query)
        else:
            await query.edit_message_text("❌ У вас нет доступа к этой функции.")

    async def handle_setglobalmatch_callback(self, query, callback_data):
        """Handle setglobalmatch button clicks"""
        try:
            # Extract percentage from callback_data (format: setglobalmatch_70)
            threshold_str = callback_data.split("_")[1]
            threshold = int(threshold_str)

            # Update global threshold in database
            set_system_setting(self.db, "global_match_threshold", str(threshold), "Global match threshold for all users")

            keyboard = [[InlineKeyboardButton("⬅️ Назад в меню", callback_data="back")]]
            reply_markup = InlineKeyboardMarkup(keyboard)
            await query.edit_message_text(f"✅ Глобальный процент совместимости установлен: {threshold}%", reply_markup=reply_markup)

        except (IndexError, ValueError):
            await query.edit_message_text("❌ Ошибка при установке процента")

    async def handle_sethrmatch_callback(self, query, callback_data):
        """Handle sethrmatch button clicks"""
        try:
            # Extract percentage from callback_data (format: sethrmatch_70)
            threshold_str = callback_data.split("_")[1]
            threshold = int(threshold_str)

            # Update HR personal threshold
            self.set_hr_match_threshold(query.from_user.id, threshold)

            keyboard = [[InlineKeyboardButton("⬅️ Назад в меню", callback_data="back")]]
            reply_markup = InlineKeyboardMarkup(keyboard)
            await query.edit_message_text(f"✅ Ваш персональный процент совместимости установлен: {threshold}%", reply_markup=reply_markup)

        except (IndexError, ValueError):
            await query.edit_message_text("❌ Ошибка при установке процента")

    async def show_main_menu(self, query, role):
        """Show main menu for user role"""
        if role == "admin":
            text = "Админ панель - выберите действие:"
            keyboard = [
                [InlineKeyboardButton("👥 Список HR", callback_data="listhr")],
                [InlineKeyboardButton("⚙️ Настройки процентов", callback_data="getmatchsettings")],
                [InlineKeyboardButton("📋 Справка команд", callback_data="help_admin")]
            ]
        elif role == "hr":
            text = "HR панель - выберите действие или загрузите файл:"
            keyboard = [
                [InlineKeyboardButton("📝 Добавить Вакансии", callback_data="upload_vacancy")],
                [InlineKeyboardButton("📋 Просмотр Вакансий", callback_data="view_vacancies")],
                [InlineKeyboardButton("📊 Настройки процентов", callback_data="getmatchsettings")],
                [InlineKeyboardButton("📋 Справка команд", callback_data="help_hr")]
            ]
        else:
            # Check if candidate is linked to a resume for voice interviews
            from ..database.crud import get_candidate_by_telegram_user
            linked_candidate = get_candidate_by_telegram_user(self.db, query.from_user.id)

            if linked_candidate:
                candidate_name = linked_candidate.full_name or f'Кандидат {linked_candidate.id}'
                text = f"Панель кандидата - выберите действие:\n\n"
                text += f"👤 Ваш профиль:\n"
                text += f"   📝 ФИО: {candidate_name}\n"
                text += f"   🆔 ID: {linked_candidate.id}\n"
                text += f"   📅 Создан: {linked_candidate.created_at.strftime('%d.%m.%Y %H:%M')}\n\n"
                text += "Доступные действия:"
                keyboard = [
                    [InlineKeyboardButton("🎤 Голосовые собеседования", callback_data="candidate_voice_interviews")],
                    [InlineKeyboardButton("💼 Доступные вакансии", callback_data="candidate_vacancies")],
                    [InlineKeyboardButton("📋 Справка команд", callback_data="help_candidate")]
                ]
            else:
                text = "Панель кандидата - выберите действие или загрузите резюме:"
                keyboard = [
                    [InlineKeyboardButton("💼 Доступные вакансии", callback_data="candidate_vacancies")],
                    [InlineKeyboardButton("📋 Справка команд", callback_data="help_candidate")]
                ]

        reply_markup = InlineKeyboardMarkup(keyboard)
        await query.edit_message_text(text, reply_markup=reply_markup)

    async def show_hr_list(self, query):
        """Show HR list with back button"""
        hr_users = get_users_by_role(self.db, "hr")
        if not hr_users:
            text = "📝 Список HR пуст"
        else:
            text = "👥 Список HR:\n\n"
            for i, user in enumerate(hr_users, 1):
                username = user.username or "неизвестно"
                first_name = user.first_name or ""
                last_name = user.last_name or ""
                name = f"{first_name} {last_name}".strip()
                text += f"{i}. @{username} ({name}) - ID: {user.id}\n"

        # Add hint for creating HR
        text += f"\n💡 Добавить HR: /addhr <@username или telegram_id>"

        keyboard = [[InlineKeyboardButton("⬅️ Назад", callback_data="back")]]
        reply_markup = InlineKeyboardMarkup(keyboard)
        await query.edit_message_text(text, reply_markup=reply_markup)

    async def show_match_settings(self, query, role):
        """Show match settings with back button"""
        text = "📊 Настройки процентов совместимости:\n\n"
        text += f"🌍 Глобальный процент: {self.get_candidate_match_threshold()}%\n"

        if role == "hr":
            hr_threshold = self.get_hr_match_threshold(query.from_user.id)
            text += f"👤 Ваш HR процент: {hr_threshold}%\n"

            if hr_threshold != self.get_candidate_match_threshold():
                text += f"ℹ️ Вы используете персональную настройку\n"
            else:
                text += f"ℹ️ Вы используете глобальную настройку\n"

        keyboard = [[InlineKeyboardButton("⬅️ Назад", callback_data="back")]]
        reply_markup = InlineKeyboardMarkup(keyboard)
        await query.edit_message_text(text, reply_markup=reply_markup)

    async def show_admin_help(self, query):
        """Show admin help with back button"""
        help_text = """📋 Команды администратора:

👥 Управление пользователями:
/addhr <@username или telegram_id> - добавить HR
/removehr <@username или telegram_id> - удалить HR
/listhr - список HR

⚙️ Настройки системы:
/setglobalmatch <процент> - установить глобальный процент совместимости
/stats - посмотреть статистику системы

📊 Информация:
/getmatchsettings - посмотреть настройки процентов
/vacancies - список доступных вакансий

🧪 Тестирование:
/testhr - назначить себе роль HR (тест)
/untesthr - снять с себя роль HR (вернуться к кандидату)"""

        keyboard = [[InlineKeyboardButton("⬅️ Назад", callback_data="back")]]
        reply_markup = InlineKeyboardMarkup(keyboard)
        await query.edit_message_text(help_text, reply_markup=reply_markup)

    async def show_hr_help(self, query):
        """Show HR help with back button"""
        help_text = """📋 Команды HR:

📝 Работа с вакансиями:
• "Добавить Вакансии" - загрузка новых вакансий (несколько файлов подряд)
• "Просмотр Вакансий" - управление существующими вакансиями
• /vacancies - просмотр списка вакансий

📄 Анализ резюме:
• В разделе "Просмотр Вакансий" → выберите вакансию → "Загрузить резюме"
• Резюме анализируется только для выбранной вакансии
• Все файлы обрабатываются с вашим персональным порогом

⚙️ Настройки:
/sethrmatch <процент> - установить персональный процент совместимости
/getmatchsettings - посмотреть настройки процентов

🧪 Тестирование:
/testhr - назначить себе роль HR (тест)
/untesthr - снять с себя роль HR (вернуться к кандидату)"""

        keyboard = [[InlineKeyboardButton("⬅️ Назад", callback_data="back")]]
        reply_markup = InlineKeyboardMarkup(keyboard)
        await query.edit_message_text(help_text, reply_markup=reply_markup)

    async def show_upload_vacancy_menu(self, query):
        """Show vacancy upload instructions"""
        user_id = query.from_user.id
        self.pending_actions[user_id] = "upload_vacancy"

        help_text = """📝 Добавление вакансий

Загружайте документы с описаниями вакансий в формате:
• PDF (.pdf)
• Word (.docx)
• Rich Text (.rtf)

📋 Что должно быть в документе:
• Название вакансии
• Описание обязанностей
• Требования к кандидату
• Условия работы
• Контактная информация

🤖 Бот автоматически:
• Сохранит вакансию в базу данных
• Присвоит уникальный ID
• Сделает вакансию доступной для кандидатов

⚡ После загрузки вакансия сразу станет доступна для анализа резюме кандидатов.

💡 Теперь загрузите файл(ы) с вакансией! Вы можете загрузить несколько файлов подряд."""

        keyboard = [
            [InlineKeyboardButton("⬅️ Назад в меню", callback_data="back")]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        await query.edit_message_text(help_text, reply_markup=reply_markup)

    async def show_upload_resume_menu(self, query):
        """Show resume upload instructions"""
        user_id = query.from_user.id
        self.pending_actions[user_id] = "upload_resume"

        help_text = """📄 Анализ резюме

Загружайте резюме кандидатов для анализа совместимости с вакансиями в формате:
• PDF (.pdf)
• Word (.docx)
• Rich Text (.rtf)

📊 Что получите в результате:
• Процент совместимости с каждой вакансией
• Подробный анализ совпадений
• Выделение ключевых навыков
• Рекомендации по вакансиям

🎯 Бот автоматически:
• Извлечет текст из документа
• Сравнит с требованиями всех вакансий
• Покажет топ-совпадений
• Использует ваш персональный порог совместимости

⚡ Поддерживается загрузка нескольких файлов подряд.

💡 Теперь загрузите резюме для анализа!"""

        keyboard = [
            [InlineKeyboardButton("⬅️ Назад в меню", callback_data="back")]
        ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        await query.edit_message_text(help_text, reply_markup=reply_markup)

    async def show_vacancies_list(self, query):
        """Show list of all vacancies with management options"""
        # Reload vacancies to get latest data
        self.vacancies = self.load_vacancies()

        if not self.vacancies["vacancies"]:
            text = "📋 У вас пока нет вакансий.\n\nЗагрузите вакансии через 'Добавить Вакансии'"
            keyboard = [[InlineKeyboardButton("⬅️ Назад в меню", callback_data="back")]]
            reply_markup = InlineKeyboardMarkup(keyboard)
            await query.edit_message_text(text, reply_markup=reply_markup)
            return

        text = "📋 Ваши вакансии:\n\n"
        keyboard = []

        for vacancy in self.vacancies["vacancies"]:
            # Add vacancy button
            keyboard.append([InlineKeyboardButton(
                f"📄 {vacancy['title'].capitalize()}",
                callback_data=f"vacancy_{vacancy['id']}"
            )])

        # Add back button
        keyboard.append([InlineKeyboardButton("⬅️ Назад в меню", callback_data="back")])

        reply_markup = InlineKeyboardMarkup(keyboard)
        await query.edit_message_text(text, reply_markup=reply_markup)

    async def show_vacancy_details(self, query, vacancy_id):
        """Show detailed vacancy information with close option"""
        # Find vacancy
        vacancy = next((v for v in self.vacancies["vacancies"] if v["id"] == vacancy_id), None)

        if not vacancy:
            await query.edit_message_text("❌ Вакансия не найдена")
            return

        # Get queue information
        from ..app.services.llm_queue import llm_queue
        queue_info = llm_queue.get_queue_info()

        text = f"📄 {vacancy['title'].capitalize()}\n\n"
        text += f"🆔 ID: {vacancy['id']}\n"

        # Add queue status for HR
        if queue_info['processing']:
            text += f"⚡ Система обработки: Активна\n"
        else:
            text += f"⏸️ Система обработки: Ожидание\n"

        text += f"📋 Очередь обработки: {queue_info['queue_size']} запросов\n"
        text += f"🔄 Активных обработок: {queue_info['active_requests']}\n\n"

        # Try to parse structured data from description
        try:
            structured_data = json.loads(vacancy['description_ru'])
        except (json.JSONDecodeError, TypeError):
            structured_data = {}

        # Display all fields for HR
        field_display_names = {
            'статус': '<b>Статус</b>',
            'название': '<b>Название</b>',
            'регион': '<b>Регион</b>',
            'город': '<b>Город</b>',
            'адрес': '<b>Адрес</b>',
            'тип_трудового': '<b>Тип трудового</b>',
            'тип_занятости': '<b>Тип занятости</b>',
            'график_работы': '<b>График работы</b>',
            'доход_руб_мес': '<b>Доход (руб/мес)</b>',
            'оклад_мин_руб_мес': '<b>Оклад мин. (руб/мес)</b>',
            'оклад_макс_руб_мес': '<b>Оклад макс. (руб/мес)</b>',
            'годовая_премия_%': '<b>Годовая премия (%)</b>',
            'тип_премирования': '<b>Тип премирования</b>',
            'обязанности': '<b>Обязанности</b>',
            'требования': '<b>Требования</b>',
            'уровень_образования': '<b>Уровень образования</b>',
            'опыт_работы': '<b>Опыт работы</b>',
            'знание_специальных_программ': '<b>Знание специальных программ</b>',
            'навыки_работы_на_компьютере': '<b>Навыки работы на компьютере</b>',
            'знание_иностранных_языков': '<b>Знание иностранных языков</b>',
            'уровень_владения_языка': '<b>Уровень владения языка</b>',
            'командировки': '<b>Командировки</b>',
            'дополнительная_информация': '<b>Дополнительная информация</b>'
        }

        for field_key, display_name in field_display_names.items():
            value = structured_data.get(field_key)
            if value and value != "None" and str(value).strip():
                if field_key in ['обязанности', 'требования']:
                    # Add line break for long text
                    text += f"{display_name}\n{value}\n\n"
                else:
                    text += f"{display_name}: {value}\n"

        # Fallback to requirements if no structured data
        if not structured_data and vacancy.get('requirements_ru'):
            text += f"\n📋 Требования:\n"
            for req in vacancy['requirements_ru'][:5]:  # Show first 5 requirements
                text += f"• {req}\n"
            if len(vacancy['requirements_ru']) > 5:
                text += f"... и ещё {len(vacancy['requirements_ru']) - 5} требований"

        # Add candidates section
        from ..database.crud import get_matching_results_by_vacancy
        matching_results = get_matching_results_by_vacancy(self.db, vacancy_id)

        # Initialize keyboard
        keyboard = []

        if matching_results:
            text += f"\n👥 Кандидаты ({len(matching_results)}):\n\n"
            for i, result in enumerate(matching_results, 1):
                candidate_name = result.candidate.full_name or f"Кандидат {result.candidate_id}"
                percentage = result.match_percentage or 0
                stage_icon = "📄" if result.stage == "file_matching" else "🎤"
                status_icon = "⏳" if result.status == "processing" else "✅" if result.status == "completed" else "❌"

                text += f"{i}. {candidate_name}\n"
                text += f"   {stage_icon} {result.stage.replace('_', ' ').title()}\n"
                text += f"   📊 {percentage:.1f}% соответствие {status_icon}\n\n"

                # Add button for this candidate
                # Remove "candidate_" prefix if present to avoid double prefix
                clean_candidate_id = result.candidate_id
                if clean_candidate_id.startswith("candidate_"):
                    clean_candidate_id = clean_candidate_id[10:]  # Remove "candidate_" prefix

                keyboard.append([InlineKeyboardButton(
                    f"👤 {candidate_name} ({percentage:.1f}%)",
                    callback_data=f"candidate_{clean_candidate_id}###{vacancy_id}"
                )])

        # Add main action buttons
        keyboard.extend([
            [InlineKeyboardButton("📤 Загрузить резюме", callback_data=f"upload_resume_{vacancy_id}")],
            [InlineKeyboardButton("❌ Закрыть вакансию", callback_data=f"close_vacancy_{vacancy_id}")],
            [InlineKeyboardButton("⬅️ Назад к списку", callback_data="view_vacancies")]
        ])

        reply_markup = InlineKeyboardMarkup(keyboard)
        await query.edit_message_text(text, reply_markup=reply_markup, parse_mode='HTML')

    async def show_upload_resume_for_vacancy(self, query, vacancy_id):
        """Show upload resume instructions for specific vacancy"""
        # Find vacancy
        vacancy = next((v for v in self.vacancies["vacancies"] if v["id"] == vacancy_id), None)

        if not vacancy:
            await query.edit_message_text("❌ Вакансия не найдена")
            return

        # Set pending action for this user
        user_id = query.from_user.id
        self.pending_actions[user_id] = {
            "action": "upload_resume_for_vacancy",
            "vacancy_id": vacancy_id
        }

        text = f"📤 Загрузка резюме для вакансии\n\n"
        text += f"🎯 <b>{vacancy['title'].capitalize()}</b>\n\n"
        text += "📋 Инструкции:\n"
        text += "1. Отправьте файл резюме (DOCX, PDF, RTF)\n"
        text += "2. Резюме будет автоматически обработано через ИИ\n"
        text += "3. Результаты матчинга появятся в списке кандидатов\n\n"
        text += "⚡ Поддерживаемые форматы: DOCX, PDF, RTF\n"
        text += "⏱️ Обработка может занять несколько минут"

        keyboard = [
            [InlineKeyboardButton("⬅️ Назад к вакансии", callback_data=f"vacancy_{vacancy_id}")]
        ]

        reply_markup = InlineKeyboardMarkup(keyboard)
        await query.edit_message_text(text, reply_markup=reply_markup, parse_mode='HTML')

    async def handle_resume_upload_for_vacancy(self, update: Update, text: str, file_name: str, vacancy_id: str):
        """Handle resume upload for specific vacancy with LLM matching"""
        try:
            from ..database.crud import create_candidate, create_matching_result, get_vacancy
            from ..app.services.llm_queue import llm_queue, LLMRequest
            import uuid

            # Generate IDs
            candidate_id = f"candidate_{uuid.uuid4().hex[:8]}"
            matching_id = f"matching_{uuid.uuid4().hex[:8]}"

            # Get vacancy info
            vacancy = get_vacancy(self.db, vacancy_id)
            if not vacancy:
                await update.message.reply_text("❌ Вакансия не найдена")
                return

            # Save resume file to server
            import os
            import hashlib
            resume_file_path = None
            file_hash = None

            if hasattr(update.message, 'document') and update.message.document:
                # Get file from Telegram
                file = await update.message.document.get_file()

                # Download file content to calculate hash
                file_content = await file.download_as_bytearray()
                file_hash = hashlib.sha256(file_content).hexdigest()

                # Check if file with this hash already exists
                file_extension = os.path.splitext(file_name)[1] or '.txt'
                potential_file_path = f"uploads/resumes/{file_hash}{file_extension}"

                if os.path.exists(potential_file_path):
                    # File already exists, use existing path
                    resume_file_path = potential_file_path
                    print(f"Resume file already exists: {resume_file_path}")
                else:
                    # Save new file with hash-based name
                    resume_file_path = potential_file_path
                    with open(resume_file_path, 'wb') as f:
                        f.write(file_content)
                    print(f"Saved new resume file: {resume_file_path}")

            # Create candidate in database
            user_id = update.effective_user.id
            candidate = create_candidate(
                db=self.db,
                candidate_id=candidate_id,
                resume_text=text,
                resume_file_path=resume_file_path,
                created_by=user_id
            )

            # Create matching result
            matching_result = create_matching_result(
                db=self.db,
                matching_id=matching_id,
                candidate_id=candidate_id,
                vacancy_id=vacancy_id,
                stage="file_matching"
            )

            # Prepare vacancy data for LLM
            vacancy_text = vacancy.description
            vacancy_requirements = []
            if vacancy.requirements:
                try:
                    requirements_data = json.loads(vacancy.requirements)
                    vacancy_requirements = requirements_data if isinstance(requirements_data, list) else []
                except:
                    vacancy_requirements = []

            # Create LLM request
            llm_request = LLMRequest(
                matching_id=matching_id,
                candidate_text=text,
                vacancy_text=vacancy_text,
                vacancy_requirements=vacancy_requirements,
                user_id=user_id,
                vacancy_title=vacancy.title,
                candidate_id=candidate_id,
                vacancy_id=vacancy_id
            )

            # Add to queue
            await llm_queue.add_request(llm_request)

            # Start processing if not already started
            await llm_queue.start_processing()

            # Get queue information
            queue_info = llm_queue.get_queue_info()
            request_position = llm_queue.get_request_position(matching_id)

            # Send confirmation with return button
            keyboard = [
                [InlineKeyboardButton("⬅️ Вернуться к вакансии", callback_data=f"vacancy_{vacancy_id}")]
            ]
            reply_markup = InlineKeyboardMarkup(keyboard)

            queue_message = ""
            if request_position == 0:
                queue_message = f"🔄 Обрабатывается прямо сейчас"
            else:
                queue_message = f"📋 Позиция в очереди: {request_position}\n"
                queue_message += f"⏳ Запросов в очереди: {queue_info['queue_size']}\n"
                queue_message += f"⚡ Активных обработок: {queue_info['active_requests']}"

            await update.message.reply_text(
                f"✅ Резюме принято для обработки!\n\n"
                f"🎯 Вакансия: {vacancy.title.capitalize()}\n"
                f"👤 Кандидат ID: {candidate_id}\n"
                f"📊 Матчинг ID: {matching_id}\n\n"
                f"⏳ Резюме добавлено в очередь на анализ через ИИ\n"
                f"{queue_message}\n\n"
                f"📋 Результаты появятся в списке кандидатов вакансии",
                reply_markup=reply_markup
            )

        except Exception as e:
            print(f"Error handling resume upload: {e}")
            await update.message.reply_text(f"❌ Ошибка при обработке резюме: {str(e)}")

    async def show_candidate_details(self, query, candidate_id, vacancy_id=None):
        """Show detailed candidate information with matching results for specific vacancy"""
        try:
            from ..database.crud import get_candidate, get_matching_results_by_candidate

            candidate = get_candidate(self.db, candidate_id)
            if not candidate:
                await query.edit_message_text("❌ Кандидат не найден")
                return

            # Refresh candidate data
            candidate = get_candidate(self.db, candidate_id)

            # Get matching results for this candidate
            if vacancy_id:
                # Get only matching result for specific vacancy
                from ..database.crud import get_matching_result_by_candidate_and_vacancy
                matching_result = get_matching_result_by_candidate_and_vacancy(self.db, candidate_id, vacancy_id)
                matching_results = [matching_result] if matching_result else []
            else:
                # Get all matching results for this candidate (fallback)
                matching_results = get_matching_results_by_candidate(self.db, candidate_id)

            # Determine display name
            if candidate.full_name and candidate.full_name.strip():
                display_name = candidate.full_name
            else:
                display_name = f"Кандидат {candidate_id}"

            text = f"👤 <b>{display_name}</b>\n\n"
            text += f"🆔 ID: {candidate_id}\n"

            if vacancy_id:
                # Get vacancy title for header
                from ..database.models import Vacancy as VacancyModel
                vacancy_obj = self.db.query(VacancyModel).filter(VacancyModel.id == vacancy_id).first()
                if vacancy_obj:
                    text += f"🏢 Вакансия: {vacancy_obj.title}\n"

            if candidate.full_name and candidate.full_name.strip():
                text += f"📝 ФИО: {candidate.full_name}\n"

            # Handle contacts
            if candidate.contacts:
                try:
                    contacts = json.loads(candidate.contacts)
                    if contacts.get("phone"):
                        text += f"📞 Телефон: {contacts['phone']}\n"
                    if contacts.get("email"):
                        text += f"📧 Email: {contacts['email']}\n"
                    # If contacts exist but no phone/email, show message
                    if not contacts.get("phone") and not contacts.get("email"):
                        text += f"📞 Контакты: Не указаны в резюме\n"
                except:
                    text += f"📞 Контакты: Ошибка чтения данных\n"
            else:
                text += f"📞 Контакты: Не указаны в резюме\n"

            text += f"📅 Создан: {candidate.created_at.strftime('%d.%m.%Y %H:%M')}\n"

            # Show Telegram link status
            if candidate.telegram_user_id:
                telegram_info = "Привязан"
                if candidate.telegram_username:
                    telegram_info += f" (@{candidate.telegram_username})"
                else:
                    # Show Telegram ID without link since tg://user?id= doesn't work without username
                    telegram_info += f" (ID: {candidate.telegram_user_id})"
                text += f"🔗 Telegram: {telegram_info}\n"

            text += "\n"

            # Show matching results
            if matching_results:
                if vacancy_id:
                    text += f"📊 Матчинг с выбранной вакансией:\n\n"
                else:
                    text += f"📊 Результаты матчинга ({len(matching_results)}):\n\n"
                keyboard = []

                for result in matching_results:
                    vacancy_title = result.vacancy.title.capitalize()
                    percentage = result.match_percentage or 0
                    stage_icon = "📄" if result.stage == "file_matching" else "🎤"
                    status_icon = "⏳" if result.status == "processing" else "✅" if result.status == "completed" else "❌"

                    text += f"🎯 <b>{vacancy_title}</b>\n"
                    text += f"   {stage_icon} Стадия: {result.stage.replace('_', ' ').title()}\n"
                    text += f"   📊 Соответствие: {percentage:.1f}% {status_icon}\n"

                    if result.analysis_text:
                        text += f"   📝 Анализ: {result.analysis_text[:100]}...\n"

                    text += "\n"

                    # Add buttons for this matching result
                    button_row = []
                    if result.voice_analysis_file_id:
                        button_row.append(InlineKeyboardButton(
                            "🎤 Скачать голосовой анализ",
                            callback_data=f"download_voice_{result.id}"
                        ))

                    if button_row:
                        keyboard.append(button_row)

                    # Add button for next stage if eligible (only for HR)
                    if result.stage == "file_matching" and result.status == "completed" and percentage >= 30:
                        # Only show referral link generation if candidate is not yet linked
                        if not candidate.telegram_user_id:
                            # Add button to generate referral link for HR
                            keyboard.append([InlineKeyboardButton(
                                f"🔗 Сгенерировать ссылку для кандидата",
                                callback_data=f"generate_referral_{candidate_id}"
                            )])

                # Add download resume button if file exists
                if candidate.resume_file_path and os.path.exists(candidate.resume_file_path):
                    keyboard.append([InlineKeyboardButton(
                        "📄 Скачать резюме",
                        callback_data=f"download_resume_{candidate_id}"
                    )])

                # Add download analysis buttons for completed matching results
                for result in matching_results:
                    if (result.analysis_file_id or result.analysis_file_path) and result.status == "completed":
                        keyboard.append([InlineKeyboardButton(
                            "📄 Скачать анализ матчинга",
                            callback_data=f"download_analysis_{result.id}"
                        )])

                # Add delete candidate button
                keyboard.append([InlineKeyboardButton(
                    "🗑️ Удалить кандидата",
                    callback_data=f"delete_candidate_{candidate_id}"
                )])

                # Add navigation buttons
                if vacancy_id:
                    # Use the passed vacancy_id
                    keyboard.append([InlineKeyboardButton("⬅️ Вернуться к вакансии", callback_data=f"vacancy_{vacancy_id}")])
                elif matching_results:
                    # Fallback to first matching result
                    first_vacancy_id = matching_results[0].vacancy_id
                    keyboard.append([InlineKeyboardButton("⬅️ Вернуться к вакансии", callback_data=f"vacancy_{first_vacancy_id}")])
                else:
                    # No vacancy info available
                    keyboard.append([InlineKeyboardButton("⬅️ Назад к вакансиям", callback_data="view_vacancies")])

                reply_markup = InlineKeyboardMarkup(keyboard)
                await query.edit_message_text(text, reply_markup=reply_markup, parse_mode='HTML')
            else:
                keyboard = []
                # Add download resume button if file exists
                if candidate.resume_file_path and os.path.exists(candidate.resume_file_path):
                    keyboard.append([InlineKeyboardButton(
                        "📄 Скачать резюме",
                        callback_data=f"download_resume_{candidate_id}"
                    )])

                keyboard.extend([
                    [InlineKeyboardButton("🗑️ Удалить кандидата", callback_data=f"delete_candidate_{candidate_id}")],
                    [InlineKeyboardButton("⬅️ Назад к вакансиям", callback_data="view_vacancies")]
                ])
                reply_markup = InlineKeyboardMarkup(keyboard)
                await query.edit_message_text(text, reply_markup=reply_markup, parse_mode='HTML')

        except Exception as e:
            print(f"Error showing candidate details: {e}")
            await query.edit_message_text(f"❌ Ошибка при загрузке данных кандидата: {str(e)}")

    async def close_vacancy(self, query, vacancy_id):
        """Close/delete a vacancy"""
        try:
            # Delete from database
            success = delete_vacancy(self.db, vacancy_id)

            if success:
                # Reload vacancies
                self.vacancies = self.load_vacancies()

                text = f"✅ Вакансия успешно закрыта и удалена из базы данных\n\n"
                text += f"🗑️ Удалены связанные данные:\n"
                text += f"• Результаты матчинга кандидатов\n"
                text += f"• Файлы анализа резюме\n"
                text += f"• Сессии собеседований\n"
                text += f"• Реферальные коды для приглашений\n"
                text += f"• Назначения голосовых собеседований"
                keyboard = [[InlineKeyboardButton("⬅️ Назад к списку", callback_data="view_vacancies")]]
                reply_markup = InlineKeyboardMarkup(keyboard)
                await query.edit_message_text(text, reply_markup=reply_markup)
            else:
                await query.edit_message_text("❌ Ошибка при закрытии вакансии")

        except Exception as e:
            await query.edit_message_text(f"❌ Ошибка: {str(e)}")

    async def delete_candidate(self, query, candidate_id):
        """Delete candidate and all related data"""
        try:
            # Delete from database
            success = delete_candidate(self.db, candidate_id)

            if success:
                text = f"✅ Кандидат успешно удален из базы данных\n\n"
                text += f"🆔 ID кандидата: {candidate_id}\n"
                text += f"🗑️ Удалены все связанные результаты матчинга"

                keyboard = [[InlineKeyboardButton("⬅️ Назад к вакансиям", callback_data="view_vacancies")]]
                reply_markup = InlineKeyboardMarkup(keyboard)
                await query.edit_message_text(text, reply_markup=reply_markup)
            else:
                await query.edit_message_text("❌ Ошибка при удалении кандидата")

        except Exception as e:
            await query.edit_message_text(f"❌ Ошибка: {str(e)}")

    async def download_resume(self, query, candidate_id):
        """Download candidate's resume file"""
        try:
            from ..database.crud import get_candidate, get_matching_results_by_candidate

            candidate = get_candidate(self.db, candidate_id)
            if not candidate:
                await query.edit_message_text("❌ Кандидат не найден")
                return

            if not candidate.resume_file_path or not os.path.exists(candidate.resume_file_path):
                await query.edit_message_text("❌ Файл резюме не найден")
                return

            # Get vacancy_id from first matching result
            matching_results = get_matching_results_by_candidate(self.db, candidate_id)
            vacancy_id = matching_results[0].vacancy_id if matching_results else None

            # Send the file to user
            with open(candidate.resume_file_path, 'rb') as file:
                await query.message.reply_document(
                    document=file,
                    filename=f"resume_{candidate_id}_{os.path.basename(candidate.resume_file_path)}",
                    caption=f"📄 Резюме кандидата {candidate.full_name or candidate_id}"
                )

            # Send navigation message with back button
            if vacancy_id:
                from telegram import InlineKeyboardMarkup, InlineKeyboardButton
                keyboard = InlineKeyboardMarkup([
                    [InlineKeyboardButton("⬅️ Вернуться к вакансии", callback_data=f"vacancy_{vacancy_id}")]
                ])
                await query.message.reply_text(
                    "Файл отправлен выше ⬆️",
                    reply_markup=keyboard
                )

        except Exception as e:
            await query.edit_message_text(f"❌ Ошибка при скачивании резюме: {str(e)}")

    async def download_analysis(self, query, matching_id):
        """Download matching analysis file (DOCX preferred for HR)"""
        try:
            from ..database.crud import get_matching_result
            import json

            matching_result = get_matching_result(self.db, matching_id)
            if not matching_result:
                await query.edit_message_text("❌ Результат матчинга не найден")
                return

            file_path = None
            file_ext = '.docx'
            filename = f"analysis_{matching_id}.docx"

            # Try to parse file paths from analysis_text (new format with both DOCX and TXT)
            if matching_result.analysis_text:
                try:
                    file_paths = json.loads(matching_result.analysis_text)
                    if isinstance(file_paths, dict) and 'docx' in file_paths:
                        # New format: prefer DOCX for HR download
                        docx_path = file_paths.get('docx')
                        if docx_path and os.path.exists(docx_path):
                            file_path = docx_path
                            file_ext = '.docx'
                            filename = f"analysis_{matching_id}.docx"
                        else:
                            # Fallback to TXT if DOCX not found
                            txt_path = file_paths.get('txt')
                            if txt_path and os.path.exists(txt_path):
                                file_path = txt_path
                                file_ext = '.txt'
                                filename = f"analysis_{matching_id}.txt"
                except (json.JSONDecodeError, TypeError):
                    # If JSON parsing fails, fall back to old logic
                    pass

            # Fallback to old logic: use analysis_file_path
            if not file_path and matching_result.analysis_file_path:
                if os.path.exists(matching_result.analysis_file_path):
                    file_path = matching_result.analysis_file_path
                    file_ext = os.path.splitext(matching_result.analysis_file_path)[1] or '.docx'
                    filename = f"analysis_{matching_id}{file_ext}"
                else:
                    # Try to find TXT file with same name
                    txt_path = matching_result.analysis_file_path.replace('.docx', '.txt')
                    if os.path.exists(txt_path):
                        file_path = txt_path
                        file_ext = '.txt'
                        filename = f"analysis_{matching_id}.txt"

            # Send file if found
            if file_path:
                with open(file_path, 'rb') as file:
                    await query.message.reply_document(
                        document=file,
                        filename=filename,
                        caption=f"📄 Анализ матчинга: {matching_result.candidate.full_name or matching_result.candidate_id}"
                    )

                # Send navigation message with back button
                from telegram import InlineKeyboardMarkup, InlineKeyboardButton
                keyboard = InlineKeyboardMarkup([
                    [InlineKeyboardButton("⬅️ Вернуться к вакансии", callback_data=f"vacancy_{matching_result.vacancy_id}")]
                ])
                await query.message.reply_text(
                    "Файл отправлен выше ⬆️",
                    reply_markup=keyboard
                )
                return

            # Fallback to Telegram file ID
            if matching_result.analysis_file_id:
                try:
                    await query.message.reply_document(
                        document=matching_result.analysis_file_id,
                        caption=f"📄 Анализ матчинга: {matching_result.candidate.full_name or matching_result.candidate_id}"
                    )

                    # Send navigation message with back button
                    from telegram import InlineKeyboardMarkup, InlineKeyboardButton
                    keyboard = InlineKeyboardMarkup([
                        [InlineKeyboardButton("⬅️ Вернуться к вакансии", callback_data=f"vacancy_{matching_result.vacancy_id}")]
                    ])
                    await query.message.reply_text(
                        "Файл отправлен выше ⬆️",
                        reply_markup=keyboard
                    )
                    return
                except Exception as e:
                    print(f"Error downloading from Telegram: {e}")

            await query.edit_message_text("❌ Файл анализа не найден")

        except Exception as e:
            await query.edit_message_text(f"❌ Ошибка при скачивании анализа: {str(e)}")


    async def generate_referral_link(self, query, candidate_id):
        """Generate and send referral link for candidate"""
        try:
            from ..database.crud import get_candidate

            candidate = get_candidate(self.db, candidate_id)
            if not candidate:
                await query.edit_message_text("❌ Кандидат не найден")
                return

            if not candidate.referral_code:
                await query.edit_message_text("❌ Реферальный код не найден")
                return

            # Get bot username from environment or use default
            bot_username = os.getenv("TELEGRAM_BOT_USERNAME", "your_bot_username")

            # Generate referral link
            referral_link = f"https://t.me/{bot_username}?start={candidate.referral_code}"

            message = f"""🔗 <b>Реферальная ссылка для кандидата</b>

👤 <b>Кандидат:</b> {candidate.full_name or f"Кандидат {candidate_id}"}
🆔 <b>ID:</b> {candidate_id}

📋 <b>Ссылка для кандидата:</b>
<code>{referral_link}</code>

<i>Отправьте эту ссылку кандидату. При переходе по ней кандидат сможет связать свой Telegram аккаунт с резюме и получить доступ к голосовому собеседованию.</i>

⚠️ <b>Важно:</b> Каждый реферальный код можно использовать только один раз."""

            # Create keyboard with back button only
            keyboard = InlineKeyboardMarkup([
                [InlineKeyboardButton("⬅️ Назад к кандидату", callback_data=f"candidate_{candidate_id}")]
            ])

            await query.edit_message_text(message, reply_markup=keyboard, parse_mode='HTML')

        except Exception as e:
            await query.edit_message_text(f"❌ Ошибка при генерации ссылки: {str(e)}")

    async def start_voice_interview(self, query, vacancy_id=None):
        """Start voice interview for candidate"""
        try:
            from ..database.crud import get_candidate_by_telegram_user, get_vacancy, get_matching_result_by_candidate_and_vacancy

            candidate = get_candidate_by_telegram_user(self.db, query.from_user.id)
            if not candidate:
                await query.edit_message_text("❌ Ваш профиль не связан с резюме")
                return

            # Get vacancy and matching result
            vacancy = None
            matching_result = None
            if vacancy_id:
                vacancy = get_vacancy(self.db, vacancy_id)
                if vacancy:
                    # Find matching result for this candidate and vacancy
                    matching_result = get_matching_result_by_candidate_and_vacancy(self.db, candidate.id, vacancy.id)

            if not matching_result:
                await query.edit_message_text("❌ Не найдены результаты матчинга для этой вакансии")
                return

            vacancy_title = f" по вакансии '{vacancy.title.capitalize()}'" if vacancy else ""

            # Create voice interview session
            session_id = await self.voice_interview_service.start_interview(
                candidate.id, vacancy_id, matching_result.id
            )

            if not session_id:
                await query.edit_message_text("❌ Не удалось создать сессию собеседования")
                return

            # Send welcome video message first
            welcome_video_path = "videos/welcome.mp4"
            if os.path.exists(welcome_video_path):
                try:
                    with open(welcome_video_path, "rb") as video_file:
                        await query.message.reply_video_note(
                            video_note=video_file,
                            duration=12  # Video duration in seconds
                        )
                    print("✅ Приветственное видео отправлено")
                except Exception as e:
                    print(f"❌ Ошибка отправки приветственного видео: {e}")

            # Show voice interview interface
            message = f"""🎤 <b>Голосовое собеседование{vacancy_title}</b>

👤 Кандидат: {candidate.full_name or f'Кандидат {candidate.id}'}

<i>Я отправила вам приветственное сообщение. Когда будете готовы начать собеседование, просто скажите "готов" или нажмите кнопку ниже.</i>

Вы можете:
• Записывать голосовые ответы на вопросы
• Отвечать текстовыми сообщениями
• Получать обратную связь от ИИ
• Проходить структурированное интервью

⚠️ <b>Правила:</b>
• Избегайте нецензурной лексики
• Отвечайте честно и по существу
• Собеседование может быть завершено автоматически"""

            keyboard = InlineKeyboardMarkup([
                [InlineKeyboardButton("✅ Готов начать", callback_data=f"voice_ready_{session_id}")],
                [InlineKeyboardButton("❌ Отменить", callback_data="candidate_vacancies")]
            ])

            await query.edit_message_text(message, reply_markup=keyboard, parse_mode='HTML')

        except Exception as e:
            logger.error(f"Error starting voice interview: {e}")
            await query.edit_message_text(f"❌ Ошибка: {str(e)}")

    async def handle_voice_ready(self, query, session_id=None):
        """Handle when candidate is ready to start voice interview"""
        try:
            # Send immediate feedback to user
            await query.answer("⏳ Начинаю генерацию первого вопроса...")

            # Send a visible message to user about waiting
            wait_message = await query.message.reply_text(
                "⏳ <b>Подождите пожалуйста!</b>\n\n"
                "🤖 Генерирую первый вопрос собеседования...\n"
                "🎤 Готовлю голосовое сообщение...\n"
                "📹 Создаю видео-ответ...\n\n"
                "<i>Это займет 10-15 секунд</i>",
                parse_mode='HTML'
            )

            # session_id is passed instead of vacancy_id now
            if not session_id:
                await wait_message.edit_text("❌ Ошибка: сессия не найдена")
                return

            # Get session info
            session_info = self.voice_interview_service.get_session_status(session_id)
            if not session_info:
                await wait_message.edit_text("❌ Сессия собеседования не найдена")
                return

            # Start the actual interview by generating first question
            result = await self.voice_interview_service.process_text_message(
                session_id, query.from_user.id, "готов"
            )

            # Delete the wait message since we have the result
            try:
                await wait_message.delete()
            except Exception:
                pass  # Message might already be deleted

            # Send response based on result
            if result.get("status") == "success":
                # Get question text from result
                question = result.get("question", "Первый вопрос...")

                # Send video response with first question
                video_path = result.get("video_path")
                if video_path and os.path.exists(video_path):
                    # First send the video
                    with open(video_path, "rb") as video_file:
                        await query.message.reply_video_note(
                            video_note=video_file,
                            duration=12
                        )

                    # Then show interview controls
                    message = f"""🎤 <b>Собеседование начато!</b>

<i>Первый вопрос: {question}
Теперь вы можете:</i>

• Отвечать голосом (запишите сообщение)
• Отвечать текстом (напишите ответ)
• Я буду задавать следующие вопросы автоматически

⚠️ <b>Напоминание:</b> Собеседование может длиться 8-12 вопросов"""

                    keyboard = InlineKeyboardMarkup([
                        [InlineKeyboardButton("⏸️ Пауза", callback_data=f"pause_interview_{session_id}")],
                        [InlineKeyboardButton("❌ Завершить", callback_data=f"end_interview_{session_id}")]
                    ])

                    await query.message.reply_text(message, reply_markup=keyboard, parse_mode='HTML')
                else:
                    # Fallback to text
                    message = f"""🎤 <b>Собеседование начато!</b>

{question}

<i>Отвечайте голосом или текстом</i>"""

                    keyboard = InlineKeyboardMarkup([
                        [InlineKeyboardButton("⏸️ Пауза", callback_data=f"pause_interview_{session_id}")],
                        [InlineKeyboardButton("❌ Завершить", callback_data=f"end_interview_{session_id}")]
                    ])

                    await query.edit_message_text(message, reply_markup=keyboard, parse_mode='HTML')
            else:
                try:
                    await wait_message.edit_text("❌ Не удалось начать собеседование")
                except Exception:
                    await query.edit_message_text("❌ Не удалось начать собеседование")

        except Exception as e:
            logger.error(f"Error in handle_voice_ready: {e}")
            try:
                await wait_message.edit_text(f"❌ Ошибка: {str(e)}")
            except Exception:
                await query.edit_message_text(f"❌ Ошибка: {str(e)}")

    async def ask_interview_question(self, query, session_id=None):
        """Ask next interview question using voice interview service"""
        try:
            if not session_id:
                await query.edit_message_text("❌ Сессия не найдена")
                return

            # Generate next question using the service
            result = await self.voice_interview_service.process_text_message(
                session_id, query.from_user.id, "следующий вопрос"
            )

            # Send response
            await self._send_voice_interview_response(query, result)

        except Exception as e:
            logger.error(f"Error in ask_interview_question: {e}")
            await query.edit_message_text(f"❌ Ошибка: {str(e)}")

    async def pause_interview(self, query, session_id=None):
        """Pause the interview"""
        try:
            if not session_id:
                await query.edit_message_text("❌ Сессия не найдена")
                return

            # Update session status to paused
            from ..database.crud import update_voice_session_status
            update_voice_session_status(self.db, session_id, "paused")

            message = """⏸️ <b>Собеседование приостановлено</b>

<i>Вы можете продолжить в любое удобное время.</i>

Что вы хотите сделать?"""

            keyboard = InlineKeyboardMarkup([
                [InlineKeyboardButton("▶️ Продолжить", callback_data=f"ask_question_{session_id}")],
                [InlineKeyboardButton("❌ Завершить", callback_data=f"end_interview_{session_id}")]
            ])

            await query.edit_message_text(message, reply_markup=keyboard, parse_mode='HTML')

        except Exception as e:
            logger.error(f"Error pausing interview: {e}")
            await query.edit_message_text(f"❌ Ошибка: {str(e)}")

    async def end_interview(self, query, session_id=None):
        """End the interview"""
        try:
            if session_id:
                # Complete the interview session
                result = await self.voice_interview_service.process_text_message(
                    session_id, query.from_user.id, "завершить собеседование"
                )
                # Send completion response
                await self._send_voice_interview_response(query, result)
            else:
                # Simple end without session
                message = """✅ <b>Собеседование завершено!</b>

<i>Спасибо за участие! Результаты будут обработаны и вы получите обратную связь.</i>

Что вы хотите сделать дальше?"""

                keyboard = InlineKeyboardMarkup([
                    [InlineKeyboardButton("🏠 Главное меню", callback_data="candidate_vacancies")],
                    [InlineKeyboardButton("👤 Мой профиль", callback_data="candidate_profile")]
                ])

                await query.edit_message_text(message, reply_markup=keyboard, parse_mode='HTML')

        except Exception as e:
            logger.error(f"Error ending interview: {e}")
            await query.edit_message_text(f"❌ Ошибка: {str(e)}")

    async def show_candidate_profile(self, query, candidate_id):
        """Show candidate profile for linked user"""
        try:
            from ..database.crud import get_candidate

            candidate = get_candidate(self.db, candidate_id)
            if not candidate:
                await query.edit_message_text("❌ Кандидат не найден")
                return

            # Verify this candidate belongs to current user
            if candidate.telegram_user_id != query.from_user.id:
                await query.edit_message_text("❌ Доступ запрещен")
                return

            message = f"""👤 <b>Мой профиль</b>

🆔 ID: {candidate_id}
📝 ФИО: {candidate.full_name or 'Не указано'}

📅 Создан: {candidate.created_at.strftime('%d.%m.%Y %H:%M')}

<i>Это ваше резюме, загруженное для анализа вакансий.</i>

💡 Для просмотра доступных собеседований перейдите в раздел '🎤 Голосовые собеседования'."""

            keyboard = InlineKeyboardMarkup([
                [InlineKeyboardButton("🎤 Голосовые собеседования", callback_data="candidate_voice_interviews")],
                [InlineKeyboardButton("⬅️ Назад", callback_data="back")]
            ])

            await query.edit_message_text(message, reply_markup=keyboard, parse_mode='HTML')

        except Exception as e:
            await query.edit_message_text(f"❌ Ошибка: {str(e)}")

    async def show_candidate_help(self, query):
        """Show candidate help with back button"""
        help_text = """📋 Возможности кандидата:

📄 Работа с резюме:
Загружайте ваше резюме в формате PDF, DOCX или RTF для анализа совместимости с вакансиями

💼 Вакансии:
Используйте кнопку "Просмотр Вакансий" в меню для просмотра доступных позиций

📊 Информация:
/getmatchsettings - посмотреть настройки процентов

🧪 Тестирование:
/testhr - назначить себе роль HR (тест)
/untesthr - снять с себя роль HR (вернуться к кандидату)"""

        keyboard = [[InlineKeyboardButton("⬅️ Назад", callback_data="back")]]
        reply_markup = InlineKeyboardMarkup(keyboard)
        await query.edit_message_text(help_text, reply_markup=reply_markup)

    async def testhr_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Test command to assign HR role"""
        user = update.effective_user

        # Create user if not exists
        db_user = get_user(self.db, user.id)
        if not db_user:
            create_user(self.db, user.id, user.username, user.first_name, user.last_name)

        # Update role to HR
        update_user_role(self.db, user.id, "hr")

        keyboard = [[InlineKeyboardButton("⬅️ Назад в меню", callback_data="back")]]
        reply_markup = InlineKeyboardMarkup(keyboard)
        await update.message.reply_text("✅ Вам назначена роль HR для тестирования!", reply_markup=reply_markup)

    async def untesthr_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Test command to remove HR role"""
        user = update.effective_user

        # Check if user exists
        db_user = get_user(self.db, user.id)
        if not db_user:
            await update.message.reply_text("❌ Сначала используйте /start")
            return

        # Check if user is HR
        if db_user.role != "hr":
            await update.message.reply_text("❌ У вас нет роли HR для снятия")
            return

        # Update role to candidate
        update_user_role(self.db, user.id, "candidate")

        keyboard = [[InlineKeyboardButton("⬅️ Назад в меню", callback_data="back")]]
        reply_markup = InlineKeyboardMarkup(keyboard)
        await update.message.reply_text("✅ Роль HR снята, теперь вы кандидат!", reply_markup=reply_markup)

    async def addhr_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Admin command to add HR"""
        user = update.effective_user
        if not self.is_admin(user.id):
            await update.message.reply_text("❌ У вас нет прав администратора")
            return

        if not context.args:
            await update.message.reply_text("Использование: /addhr <username или telegram_id>")
            return

        target_param = context.args[0]

        # Parse parameter: remove @ if present
        if target_param.startswith('@'):
            target_param = target_param[1:]

        # Check if parameter is all digits (Telegram ID)
        if target_param.isdigit():
            target_user_id = int(target_param)
            target_username = None
            # Check if user exists in our database
            user = get_user(self.db, target_user_id)
            if not user:
                # Create user if not exists
                user = create_user(self.db, target_user_id)
        else:
            # Find user by username - for now, create a dummy user if not found
            target_username = target_param
            target_user_id = None
            # We can't easily search by username without additional data
            # For now, we'll require Telegram ID for user management
            await update.message.reply_text(f"❌ Пока поддерживается только поиск по Telegram ID. Используйте /addhr <telegram_id>")
            return

        # Update user role to HR
        if update_user_role(self.db, target_user_id, "hr"):
            display_name = f"@{target_username}" if target_username else f"ID {target_user_id}"
            keyboard = [[InlineKeyboardButton("⬅️ Назад в меню", callback_data="back")]]
            reply_markup = InlineKeyboardMarkup(keyboard)
            await update.message.reply_text(f"✅ Пользователь {display_name} добавлен в HR", reply_markup=reply_markup)
        else:
            display_name = f"@{target_username}" if target_username else f"ID {target_user_id}"
            await update.message.reply_text(f"⚠️ Не удалось добавить пользователя {display_name} в HR")

    async def removehr_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Admin command to remove HR"""
        user = update.effective_user
        if not self.is_admin(user.id):
            await update.message.reply_text("❌ У вас нет прав администратора")
            return

        if not context.args:
            await update.message.reply_text("Использование: /removehr <username или telegram_id>")
            return

        target_param = context.args[0]

        # Parse parameter: remove @ if present
        if target_param.startswith('@'):
            target_param = target_param[1:]

        # Check if parameter is all digits (Telegram ID)
        if target_param.isdigit():
            target_user_id = int(target_param)
            target_username = None
            # Check if user exists in our database
            user = get_user(self.db, target_user_id)
            if not user:
                await update.message.reply_text(f"❌ Пользователь с ID {target_user_id} не найден в базе данных")
                return
        else:
            # Find user by username - for now, require Telegram ID
            await update.message.reply_text(f"❌ Пока поддерживается только поиск по Telegram ID. Используйте /removehr <telegram_id>")
            return

        # Update user role to candidate
        if update_user_role(self.db, target_user_id, "candidate"):
            display_name = f"@{target_username}" if target_username else f"ID {target_user_id}"
            keyboard = [[InlineKeyboardButton("⬅️ Назад в меню", callback_data="back")]]
            reply_markup = InlineKeyboardMarkup(keyboard)
            await update.message.reply_text(f"✅ Пользователь {display_name} удален из HR", reply_markup=reply_markup)
        else:
            display_name = f"@{target_username}" if target_username else f"ID {target_user_id}"
            await update.message.reply_text(f"⚠️ Не удалось удалить пользователя {display_name} из HR")

    async def listhr_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Admin command to list HR users"""
        # Handle both regular messages and callback queries
        if hasattr(update, 'callback_query') and update.callback_query:
            user = update.callback_query.from_user
            message_func = update.callback_query.edit_message_text
        else:
            user = update.effective_user
            message_func = update.message.reply_text

        if not self.is_admin(user.id):
            await message_func("❌ У вас нет прав администратора")
            return

        hr_users = get_users_by_role(self.db, "hr")
        if not hr_users:
            await message_func("📝 Список HR пуст")
            return

        hr_list_text = "👥 Список HR:\n\n"
        for i, user in enumerate(hr_users, 1):
            username = user.username or "неизвестно"
            first_name = user.first_name or ""
            last_name = user.last_name or ""
            name = f"{first_name} {last_name}".strip()
            hr_list_text += f"{i}. @{username} ({name}) - ID: {user.id}\n"

        await message_func(hr_list_text)

    async def setglobalmatch_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Admin command to set global match threshold"""
        user = update.effective_user
        if not self.is_admin(user.id):
            await update.message.reply_text("❌ У вас нет прав администратора")
            return

        if not context.args:
            # Show percentage options as buttons
            current_threshold = self.get_candidate_match_threshold()
            text = f"⚙️ Выберите глобальный процент совместимости (текущий: {current_threshold}%):\n\n💡 Или используйте команду: /setglobalmatch <процент>"

            keyboard = []
            row = []
            for percent in range(30, 91, 10):  # 30, 40, 50, 60, 70, 80, 90
                button_text = f"{percent}%" + (" ✓" if percent == current_threshold else "")
                row.append(InlineKeyboardButton(button_text, callback_data=f"setglobalmatch_{percent}"))

                if len(row) == 3:
                    keyboard.append(row)
                    row = []

            if row:  # Add remaining buttons
                keyboard.append(row)

            # Add back button
            keyboard.append([InlineKeyboardButton("⬅️ Назад в меню", callback_data="back")])

            reply_markup = InlineKeyboardMarkup(keyboard)
            await update.message.reply_text(text, reply_markup=reply_markup)
            return

        try:
            threshold = int(context.args[0])
            if threshold < 0 or threshold > 100:
                await update.message.reply_text("❌ Процент должен быть от 0 до 100")
                return

            # Update global threshold in database
            set_system_setting(self.db, "global_match_threshold", str(threshold), "Global match threshold for all users")

            keyboard = [[InlineKeyboardButton("⬅️ Назад в меню", callback_data="back")]]
            reply_markup = InlineKeyboardMarkup(keyboard)
            await update.message.reply_text(f"✅ Глобальный процент совместимости установлен: {threshold}%", reply_markup=reply_markup)

        except ValueError:
            await update.message.reply_text("❌ Укажите корректное число процента")

    async def sethrmatch_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """HR command to set personal match threshold"""
        user = update.effective_user
        if not self.is_hr(user.id):
            await update.message.reply_text("❌ Эта команда доступна только для HR")
            return

        if not context.args:
            # Show percentage options as buttons
            current_threshold = self.get_hr_match_threshold(user.id)
            text = f"⚙️ Выберите ваш персональный процент совместимости (текущий: {current_threshold}%):\n\n💡 Или используйте команду: /sethrmatch <процент>"

            keyboard = []
            row = []
            for percent in range(30, 91, 10):  # 30, 40, 50, 60, 70, 80, 90
                button_text = f"{percent}%" + (" ✓" if percent == current_threshold else "")
                row.append(InlineKeyboardButton(button_text, callback_data=f"sethrmatch_{percent}"))

                if len(row) == 3:
                    keyboard.append(row)
                    row = []

            if row:  # Add remaining buttons
                keyboard.append(row)

            # Add back button
            keyboard.append([InlineKeyboardButton("⬅️ Назад в меню", callback_data="back")])

            reply_markup = InlineKeyboardMarkup(keyboard)
            await update.message.reply_text(text, reply_markup=reply_markup)
            return

        try:
            threshold = int(context.args[0])
            if threshold < 0 or threshold > 100:
                await update.message.reply_text("❌ Процент должен быть от 0 до 100")
                return

            self.set_hr_match_threshold(user.id, threshold)
            keyboard = [[InlineKeyboardButton("⬅️ Назад в меню", callback_data="back")]]
            reply_markup = InlineKeyboardMarkup(keyboard)
            await update.message.reply_text(f"✅ Ваш персональный процент совместимости установлен: {threshold}%", reply_markup=reply_markup)

        except ValueError:
            await update.message.reply_text("❌ Укажите корректное число процента")

    async def getmatchsettings_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Show current match settings"""
        # Handle both regular messages and callback queries
        if hasattr(update, 'callback_query') and update.callback_query:
            user = update.callback_query.from_user
            message_func = update.callback_query.edit_message_text
        else:
            user = update.effective_user
            message_func = update.message.reply_text

        response = "📊 Настройки процентов совместимости:\n\n"
        response += f"🌍 Глобальный процент: {self.get_candidate_match_threshold()}%\n"

        if self.is_hr(user.id):
            hr_threshold = self.get_hr_match_threshold(user.id)
            response += f"👤 Ваш HR процент: {hr_threshold}%\n"

            if hr_threshold != self.get_candidate_match_threshold():
                response += f"ℹ️ Вы используете персональную настройку\n"
            else:
                response += f"ℹ️ Вы используете глобальную настройку\n"

        # Add hint for changing percentage
        if self.is_admin(user.id):
            response += f"\n💡 Изменить процент: /setglobalmatch <процент>\n"

        # Add back button for command calls (not callback queries)
        if not hasattr(update, 'callback_query') or not update.callback_query:
            keyboard = [[InlineKeyboardButton("⬅️ Назад в меню", callback_data="back")]]
            reply_markup = InlineKeyboardMarkup(keyboard)
            await message_func(response, reply_markup=reply_markup)
        else:
            await message_func(response)

    async def stats_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Show system statistics"""
        user = update.effective_user
        if not self.is_admin(user.id):
            await update.message.reply_text("❌ У вас нет прав администратора")
            return

        # Get statistics
        total_users = len(get_users_by_role(self.db, "candidate")) + len(get_users_by_role(self.db, "hr")) + len(get_users_by_role(self.db, "admin"))
        hr_count = len(get_users_by_role(self.db, "hr"))
        admin_count = len(get_users_by_role(self.db, "admin"))
        vacancy_count = len(self.vacancies["vacancies"])

        response = "📊 Статистика системы:\n\n"
        response += f"👥 Всего пользователей: {total_users}\n"
        response += f"👨‍💼 HR пользователей: {hr_count}\n"
        response += f"👑 Администраторов: {admin_count}\n"
        response += f"💼 Доступных вакансий: {vacancy_count}\n"

        keyboard = [[InlineKeyboardButton("⬅️ Назад в меню", callback_data="back")]]
        reply_markup = InlineKeyboardMarkup(keyboard)
        await update.message.reply_text(response, reply_markup=reply_markup)

    async def show_candidate_vacancies_list(self, query):
        """Show list of all vacancies for candidates with clickable buttons"""
        # Reload vacancies to get latest data
        self.vacancies = self.load_vacancies()

        if not self.vacancies["vacancies"]:
            text = "📋 Вакансий пока нет.\n\nЗагрузите резюме для поиска подходящих вакансий"
            keyboard = [[InlineKeyboardButton("⬅️ Назад в меню", callback_data="back")]]
            reply_markup = InlineKeyboardMarkup(keyboard)
            await query.edit_message_text(text, reply_markup=reply_markup)
            return

        text = "💼 Доступные вакансии:\n\n"
        keyboard = []

        for vacancy in self.vacancies["vacancies"]:
            # Add vacancy button for candidates
            keyboard.append([InlineKeyboardButton(
                f"📄 {vacancy['title'].capitalize()}",
                callback_data=f"candidate_vacancy_{vacancy['id']}"
            )])

        # Add back button
        keyboard.append([InlineKeyboardButton("⬅️ Назад в меню", callback_data="back")])

        reply_markup = InlineKeyboardMarkup(keyboard)
        await query.edit_message_text(text, reply_markup=reply_markup)

    async def show_candidate_voice_interviews(self, query):
        """Show available voice interviews for candidate"""
        try:
            from ..database.crud import get_candidate_by_telegram_user, get_matching_results_by_candidate
            from ..database.models import Vacancy

            candidate = get_candidate_by_telegram_user(self.db, query.from_user.id)
            if not candidate:
                await query.edit_message_text("❌ Ваш профиль не найден")
                return

            # Get all matching results for this candidate
            matching_results = get_matching_results_by_candidate(self.db, candidate.id)

            # Check for completed matching with high percentage
            available_voice_interviews = []
            matched_vacancy_ids = set()  # Track vacancy IDs that are already added

            for result in matching_results:
                # More flexible check - allow any status if percentage is set and high enough
                should_show = False
                if (result.stage == "file_matching" and
                    result.match_percentage is not None and
                    result.match_percentage >= 30):
                    should_show = True
                elif (result.stage == "file_matching" and
                      result.status == "completed" and
                      result.match_percentage is not None and
                      result.match_percentage >= 30):
                    should_show = True

                if should_show:
                    vacancy_title = result.vacancy.title.capitalize() if result.vacancy else "Вакансия"
                    available_voice_interviews.append((result.vacancy_id, vacancy_title))
                    matched_vacancy_ids.add(result.vacancy_id)

            # Also check for used referral codes (give access even without completed matching)
            used_referrals = self.db.query(ReferralCode).filter(
                ReferralCode.used == True,
                ReferralCode.used_by == query.from_user.id
            ).all()

            for referral in used_referrals:
                # Only add if not already added from matching results
                if referral.vacancy_id not in matched_vacancy_ids:
                    # Get vacancy title
                    vacancy = self.db.query(Vacancy).filter(Vacancy.id == referral.vacancy_id).first()
                    vacancy_title = vacancy.title.capitalize() if vacancy else "Вакансия"
                    available_voice_interviews.append((referral.vacancy_id, vacancy_title))
                    matched_vacancy_ids.add(referral.vacancy_id)

            text = f"🎤 <b>Голосовые собеседования</b>\n\n"

            if available_voice_interviews:
                text += f"У вас есть доступ к следующим собеседованиям:\n\n"
                keyboard = []

                for vacancy_id, vacancy_title in available_voice_interviews:
                    keyboard.append([InlineKeyboardButton(
                        f"🎤 Собеседование: {vacancy_title}",
                        callback_data=f"start_voice_interview_{vacancy_id}"
                    )])

                keyboard.append([InlineKeyboardButton("⬅️ Назад", callback_data="back")])
                reply_markup = InlineKeyboardMarkup(keyboard)
            else:
                text += f"⏳ У вас пока нет доступных голосовых собеседований.\n\n"
                text += f"📋 <b>Как получить доступ:</b>\n"
                text += f"1. Перейдите в раздел '💼 Доступные вакансии'\n"
                text += f"2. Выберите интересующую вас вакансию\n"
                text += f"3. Нажмите '📄 Загрузить резюме'\n"
                text += f"4. Отправьте ваше резюме (DOCX, PDF, RTF)\n"
                text += f"5. Дождитесь анализа HR специалистом\n"
                text += f"6. При высоком проценте матчинга (≥30%) появится возможность собеседования\n\n"
                text += f"<i>Чем лучше ваше резюме соответствует требованиям вакансии, тем выше шанс получить приглашение на собеседование!</i>"

                keyboard = [
                    [InlineKeyboardButton("💼 Доступные вакансии", callback_data="candidate_vacancies")],
                    [InlineKeyboardButton("⬅️ Назад", callback_data="back")]
                ]
                reply_markup = InlineKeyboardMarkup(keyboard)

            await query.edit_message_text(text, reply_markup=reply_markup, parse_mode='HTML')

        except Exception as e:
            await query.edit_message_text(f"❌ Ошибка: {str(e)}")

    async def show_candidate_upload_resume_instructions(self, query, vacancy_id):
        """Show upload resume instructions for candidate"""
        # Find vacancy
        vacancy = next((v for v in self.vacancies["vacancies"] if v["id"] == vacancy_id), None)

        if not vacancy:
            await query.edit_message_text("❌ Вакансия не найдена")
            return

        # Set pending action for this user
        user_id = query.from_user.id
        self.pending_actions[user_id] = {
            "action": "candidate_upload_resume",
            "vacancy_id": vacancy_id
        }

        text = f"📤 Загрузка резюме для вакансии\n\n"
        text += f"🎯 <b>{vacancy['title'].capitalize()}</b>\n\n"
        text += "📋 Инструкции:\n"
        text += "1. Отправьте файл резюме (DOCX, PDF, RTF)\n"
        text += "2. Резюме будет автоматически обработано через ИИ\n"
        text += "3. Результаты матчинга появятся у HR\n"
        text += "4. При высоком проценте матчинга появится возможность голосового собеседования\n\n"
        text += "⚡ Поддерживаемые форматы: DOCX, PDF, RTF\n"
        text += "⏱️ Обработка может занять несколько минут"

        keyboard = [
            [InlineKeyboardButton("⬅️ Назад к вакансии", callback_data=f"candidate_vacancy_{vacancy_id}")]
        ]

        reply_markup = InlineKeyboardMarkup(keyboard)
        await query.edit_message_text(text, reply_markup=reply_markup, parse_mode='HTML')

    async def show_candidate_vacancy_details(self, query, vacancy_id):
        """Show detailed vacancy information for candidates (without salary details)"""
        # Additional role check for security
        user_id = query.from_user.id
        role = self.get_user_role(user_id)
        if role != "candidate":
            await query.edit_message_text("❌ У вас нет доступа к этой функции")
            return

        # Find vacancy
        vacancy = next((v for v in self.vacancies["vacancies"] if v["id"] == vacancy_id), None)

        if not vacancy:
            await query.edit_message_text("❌ Вакансия не найдена")
            return

        text = f"📄 {vacancy['title'].capitalize()}\n\n"
        text += f"🆔 ID: {vacancy['id']}\n\n"

        # Try to parse structured data from description
        try:
            structured_data = json.loads(vacancy['description_ru'])
        except (json.JSONDecodeError, TypeError):
            structured_data = {}

        # Display all fields except salary ranges for candidates
        field_display_names = {
            'статус': '<b>Статус</b>',
            'название': '<b>Название</b>',
            'регион': '<b>Регион</b>',
            'город': '<b>Город</b>',
            'адрес': '<b>Адрес</b>',
            'тип_трудового': '<b>Тип трудового</b>',
            'тип_занятости': '<b>Тип занятости</b>',
            'график_работы': '<b>График работы</b>',
            'доход_руб_мес': '<b>Доход (руб/мес)</b>',
            'годовая_премия_%': '<b>Годовая премия (%)</b>',
            'тип_премирования': '<b>Тип премирования</b>',
            'обязанности': '<b>Обязанности</b>',
            'требования': '<b>Требования</b>',
            'уровень_образования': '<b>Уровень образования</b>',
            'опыт_работы': '<b>Опыт работы</b>',
            'знание_специальных_программ': '<b>Знание специальных программ</b>',
            'навыки_работы_на_компьютере': '<b>Навыки работы на компьютере</b>',
            'знание_иностранных_языков': '<b>Знание иностранных языков</b>',
            'уровень_владения_языка': '<b>Уровень владения языка</b>',
            'командировки': '<b>Командировки</b>',
            'дополнительная_информация': '<b>Дополнительная информация</b>'
        }

        for field_key, display_name in field_display_names.items():
            value = structured_data.get(field_key)
            if value and value != "None" and str(value).strip():
                if field_key in ['обязанности', 'требования']:
                    # Add line break for long text
                    text += f"{display_name}\n{value}\n\n"
                else:
                    text += f"{display_name}: {value}\n"

        # Fallback to requirements if no structured data
        if not structured_data and vacancy.get('requirements_ru'):
            text += f"\n📋 Требования:\n"
            for req in vacancy['requirements_ru'][:5]:  # Show first 5 requirements
                text += f"• {req}\n"
            if len(vacancy['requirements_ru']) > 5:
                text += f"... и ещё {len(vacancy['requirements_ru']) - 5} требований"

        # Check if candidate has voice interview available for this vacancy
        has_voice_interview = self.has_candidate_voice_interview_for_vacancy(query.from_user.id, vacancy_id)

        if has_voice_interview:
            # Show voice interview button instead of upload resume
            keyboard = [
                [InlineKeyboardButton("🎤 Голосовое собеседование", callback_data=f"start_voice_interview_{vacancy_id}")],
                [InlineKeyboardButton("⬅️ Назад к списку", callback_data="candidate_vacancies")]
            ]
        else:
            # Show upload resume button
            keyboard = [
                [InlineKeyboardButton("📄 Загрузить резюме", callback_data=f"candidate_upload_resume_{vacancy_id}")],
                [InlineKeyboardButton("⬅️ Назад к списку", callback_data="candidate_vacancies")]
            ]
        reply_markup = InlineKeyboardMarkup(keyboard)
        await query.edit_message_text(text, reply_markup=reply_markup, parse_mode='HTML')

    async def show_existing_matching_results(self, update: Update, matching_result, vacancy):
        """Show existing matching results for already processed resume"""
        try:
            from telegram import InlineKeyboardMarkup, InlineKeyboardButton

            # Check user role
            user_id = update.effective_user.id
            role = self.get_user_role(user_id)

            match_percentage = matching_result.match_percentage or 0
            candidate_name = matching_result.candidate.full_name or f"Кандидат {matching_result.candidate.id}"

            if role == "candidate":
                message = f"""✅ Резюме уже было обработано ранее!

🎯 Вакансия: {vacancy.title.capitalize()}
👤 Кандидат: {candidate_name}
📊 Процент соответствия: {match_percentage}%

📋 Используются сохраненные результаты матчинга."""
            else:
                message = f"""✅ Резюме уже было обработано ранее!

🎯 Вакансия: {vacancy.title.capitalize()}
👤 Кандидат: {candidate_name}
📊 Процент соответствия: {match_percentage}%

📋 Результаты доступны в панели HR."""

            # Create keyboard with appropriate buttons
            keyboard_buttons = []

            # Always add button to view vacancy (different callback for different roles)
            if role == "candidate":
                callback_data = f"candidate_vacancy_{vacancy.id}"
            else:
                callback_data = f"vacancy_{vacancy.id}"

            keyboard_buttons.append([InlineKeyboardButton("💼 Перейти к вакансии", callback_data=callback_data)])

            # Add voice interview button only for candidates if match percentage is high enough (>= 30%)
            if role == "candidate" and match_percentage >= 30:
                keyboard_buttons.append([InlineKeyboardButton("🎤 Голосовое собеседование", callback_data=f"start_voice_interview_{vacancy.id}")])

            keyboard = InlineKeyboardMarkup(keyboard_buttons)

            await update.message.reply_text(message, reply_markup=keyboard, parse_mode='HTML')

        except Exception as e:
            print(f"Error showing existing matching results: {e}")
            await update.message.reply_text("❌ Ошибка при отображении результатов")

    async def handle_candidate_resume_upload_for_vacancy(self, update: Update, text: str, file_name: str, vacancy_id: str, user_id: int):
        """Handle candidate resume upload for specific vacancy with LLM matching"""
        try:
            # Send confirmation message immediately
            await update.message.reply_text(
                "✅ <b>Резюме принято!</b>\n\n"
                "📋 Начинаю анализ резюме и матчинг с вакансией...\n"
                "⏳ Пожалуйста, подождите, обработка может занять 1-2 минуты.\n"
                "📊 Результаты анализа придут в уведомлении.",
                parse_mode='HTML'
            )

            from ..database.crud import create_candidate, create_matching_result, get_vacancy
            from ..app.services.llm_queue import llm_queue, LLMRequest
            import uuid

            # Generate IDs
            candidate_id = f"candidate_{uuid.uuid4().hex[:8]}"
            matching_id = f"matching_{uuid.uuid4().hex[:8]}"

            # Get vacancy info
            vacancy = get_vacancy(self.db, vacancy_id)
            if not vacancy:
                await update.message.reply_text("❌ Вакансия не найдена")
                return

            # Check if resume file already exists and has been processed for this vacancy
            import os
            import hashlib
            resume_file_path = None
            file_hash = None
            existing_matching = None

            if hasattr(update.message, 'document') and update.message.document:
                # Get file from Telegram with retry
                max_retries = 3
                retry_delay = 2

                for attempt in range(max_retries):
                    try:
                        print(f"Getting file info (attempt {attempt + 1}/{max_retries})")
                        file = await update.message.document.get_file(read_timeout=60, write_timeout=60, connect_timeout=30)
                        break
                    except Exception as e:
                        print(f"File info attempt {attempt + 1} failed: {e}")
                        if attempt == max_retries - 1:
                            raise e
                        import asyncio
                        await asyncio.sleep(retry_delay)
                        retry_delay *= 2

                # Download file content to calculate hash with retry
                for attempt in range(max_retries):
                    try:
                        print(f"Downloading file content (attempt {attempt + 1}/{max_retries})")
                        file_content = await file.download_as_bytearray()
                        print(f"File content downloaded successfully")
                        break
                    except Exception as e:
                        print(f"Download attempt {attempt + 1} failed: {e}")
                        if attempt == max_retries - 1:
                            raise e
                        import asyncio
                        await asyncio.sleep(retry_delay)
                        retry_delay *= 2

                file_hash = hashlib.sha256(file_content).hexdigest()

                # Check if this exact file was already uploaded by any candidate
                from ..database.crud import get_candidate_by_resume_hash
                existing_candidate = get_candidate_by_resume_hash(self.db, file_hash)

                if existing_candidate:
                    # Check if user already has a candidate profile
                    from ..database.crud import get_candidate_by_telegram_user
                    user_candidate = get_candidate_by_telegram_user(self.db, user_id)

                    # Check if there's already a matching for this vacancy
                    from ..database.crud import get_matching_result_by_candidate_and_vacancy

                    if user_candidate:
                        # User already has a candidate profile - use it
                        existing_matching = get_matching_result_by_candidate_and_vacancy(self.db, user_candidate.id, vacancy_id)

                        if existing_matching and existing_matching.status == "completed":
                            # Resume already processed for this vacancy - show existing results
                            await self.show_existing_matching_results(update, existing_matching, vacancy)
                            return
                        elif existing_matching and existing_matching.status != "completed":
                            # Matching exists but not completed yet
                            await update.message.reply_text("⏳ Резюме уже находится в обработке. Пожалуйста, подождите завершения анализа.")
                            return
                        else:
                            # User has candidate but no matching for this vacancy - create new matching
                            matching_result = create_matching_result(
                                db=self.db,
                                matching_id=matching_id,
                                candidate_id=user_candidate.id,
                                vacancy_id=vacancy_id,
                                stage="file_matching"
                            )

                            # Process the matching
                            await self.process_candidate_matching(user_candidate.id, matching_id, text, vacancy, user_id)
                            return
                    else:
                        # User doesn't have a candidate profile - use the existing candidate from file
                        existing_matching = get_matching_result_by_candidate_and_vacancy(self.db, existing_candidate.id, vacancy_id)

                        if existing_matching and existing_matching.status == "completed":
                            # Resume already processed for this vacancy

                            # Link candidate to Telegram user
                            if role == "candidate" and not existing_candidate.telegram_user_id:
                                from ..database.crud import update_candidate_telegram_user
                                update_candidate_telegram_user(self.db, existing_candidate.id, user_id)

                            # Show existing results
                            await self.show_existing_matching_results(update, existing_matching, vacancy)
                            return
                        elif existing_matching and existing_matching.status != "completed":
                            # Matching exists but not completed yet
                            await update.message.reply_text("⏳ Резюме уже находится в обработке. Пожалуйста, подождите завершения анализа.")
                            return
                        else:
                            # Link candidate to Telegram user and create new matching
                            if role == "candidate" and not existing_candidate.telegram_user_id:
                                from ..database.crud import update_candidate_telegram_user
                                update_candidate_telegram_user(self.db, existing_candidate.id, user_id)

                            matching_result = create_matching_result(
                                db=self.db,
                                matching_id=matching_id,
                                candidate_id=existing_candidate.id,
                                vacancy_id=vacancy_id,
                                stage="file_matching"
                            )

                            # Process the matching
                            await self.process_candidate_matching(existing_candidate.id, matching_id, text, vacancy, user_id)
                            return
                else:
                    # File doesn't exist, check if this exact file was already uploaded and processed for this vacancy
                    # This is the old logic for backward compatibility
                    from ..database.crud import get_matching_results_by_vacancy
                    matching_results = get_matching_results_by_vacancy(self.db, vacancy_id)

                    for result in matching_results:
                        if (result.candidate and
                            result.candidate.resume_file_path and
                            result.candidate.resume_file_path.endswith(f"{file_hash}{os.path.splitext(file_name)[1] or '.txt'}")):
                            existing_matching = result
                            break

                    if existing_matching and existing_matching.status == "completed":
                        # Resume already processed for this vacancy

                        # Check if candidate is linked to Telegram user, if not - link them
                        if role == "candidate" and not existing_matching.candidate.telegram_user_id:
                            from ..database.crud import update_candidate_telegram_user
                            update_candidate_telegram_user(self.db, existing_matching.candidate_id, user_id)

                        # Show existing results
                        await self.show_existing_matching_results(update, existing_matching, vacancy)
                        return

            # Save resume file to server
            import os
            import hashlib
            resume_file_path = None
            file_hash = None

            if hasattr(update.message, 'document') and update.message.document:
                # Get file from Telegram
                file = await update.message.document.get_file()

                # Download file content to calculate hash
                file_content = await file.download_as_bytearray()
                file_hash = hashlib.sha256(file_content).hexdigest()

                # Check if file with this hash already exists
                file_extension = os.path.splitext(file_name)[1] or '.txt'
                potential_file_path = f"uploads/resumes/{file_hash}{file_extension}"

                if os.path.exists(potential_file_path):
                    # File already exists, use existing path
                    resume_file_path = potential_file_path
                    print(f"Resume file already exists: {resume_file_path}")
                else:
                    # Save new file with hash-based name
                    resume_file_path = potential_file_path
                    with open(resume_file_path, 'wb') as f:
                        f.write(file_content)
                    print(f"Saved new resume file: {resume_file_path}")

            # Create candidate in database
            candidate = create_candidate(
                db=self.db,
                candidate_id=candidate_id,
                resume_text=text,
                resume_file_path=resume_file_path,
                created_by=user_id
            )

            # Link candidate to Telegram user (for candidates uploading their own resume)
            if role == "candidate":
                from ..database.crud import update_candidate_telegram_user
                update_candidate_telegram_user(self.db, candidate_id, user_id)

            # Create matching result
            matching_result = create_matching_result(
                db=self.db,
                matching_id=matching_id,
                candidate_id=candidate_id,
                vacancy_id=vacancy_id,
                stage="file_matching"
            )

            # Prepare vacancy data for LLM
            vacancy_text = vacancy.description
            vacancy_requirements = []
            if vacancy.requirements:
                try:
                    requirements_data = json.loads(vacancy.requirements)
                    vacancy_requirements = requirements_data if isinstance(requirements_data, list) else []
                except:
                    vacancy_requirements = []

            # Create LLM request
            llm_request = LLMRequest(
                matching_id=matching_id,
                candidate_text=text,
                vacancy_text=vacancy_text,
                vacancy_requirements=vacancy_requirements,
                user_id=user_id,
                vacancy_title=vacancy.title,
                candidate_id=candidate_id,
                vacancy_id=vacancy_id
            )

            # Add to queue
            await llm_queue.add_request(llm_request)

            # Start processing if not already started
            await llm_queue.start_processing()

            # Get queue information
            queue_info = llm_queue.get_queue_info()
            request_position = llm_queue.get_request_position(matching_id)

            # Send confirmation to candidate
            from telegram import ReplyKeyboardMarkup, KeyboardButton

            keyboard = ReplyKeyboardMarkup([
                [KeyboardButton("💼 Доступные вакансии")]
            ], resize_keyboard=True, one_time_keyboard=True)

            await update.message.reply_text(
                f"✅ Резюме принято для обработки!\n\n"
                f"🎯 Вакансия: {vacancy.title.capitalize()}\n"
                f"👤 Кандидат ID: {candidate_id}\n"
                f"📊 Матчинг ID: {matching_id}\n"
                f"⏳ Резюме добавлено в очередь на анализ через ИИ\n"
                f"📋 Результаты появятся у HR специалиста\n"
                f"🎤 При высоком проценте матчинга появится возможность голосового собеседования",
                reply_markup=keyboard
            )

        except Exception as e:
            print(f"Error handling candidate resume upload: {e}")
            await update.message.reply_text(f"❌ Ошибка обработки резюме: {str(e)}")

    def has_candidate_pending_matching(self, user_id: int) -> bool:
        """Check if candidate has any pending/active matching requests"""
        from ..database.crud import get_matching_results_by_candidate, get_candidate_by_telegram_user

        # Get all candidates linked to this Telegram user
        candidate = get_candidate_by_telegram_user(self.db, user_id)

        if not candidate:
            return False

        # Check matching results for this candidate
        matching_results = get_matching_results_by_candidate(self.db, candidate.id)

        # Check if any matching is still pending or processing
        for result in matching_results:
            if result.status in ["pending", "processing"]:
                return True

        return False

    def has_candidate_voice_interview_for_vacancy(self, user_id: int, vacancy_id: str) -> bool:
        """Check if candidate has voice interview available for specific vacancy"""
        from ..database.crud import get_candidate_by_telegram_user, get_matching_results_by_candidate, get_matching_results_by_vacancy, get_referral_code

        # First, try to get candidate linked to this Telegram user
        candidate = get_candidate_by_telegram_user(self.db, user_id)

        if candidate:
            # If candidate is linked, check their specific matchings
            matching_results = get_matching_results_by_candidate(self.db, candidate.id)

            # Check if there's completed matching with high percentage (>=30%) for this vacancy
            for result in matching_results:
                if result.vacancy_id == vacancy_id:
                    # More flexible check - allow any status if percentage is set and high enough
                    if (result.stage == "file_matching" and
                        result.match_percentage is not None and
                        result.match_percentage >= 30):
                        return True
                    elif (result.stage == "file_matching" and
                          result.status == "completed" and
                          result.match_percentage is not None and
                          result.match_percentage >= 30):
                        return True

            # Alternative check: if candidate has used a referral code for this vacancy, allow voice interview
            # This gives access even before matching is completed
            # Check if there's a used referral code for this vacancy linked to this user
            used_referral = self.db.query(ReferralCode).filter(
                ReferralCode.vacancy_id == vacancy_id,
                ReferralCode.used == True,
                ReferralCode.used_by == user_id
            ).first()

            if used_referral:
                return True
        else:
            # If no candidate is linked, check if there are any matchings for this vacancy
            # This handles the case when HR uploaded a resume but candidate is not linked yet
            matching_results = get_matching_results_by_vacancy(self.db, vacancy_id)

            # Check if there's any completed matching with high percentage for this vacancy
            for result in matching_results:
                if (result.stage == "file_matching" and
                    result.match_percentage is not None and
                    result.match_percentage >= 30):
                    return True
                elif (result.stage == "file_matching" and
                      result.status == "completed" and
                      result.match_percentage is not None and
                      result.match_percentage >= 30):
                    return True

        return False

    async def process_candidate_matching(self, candidate_id: str, matching_id: str, text: str, vacancy, user_id: int = 0):
        """Process candidate resume matching with LLM"""
        try:
            from ..app.services.llm_queue import llm_queue, LLMRequest
            import json

            # Prepare vacancy data for LLM
            vacancy_text = vacancy.description
            vacancy_requirements = []
            if vacancy.requirements:
                try:
                    requirements_data = json.loads(vacancy.requirements)
                    vacancy_requirements = requirements_data if isinstance(requirements_data, list) else []
                except:
                    vacancy_requirements = []

            # Create LLM request
            llm_request = LLMRequest(
                matching_id=matching_id,
                candidate_text=text,
                vacancy_text=vacancy_text,
                vacancy_requirements=vacancy_requirements,
                user_id=user_id,  # Use actual user_id for notifications
                vacancy_title=vacancy.title,
                candidate_id=candidate_id,
                vacancy_id=vacancy.id
            )

            # Add to queue
            await llm_queue.add_request(llm_request)

            print(f"Added matching request to queue: {matching_id} for user {user_id}")

        except Exception as e:
            print(f"Error processing candidate matching: {e}")

    async def handle_document(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle document uploads"""
        try:
            user = update.effective_user
            document = update.message.document
            role = self.get_user_role(user.id)

            if not document:
                return

            # Check file size limit (1MB = 1024*1024 bytes)
            MAX_FILE_SIZE = 1024 * 1024  # 1MB
            if document.file_size > MAX_FILE_SIZE:
                await update.message.reply_text(
                    f"❌ Файл слишком большой!\n\n"
                    f"📏 Максимальный размер: 1 МБ\n"
                    f"📊 Ваш файл: {document.file_size / (1024*1024):.1f} МБ\n\n"
                    f"Пожалуйста, уменьшите размер файла и попробуйте снова."
                )
                return

            file_name = document.file_name.lower()

            # Download file with retry mechanism
            max_retries = 3
            retry_delay = 2  # seconds

            for attempt in range(max_retries):
                try:
                    print(f"Attempting to download file (attempt {attempt + 1}/{max_retries})")
                    file = await context.bot.get_file(document.file_id, read_timeout=60, write_timeout=60, connect_timeout=30)
                    file_data = await file.download_as_bytearray()
                    print(f"File downloaded successfully on attempt {attempt + 1}")
                    break  # Success, exit retry loop
                except Exception as download_error:
                    print(f"Download attempt {attempt + 1} failed: {download_error}")
                    if attempt == max_retries - 1:
                        # Last attempt failed, re-raise the error
                        raise download_error
                    else:
                        # Wait before retrying
                        import asyncio
                        await asyncio.sleep(retry_delay)
                        retry_delay *= 2  # Exponential backoff

            if file_name.endswith('.docx') or file_name.endswith('.rtf') or file_name.endswith('.pdf'):
                # Parse document
                if file_name.endswith('.pdf'):
                    text = parse_pdf_bytes(bytes(file_data))
                elif file_name.endswith('.docx'):
                    text = parse_docx_bytes(bytes(file_data))
                elif file_name.endswith('.rtf'):
                    text = parse_rtf_bytes(bytes(file_data))

                if role == "hr":
                    await self.handle_hr_document(update, text, file_name)
                elif role == "candidate":
                    # Check if candidate has pending matching requests
                    if self.has_candidate_pending_matching(user.id):
                        await update.message.reply_text(
                            "⏳ У вас уже есть резюме в обработке!\n\n"
                            "📋 Подождите завершения текущего анализа, прежде чем загружать новое резюме.\n"
                            "📊 Вы получите уведомление, когда анализ будет готов.\n\n"
                            "💡 В это время вы можете просмотреть доступные вакансии."
                        )
                        return

                    # Check if candidate has pending action for resume upload
                    pending_action = self.pending_actions.get(user.id)
                    if isinstance(pending_action, dict) and pending_action.get("action") == "candidate_upload_resume":
                        vacancy_id = pending_action.get("vacancy_id")
                        await self.handle_candidate_resume_upload_for_vacancy(update, text, file_name, vacancy_id, user.id)
                        # Keep the pending action for multiple uploads
                    else:
                        await self.handle_candidate_resume(update, text, user.id)
                else:
                    await update.message.reply_text("❌ У вас нет прав для загрузки файлов")
            else:
                await update.message.reply_text("❌ Поддерживаются только файлы .pdf, .docx, .rtf")

        except Exception as e:
            error_message = str(e)
            print(f"Error processing document: {error_message}")

            # Provide user-friendly error messages
            if "timeout" in error_message.lower() or "timed out" in error_message.lower():
                user_message = "❌ Превышено время ожидания при скачивании файла.\n\n"
                user_message += "💡 Попробуйте:\n"
                user_message += "• Проверить интернет-соединение\n"
                user_message += "• Загрузить файл меньшего размера\n"
                user_message += "• Попробовать еще раз через несколько минут"
            elif "network" in error_message.lower() or "connection" in error_message.lower():
                user_message = "❌ Ошибка сети при скачивании файла.\n\n"
                user_message += "💡 Проверьте интернет-соединение и попробуйте снова."
            else:
                user_message = f"❌ Ошибка обработки файла: {error_message}"

            try:
                await update.message.reply_text(user_message)
            except Exception as reply_error:
                print(f"Failed to send error message to user: {reply_error}")

    async def handle_hr_document(self, update: Update, text: str, file_name: str):
        """Handle HR document upload (vacancy or resume for analysis)"""
        user_id = update.effective_user.id

        # Check if user has pending action
        pending_action = self.pending_actions.get(user_id)

        if pending_action == "upload_vacancy":
            # User explicitly wants to upload a vacancy
            await self.handle_vacancy_upload(update, text, file_name)
            # Keep the pending action for multiple uploads
            # User can upload multiple vacancy files in sequence
            self.pending_actions[user_id] = pending_action
        elif pending_action == "upload_resume":
            # User explicitly wants to analyze a resume
            await self.analyze_resume_for_hr(update, text)
            # Keep the pending action for multiple uploads
            # User can upload multiple resume files in sequence
            self.pending_actions[user_id] = pending_action
        elif isinstance(pending_action, dict) and pending_action.get("action") == "upload_resume_for_vacancy":
            # User wants to upload resume for specific vacancy
            vacancy_id = pending_action.get("vacancy_id")
            await self.handle_resume_upload_for_vacancy(update, text, file_name, vacancy_id)
            # Keep the pending action for multiple uploads
            self.pending_actions[user_id] = pending_action
        else:
            # Fallback to content-based detection
            document_type = self.detect_document_type(text)

            if document_type == "vacancy":
                await self.handle_vacancy_upload(update, text, file_name)
            else:  # assume it's a resume for analysis
                await self.analyze_resume_for_hr(update, text)

    def detect_document_type(self, text: str) -> str:
        """Detect if document is a vacancy description or resume based on content"""
        text_lower = text.lower()

        # Keywords indicating vacancy description
        vacancy_keywords = [
            "вакансия", "ищем", "требуется", "нужен", "ищет", "компания",
            "обязанности", "требования", "условия", "зарплата", "офис",
            "удаленная работа", "гибкий график", "проект", "команда"
        ]

        # Keywords indicating resume
        resume_keywords = [
            "опыт работы", "образование", "навыки", "резюме", "cv",
            "должность", "место работы", "период", "обязанности",
            "достижения", "личные качества", "хобби", "увлечения"
        ]

        vacancy_score = sum(1 for keyword in vacancy_keywords if keyword in text_lower)
        resume_score = sum(1 for keyword in resume_keywords if keyword in text_lower)

        # If vacancy score is higher, it's likely a vacancy
        if vacancy_score > resume_score:
            return "vacancy"
        else:
            return "resume"

    async def handle_vacancy_upload(self, update: Update, text: str, file_name: str):
        """Handle vacancy document upload and save to database"""
        try:
            # Calculate file hash to check for duplicates
            file_hash = hashlib.sha256(text.encode('utf-8')).hexdigest()

            # Check if vacancy with this hash already exists
            existing_vacancy = get_vacancy_by_hash(self.db, file_hash)
            if existing_vacancy:
                await update.message.reply_text(
                    f"⚠️ <b>Вакансия уже существует!</b>\n\n"
                    f"📄 <b>Название:</b> {existing_vacancy.title}\n"
                    f"🆔 <b>ID:</b> {existing_vacancy.id}\n"
                    f"📅 <b>Создано:</b> {existing_vacancy.created_at.strftime('%d.%m.%Y %H:%M')}\n\n"
                    f"Эта вакансия уже была загружена ранее. Повторная загрузка отменена.",
                    parse_mode='HTML'
                )
                return

            # Generate unique ID for vacancy
            vacancy_id = f"vac_{uuid.uuid4().hex[:8]}"

            # Try to parse structured vacancy data
            structured_data = parse_vacancy_table_text(text)

            # Set source file name
            structured_data["источник"] = file_name

            # Extract title from structured data or filename
            title = structured_data.get("название", "").strip()
            if not title:
                lines = text.strip().split('\n')
                title = lines[0].strip() if lines else file_name.replace('.docx', '').replace('.pdf', '').replace('.rtf', '')
                if title:
                    title = title.capitalize()
            else:
                # Capitalize first letter of the title
                title = title.capitalize()

            # Extract requirements from structured data
            requirements = []
            if structured_data.get("требования"):
                # Split requirements by newlines or bullet points
                req_text = structured_data["требования"]
                if '\n' in req_text:
                    requirements = [req.strip('- •').strip() for req in req_text.split('\n') if req.strip()]
                elif '; ' in req_text:
                    requirements = [req.strip() for req in req_text.split('; ') if req.strip()]
                else:
                    requirements = [req_text]

            # Create description with structured data
            description = json.dumps(structured_data, ensure_ascii=False, indent=2)

            # Create vacancy in database
            user_id = update.effective_user.id
            create_vacancy(
                db=self.db,
                vacancy_id=vacancy_id,
                title=title,
                description=description,
                requirements=requirements,
                created_by=user_id,
                file_hash=file_hash
            )

            # Reload vacancies to update cache
            self.vacancies = self.load_vacancies()

            # Send confirmation with parsed info
            keyboard = [[InlineKeyboardButton("⬅️ Назад в меню", callback_data="back")]]
            reply_markup = InlineKeyboardMarkup(keyboard)

            response = f"✅ Вакансия успешно загружена!\n\n"
            response += f"📋 Название: {title}\n"
            response += f"🆔 ID: {vacancy_id}\n"
            response += f"📍 Регион: {structured_data.get('регион', 'Не указан')}\n"
            response += f"🏢 Город: {structured_data.get('город', 'Не указан')}\n"
            response += f"💼 Тип занятости: {structured_data.get('тип_занятости', 'Не указан')}\n"

            if structured_data.get("оклад_мин_руб_мес") or structured_data.get("оклад_макс_руб_мес"):
                min_salary = structured_data.get("оклад_мин_руб_мес")
                max_salary = structured_data.get("оклад_макс_руб_мес")
                salary_info = ""
                if min_salary:
                    salary_info += f"от {min_salary}"
                if max_salary:
                    if salary_info:
                        salary_info += f" до {max_salary}"
                    else:
                        salary_info += f"до {max_salary}"
                response += f"💰 Оклад: {salary_info} руб/мес\n"

            response += f"\nТеперь кандидаты смогут видеть эту вакансию при загрузке резюме."

            await update.message.reply_text(response, reply_markup=reply_markup)

        except Exception as e:
            await update.message.reply_text(f"❌ Ошибка при сохранении вакансии: {str(e)}")

    async def analyze_resume_for_hr(self, update: Update, resume_text: str):
        """Analyze resume and show matching vacancies"""
        if not self.vacancies["vacancies"]:
            await update.message.reply_text("❌ Нет доступных вакансий")
            return

        # Get HR's personal threshold
        hr_threshold = self.get_hr_match_threshold(update.effective_user.id)

        matches = []
        for vacancy in self.vacancies["vacancies"]:
            score, matched, gaps = compute_match(resume_text, vacancy["requirements_ru"])
            if score >= hr_threshold:  # Use HR's personal threshold
                matches.append({
                    "vacancy": vacancy,
                    "score": score,
                    "matched": matched,
                    "gaps": gaps
                })

        if not matches:
            await update.message.reply_text(f"📊 Совпадений с вакансиями не найдено (менее {hr_threshold}%)")
            return

        # Sort by score
        matches.sort(key=lambda x: x["score"], reverse=True)

        response = "📊 Результаты анализа резюме:\n\n"
        keyboard = []

        for i, match in enumerate(matches[:5], 1):  # Show top 5
            vacancy = match["vacancy"]
            score = match["score"]
            response += f"{i}. {vacancy['title'].capitalize()}\n"
            response += f"   Совпадение: {score:.1f}%\n\n"

            # Create referral link
            referral_code = str(uuid.uuid4())[:8]
            expires = datetime.now() + timedelta(days=2)

            try:
                created_referral = create_referral_code(self.db, referral_code, update.effective_user.id, vacancy["id"], expires)
                print(f"DEBUG: Created referral code {referral_code} for vacancy {vacancy['id']}, referral object: {created_referral}")
                if created_referral:
                    print(f"DEBUG: Referral code successfully saved with ID: {created_referral.id}")
                else:
                    print(f"ERROR: create_referral_code returned None")
            except Exception as e:
                print(f"ERROR: Failed to create referral code: {e}")
                import traceback
                traceback.print_exc()

            referral_link = f"https://t.me/{BOT_USERNAME}?start={referral_code}"
            keyboard.append([InlineKeyboardButton(
                f"Отправить на {vacancy['title'].capitalize()[:20]}...",
                url=referral_link
            )])

        await update.message.reply_text(response, reply_markup=InlineKeyboardMarkup(keyboard))

    async def handle_candidate_resume(self, update: Update, resume_text: str, user_id: int):
        """Handle candidate resume upload"""
        # Send confirmation message immediately
        await update.message.reply_text(
            "✅ <b>Резюме принято!</b>\n\n"
            "📋 Анализирую ваше резюме и ищу подходящие вакансии...\n"
            "⏳ Пожалуйста, подождите, это может занять несколько секунд.",
            parse_mode='HTML'
        )

        # Check if user has pending interview
        if user_id in self.pending_interviews:
            interview_data = self.pending_interviews[user_id]
            interview_data["resume_text"] = resume_text
            vacancy = next((v for v in self.vacancies["vacancies"] if v["id"] == interview_data["vacancy_id"]), None)
            if vacancy:
                await update.message.reply_text(
                    f"✅ Резюме загружено!\n\n"
                    f"🎯 Вакансия: {vacancy['title'].capitalize()}\n\n"
                    f"🚀 Интервью скоро начнется (пока в разработке)\n\n"
                    f"ID сессии: {str(uuid.uuid4())[:8]}"
                )
            return

        # Self-upload resume analysis
        if not self.vacancies["vacancies"]:
            await update.message.reply_text("❌ Нет доступных вакансий")
            return

        # Use global threshold for candidates (could be made configurable later)
        candidate_threshold = self.get_candidate_match_threshold()

        matches = []
        for vacancy in self.vacancies["vacancies"]:
            score, matched, gaps = compute_match(resume_text, vacancy["requirements_ru"])
            if score >= candidate_threshold:  # Use global threshold
                matches.append({
                    "vacancy": vacancy,
                    "score": score,
                    "matched": matched,
                    "gaps": gaps
                })

        if not matches:
            await update.message.reply_text(f"📊 Подходящих вакансий не найдено (менее {candidate_threshold}% совпадения)")
            return

        matches.sort(key=lambda x: x["score"], reverse=True)

        response = "🎯 Рекомендуемые вакансии для вас:\n\n"
        keyboard = []

        for i, match in enumerate(matches[:3], 1):  # Show top 3
            vacancy = match["vacancy"]
            score = match["score"]
            response += f"{i}. {vacancy['title'].capitalize()}\n"
            response += f"   Совпадение: {score:.1f}%\n"
            response += f"   Описание: {vacancy['description_ru'][:100]}...\n\n"

            # Create interview link
            referral_code = str(uuid.uuid4())[:8]
            expires = datetime.now() + timedelta(days=2)

            try:
                created_referral = create_referral_code(self.db, referral_code, user_id, vacancy["id"], expires)
                print(f"DEBUG: Created referral code {referral_code} for vacancy {vacancy['id']}, referral object: {created_referral}")
                if created_referral:
                    print(f"DEBUG: Referral code successfully saved with ID: {created_referral.id}")
                else:
                    print(f"ERROR: create_referral_code returned None")
            except Exception as e:
                print(f"ERROR: Failed to create referral code: {e}")
                import traceback
                traceback.print_exc()

            interview_link = f"https://t.me/{BOT_USERNAME}?start={referral_code}"
            keyboard.append([InlineKeyboardButton(
                f"Пройти собеседование на {vacancy['title'].capitalize()[:15]}...",
                url=interview_link
            )])

        await update.message.reply_text(response, reply_markup=InlineKeyboardMarkup(keyboard))

    async def handle_voice_message(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle voice messages from candidates during interviews"""
        try:
            user = update.effective_user
            if not user:
                return

            user_id = user.id
            voice = update.message.voice
            if not voice:
                return

            # Find candidate by telegram user ID
            from ..database.crud import get_candidate_by_telegram_user
            candidate = get_candidate_by_telegram_user(self.db, user_id)
            if not candidate:
                await update.message.reply_text(
                    "Ваш профиль не найден. Пожалуйста, свяжите резюме с вашим Telegram аккаунтом."
                )
                return

            # Check if user has an active voice interview session
            active_session_id = self.voice_interview_service.get_candidate_active_session(candidate.id)
            if not active_session_id:
                await update.message.reply_text(
                    "У вас нет активного голосового собеседования. "
                    "Сначала выберите вакансию и начните собеседование."
                )
                return

            # Download voice file
            voice_file = await context.bot.get_file(voice.file_id)
            voice_path = f"temp_audio/voice_{user_id}_{int(asyncio.get_event_loop().time() * 1000)}.ogg"

            # Ensure temp directory exists
            os.makedirs("temp_audio", exist_ok=True)

            await voice_file.download_to_drive(voice_path)

            # Process voice message
            result = await self.voice_interview_service.process_voice_message(
                active_session_id, user_id, voice_path, voice.duration
            )

            # Send response based on result
            await self._send_voice_interview_response(update, result)

        except Exception as e:
            logger.error(f"Error handling voice message: {e}")
            await update.message.reply_text(
                "Произошла ошибка при обработке голосового сообщения. Попробуйте еще раз."
            )

    async def handle_text_message(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle text messages from candidates during interviews"""
        try:
            user = update.effective_user
            if not user:
                return

            user_id = user.id
            text = update.message.text
            if not text:
                return

            # Find candidate by telegram user ID
            from ..database.crud import get_candidate_by_telegram_user
            candidate = get_candidate_by_telegram_user(self.db, user_id)
            if not candidate:
                # This is not an interview response, ignore
                return

            # Check if user has an active voice interview session
            active_session_id = self.voice_interview_service.get_candidate_active_session(candidate.id)
            if not active_session_id:
                # This is not an interview response, ignore
                return

            # Process text message
            result = await self.voice_interview_service.process_text_message(
                active_session_id, user_id, text
            )

            # Send response based on result
            await self._send_voice_interview_response(update, result)

        except Exception as e:
            logger.error(f"Error handling text message: {e}")
            await update.message.reply_text(
                "Произошла ошибка при обработке текстового сообщения. Попробуйте еще раз."
            )

    async def _send_voice_interview_response(self, update: Update, result: dict):
        """Send response to candidate based on interview processing result"""
        try:
            status = result.get("status")

            if status == "success":
                # Send video response with question
                video_path = result.get("video_path")
                question = result.get("question", "Следующий вопрос...")

                if video_path and os.path.exists(video_path):
                    # Send existing video
                    with open(video_path, "rb") as video_file:
                        await update.message.reply_video_note(
                            video_note=video_file,
                            duration=12
                        )
                else:
                    # Try to create video on the fly
                    try:
                        from ..app.services import speechkit_service
                        print(f"🎬 Создание видео для вопроса: '{question[:50]}...'")
                        video_path = await speechkit_service.create_video_response(question)

                        if video_path and os.path.exists(video_path):
                            with open(video_path, "rb") as video_file:
                                await update.message.reply_video_note(
                                    video_note=video_file,
                                    duration=5  # Shorter duration for generated videos
                                )
                            print("✅ Видео-кружок отправлен")
                        else:
                            # Fallback to text message
                            print("⚠️ Не удалось создать видео, отправляю текст")
                            await update.message.reply_text(question)
                    except Exception as e:
                        print(f"❌ Ошибка создания видео: {e}")
                        await update.message.reply_text(question)

            elif status == "completed":
                # Interview completed
                video_path = result.get("video_path")
                message = result.get("message", "Собеседование завершено!")

                if video_path and os.path.exists(video_path):
                    # Send existing video
                    with open(video_path, "rb") as video_file:
                        await update.message.reply_video_note(
                            video_note=video_file,
                            duration=12
                        )
                else:
                    # Try to create video on the fly
                    try:
                        from ..app.services import speechkit_service
                        print(f"🎬 Создание видео для завершения: '{message[:50]}...'")
                        video_path = await speechkit_service.create_video_response(message)

                        if video_path and os.path.exists(video_path):
                            with open(video_path, "rb") as video_file:
                                await update.message.reply_video_note(
                                    video_note=video_file,
                                    duration=8  # Longer duration for completion message
                                )
                            print("✅ Видео завершения отправлено")
                        else:
                            # Fallback to text message
                            print("⚠️ Не удалось создать видео завершения, отправляю текст")
                            await update.message.reply_text(message)
                    except Exception as e:
                        print(f"❌ Ошибка создания видео завершения: {e}")
                        await update.message.reply_text(message)

            elif status == "warning":
                # Send warning message
                message = result.get("message", "Предупреждение")
                await update.message.reply_text(message)

            elif status == "info":
                # Information message (e.g., name confirmation)
                message = result.get("message", "")
                video_path = result.get("video_path")

                if video_path and os.path.exists(video_path):
                    with open(video_path, "rb") as video_file:
                        await update.message.reply_video_note(
                            video_note=video_file,
                            duration=8  # Shorter duration for info messages
                        )
                else:
                    await update.message.reply_text(message)

                # Check if we need to continue the interview
                if result.get("continue_interview"):
                    # Generate next question after name collection
                    session_id = result.get("session_id")
                    if session_id:
                        try:
                            # Generate the first actual interview question
                            question_result = await self.voice_interview_service.process_text_message(
                                session_id, update.effective_user.id, "начать собеседование"
                            )
                            await self._send_voice_interview_response(update, question_result)
                        except Exception as e:
                            print(f"Error generating first question after name: {e}")
                            await update.message.reply_text("Отлично! Теперь начнем собеседование.")

            elif status == "terminated":
                # Interview terminated
                message = result.get("message", "Собеседование завершено")
                await update.message.reply_text(message)

            elif status == "error":
                # Error occurred
                message = result.get("message", "Произошла ошибка")
                await update.message.reply_text(message)

        except Exception as e:
            logger.error(f"Error sending voice interview response: {e}")
            await update.message.reply_text(
                "Произошла ошибка при отправке ответа. Попробуйте продолжить собеседование."
            )

    async def run(self):
        """Run the bot"""
        token = os.getenv("TELEGRAM_BOT_TOKEN")
        if not token:
            raise ValueError("TELEGRAM_BOT_TOKEN not found in environment variables")

        application = Application.builder().token(token).build()

        # Add handlers
        application.add_handler(CommandHandler("start", self.start_command))
        application.add_handler(CommandHandler("testhr", self.testhr_command))
        application.add_handler(CommandHandler("untesthr", self.untesthr_command))
        application.add_handler(CommandHandler("addhr", self.addhr_command))
        application.add_handler(CommandHandler("removehr", self.removehr_command))
        application.add_handler(CommandHandler("listhr", self.listhr_command))
        application.add_handler(CommandHandler("setglobalmatch", self.setglobalmatch_command))
        application.add_handler(CommandHandler("sethrmatch", self.sethrmatch_command))
        application.add_handler(CommandHandler("getmatchsettings", self.getmatchsettings_command))
        application.add_handler(CommandHandler("stats", self.stats_command))
        application.add_handler(CallbackQueryHandler(self.handle_callback))
        application.add_handler(MessageHandler(filters.Document.ALL, self.handle_document))
        application.add_handler(MessageHandler(filters.VOICE, self.handle_voice_message))
        application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, self.handle_text_message))

        # Initialize LLM queue and recover pending requests
        from ..app.services.llm_queue import llm_queue
        await llm_queue.start_processing()

        print("🤖 Бот запущен! LLM система готова к работе.")
        print("🔄 Восстановление незавершенных запросов...")

        # Start the bot
        await application.run_polling()


