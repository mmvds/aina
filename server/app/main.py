import os
import uuid
from typing import Dict, Any, List
from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.middleware.cors import CORSMiddleware
import asyncio
import threading
from dotenv import load_dotenv

# Load environment variables from root .env file
load_dotenv()
from .schemas import (
    VacanciesResponse,
    StartInterviewRequest,
    StartInterviewResponse,
    Question,
    AnswerRequest,
    AnswerResponse,
    MatchResult,
    ReportResponse,
)
from .services.matching import compute_match
from .services.asr_stub import transcribe_audio_stub, transcribe_audio_yandex
from .services.tts_stub import synthesize_speech_stub, synthesize_speech_yandex
from .services import llm
from .utils.resume_parser import parse_pdf_bytes, parse_docx_bytes, parse_rtf_bytes
import json
from ..bot.bot import HRBot
from ..database import get_db
from ..database.crud import (
    get_user, create_user, update_user_role, get_users_by_role,
    get_hr_settings, update_hr_match_threshold,
    create_referral_code, get_referral_code, mark_referral_used,
    get_system_setting, set_system_setting,
    create_interview_session, get_interview_session, update_interview_session
)
from ..database.init_db import init_database

APP_DIR = os.path.dirname(__file__)
DATA_VACANCIES = os.path.join(APP_DIR, "data", "vacancies.json")
DATA_TEMPLATES = os.path.join(APP_DIR, "data", "interview_templates.json")

with open(DATA_VACANCIES, "r", encoding="utf-8") as f:
    VACANCIES = json.load(f)
with open(DATA_TEMPLATES, "r", encoding="utf-8") as f:
    TEMPLATES = json.load(f)

SESSIONS: Dict[str, Dict[str, Any]] = {}
BOT_INSTANCE = None

USE_OPENROUTER = os.getenv("USE_OPENROUTER", "false").lower() == "true"
USE_YANDEX_SPEECHKIT = os.getenv("USE_YANDEX_SPEECHKIT", "false").lower() == "true"
ALLOW_AUDIO_INPUT = os.getenv("ALLOW_AUDIO_INPUT", "false").lower() == "true"
GENERATE_QUESTIONS_WITH_LLM = os.getenv("GENERATE_QUESTIONS_WITH_LLM", "false").lower() == "true"
GENERATE_REPORT_WITH_LLM = os.getenv("GENERATE_REPORT_WITH_LLM", "false").lower() == "true"

app = FastAPI(title="Hiring Voice Assistant API", version="0.2.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/v1/vacancies", response_model=VacanciesResponse)
async def list_vacancies():
    return VacanciesResponse(vacancies=VACANCIES["vacancies"])  # type: ignore


@app.post("/api/v1/resume/upload")
async def upload_resume(file: UploadFile = File(...)):
    name = (file.filename or "").lower()
    data = await file.read()
    if name.endswith(".pdf"):
        text = parse_pdf_bytes(data)
    elif name.endswith(".docx"):
        text = parse_docx_bytes(data)
    elif name.endswith(".rtf"):
        text = parse_rtf_bytes(data)
    else:
        raise HTTPException(status_code=400, detail="Only .pdf, .docx or .rtf supported")
    return {"text_ru": text}


@app.post("/api/v1/interview/start", response_model=StartInterviewResponse)
async def start_interview(payload: StartInterviewRequest):
    vacancy = next((v for v in VACANCIES["vacancies"] if v["id"] == payload.vacancy_id), None)
    if not vacancy:
        raise HTTPException(status_code=404, detail="Vacancy not found")

    template = next((t for t in TEMPLATES["templates"] if t["vacancy_id"] == payload.vacancy_id), None)
    base_questions: List[str] = list(template["questions_ru"]) if template else []

    candidate_text_ru = (payload.resume_text or "").strip()

    # pre-compute a rough match to discover gaps
    _, matched, gaps = compute_match(candidate_text_ru, vacancy["requirements_ru"])  # type: ignore

    # try LLM-generated questions (RU) focused on gaps; fallback to template
    questions_ru: List[str] = base_questions
    if USE_OPENROUTER and GENERATE_QUESTIONS_WITH_LLM:
        generated = await llm.generate_questions_ru(
            vacancy_title=vacancy["title"],
            description_ru=vacancy["description_ru"],
            requirements_ru=vacancy["requirements_ru"],
            candidate_notes_ru=candidate_text_ru,
            gaps_ru=gaps,
        )
        if generated and isinstance(generated, list) and len(generated) >= 3:
            questions_ru = generated

    session_id = str(uuid.uuid4())
    SESSIONS[session_id] = {
        "vacancy_id": payload.vacancy_id,
        "candidate_name": payload.candidate_name or "",
        "candidate_notes_ru": candidate_text_ru,
        "q_index": 0,
        "questions_ru": questions_ru,
        "matched_ru": matched,
        "gaps_ru": gaps,
    }

    return StartInterviewResponse(
        session_id=session_id,
        vacancy_id=payload.vacancy_id,
        questions_ru=[Question(text_ru=q) for q in questions_ru],
    )


@app.post("/api/v1/interview/answer", response_model=AnswerResponse)
async def answer_interview(payload: AnswerRequest):
    session = SESSIONS.get(payload.session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    prev = session.get("candidate_notes_ru", "")
    session["candidate_notes_ru"] = (prev + "\n" + payload.answer_ru).strip()

    q_index = int(session.get("q_index", 0)) + 1
    session["q_index"] = q_index
    questions = session.get("questions_ru", [])

    if q_index >= len(questions):
        return AnswerResponse(session_id=payload.session_id, next_question_ru=None, done=True)

    return AnswerResponse(session_id=payload.session_id, next_question_ru=questions[q_index], done=False)


@app.post("/api/v1/match", response_model=MatchResult)
async def match_now(session_id: str):
    session = SESSIONS.get(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    vacancy = next((v for v in VACANCIES["vacancies"] if v["id"] == session["vacancy_id"]), None)
    if not vacancy:
        raise HTTPException(status_code=404, detail="Vacancy not found")

    score, matched, gaps = compute_match(session.get("candidate_notes_ru", ""), vacancy["requirements_ru"])  # type: ignore
    session["score_percent"] = score
    session["matched_ru"] = matched
    session["gaps_ru"] = gaps

    return MatchResult(score_percent=score, matched_skills_ru=matched, gaps_ru=gaps)


@app.get("/api/v1/report", response_model=ReportResponse)
async def get_report(session_id: str):
    session = SESSIONS.get(session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    vacancy = next((v for v in VACANCIES["vacancies"] if v["id"] == session["vacancy_id"]), None)
    if not vacancy:
        raise HTTPException(status_code=404, detail="Vacancy not found")

    score = float(session.get("score_percent", 0.0))
    matched = session.get("matched_ru", [])
    gaps = session.get("gaps_ru", [])

    # try LLM-written RU summary and recommendation
    summary_ru = ""
    recommendation_ru = ""
    if USE_OPENROUTER and GENERATE_REPORT_WITH_LLM:
        generated = await llm.generate_report_ru(
            vacancy_title=vacancy["title"],
            candidate_name=session.get("candidate_name", ""),
            score_percent=score,
            matched_ru=matched,
            gaps_ru=gaps,
        )
        if generated:
            summary_ru = generated.get("summary_ru", "")
            recommendation_ru = generated.get("recommendation_ru", "")

    # fallback summary (labels in English; content in RU from data)
    if not summary_ru:
        summary_ru = (
            f"Vacancy: {vacancy['title']}\n"
            f"Strengths: {', '.join(matched)}\n"
            f"Gaps: {', '.join(gaps)}\n"
        )
    if not recommendation_ru:
        recommendation_ru = "next_step" if score >= 70 else "hold"

    return ReportResponse(
        session_id=session_id,
        vacancy_id=vacancy["id"],
        score_percent=score,
        summary_ru=summary_ru,
        strengths_ru=matched,
        gaps_ru=gaps,
        recommendation_ru=recommendation_ru,
    )


@app.post("/api/v1/asr")
async def asr_audio(file: UploadFile = File(...)):
    """Transcribe uploaded audio file to Russian text."""
    if not ALLOW_AUDIO_INPUT:
        return {"text_ru": "[Audio input is disabled]"}
    
    # Read audio file
    audio_data = await file.read()
    content_type = file.content_type or "audio/wav"
    
    # Use Yandex SpeechKit if configured, otherwise fallback to stub
    if USE_YANDEX_SPEECHKIT:
        text = await transcribe_audio_yandex(audio_data, content_type)
    else:
        text = transcribe_audio_stub()
    
    return {"text_ru": text}


@app.post("/api/v1/tts")
async def tts_synthesize(text: str, voice: str = "alena", emotion: str = "neutral"):
    """Synthesize Russian text to speech."""
    if USE_YANDEX_SPEECHKIT:
        audio_data = await synthesize_speech_yandex(text, voice, emotion)
        if audio_data:
            # Return audio as base64 for easy transport
            import base64
            audio_b64 = base64.b64encode(audio_data).decode('utf-8')
            return {
                "audio_base64": audio_b64,
                "content_type": "audio/wav",
                "text": text
            }

    # Fallback to stub
    spoken = synthesize_speech_stub(text)
    return {"text": spoken, "audio_base64": None}


def run_bot_in_background():
    """Run Telegram bot in background thread"""
    global BOT_INSTANCE
    if BOT_INSTANCE is None:
        BOT_INSTANCE = HRBot()
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        loop.run_until_complete(BOT_INSTANCE.run())


@app.post("/api/v1/bot/start")
async def start_bot():
    """Start Telegram bot in background"""
    global BOT_INSTANCE
    if BOT_INSTANCE is None:
        bot_thread = threading.Thread(target=run_bot_in_background, daemon=True)
        bot_thread.start()
        return {"status": "Bot starting in background"}
    else:
        return {"status": "Bot already running"}


@app.post("/api/v1/database/init")
async def initialize_database():
    """Initialize database tables and default data"""
    try:
        init_database()
        return {"status": "Database initialized successfully"}
    except Exception as e:
        return {"status": f"Database initialization failed: {str(e)}"}
