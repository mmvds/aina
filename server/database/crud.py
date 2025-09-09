from sqlalchemy.orm import Session
from sqlalchemy import and_
from datetime import datetime, timedelta
from typing import Optional, List
from .models import (User, HRSettings, ReferralCode, InterviewSession, SystemSettings,
                    Vacancy, Candidate, MatchingResult, VoiceInterviewSession, VoiceMessage,
                    InterviewAnalysis, InterviewReport)
import json
import os


# User CRUD operations
def get_user(db: Session, user_id: int) -> Optional[User]:
    return db.query(User).filter(User.id == user_id).first()


def create_user(db: Session, user_id: int, username: str = None,
                first_name: str = None, last_name: str = None) -> User:
    user = User(
        id=user_id,
        username=username,
        first_name=first_name,
        last_name=last_name
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def update_user_role(db: Session, user_id: int, role: str) -> bool:
    user = get_user(db, user_id)
    if user:
        user.role = role
        db.commit()
        return True
    return False


def get_users_by_role(db: Session, role: str) -> List[User]:
    return db.query(User).filter(User.role == role).all()


# HR Settings CRUD operations
def get_hr_settings(db: Session, user_id: int) -> Optional[HRSettings]:
    return db.query(HRSettings).filter(HRSettings.user_id == user_id).first()


def create_hr_settings(db: Session, user_id: int, match_threshold: int = 30) -> HRSettings:
    settings = HRSettings(
        user_id=user_id,
        match_threshold=match_threshold
    )
    db.add(settings)
    db.commit()
    db.refresh(settings)
    return settings


def update_hr_match_threshold(db: Session, user_id: int, threshold: int) -> bool:
    settings = get_hr_settings(db, user_id)
    if settings:
        settings.match_threshold = threshold
        db.commit()
        return True
    else:
        # Create new settings if not exist
        create_hr_settings(db, user_id, threshold)
        return True


# Referral Code CRUD operations
def create_referral_code(db: Session, code: str, user_id: int,
                        vacancy_id: str, expires_at: datetime) -> ReferralCode:
    referral = ReferralCode(
        id=code,
        user_id=user_id,
        vacancy_id=vacancy_id,
        expires_at=expires_at
    )
    db.add(referral)
    db.commit()
    db.refresh(referral)
    return referral


def get_referral_code(db: Session, code: str) -> Optional[ReferralCode]:
    return db.query(ReferralCode).filter(ReferralCode.id == code).first()


def mark_referral_used(db: Session, code: str, used_by: int) -> bool:
    referral = get_referral_code(db, code)
    if referral:
        referral.used = True
        referral.used_by = used_by
        db.commit()
        return True
    return False


def get_active_referral_codes(db: Session, user_id: int = None) -> List[ReferralCode]:
    query = db.query(ReferralCode).filter(
        and_(
            ReferralCode.used == False,
            ReferralCode.expires_at > datetime.now()
        )
    )
    if user_id:
        query = query.filter(ReferralCode.user_id == user_id)
    return query.all()


# System Settings CRUD operations
def get_system_setting(db: Session, key: str) -> Optional[str]:
    setting = db.query(SystemSettings).filter(SystemSettings.key == key).first()
    return setting.value if setting else None


def set_system_setting(db: Session, key: str, value: str, description: str = None) -> SystemSettings:
    setting = db.query(SystemSettings).filter(SystemSettings.key == key).first()
    if setting:
        setting.value = value
        if description:
            setting.description = description
    else:
        setting = SystemSettings(
            key=key,
            value=value,
            description=description
        )
        db.add(setting)
    db.commit()
    db.refresh(setting)
    return setting


# Interview Session CRUD operations
def create_interview_session(db: Session, session_id: str, user_id: int,
                           vacancy_id: str, resume_text: str = None) -> InterviewSession:
    session = InterviewSession(
        id=session_id,
        user_id=user_id,
        vacancy_id=vacancy_id,
        resume_text=resume_text
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    return session


def get_interview_session(db: Session, session_id: str) -> Optional[InterviewSession]:
    return db.query(InterviewSession).filter(InterviewSession.id == session_id).first()


def update_interview_session(db: Session, session_id: str,
                           resume_text: str = None, score: int = None,
                           status: str = None) -> bool:
    session = get_interview_session(db, session_id)
    if session:
        if resume_text is not None:
            session.resume_text = resume_text
        if score is not None:
            session.score = score
        if status is not None:
            session.status = status
            if status in ["completed", "cancelled"]:
                session.completed_at = datetime.now()
        db.commit()
        return True
    return False


# Vacancy CRUD operations
def get_vacancy(db: Session, vacancy_id: str) -> Optional[Vacancy]:
    return db.query(Vacancy).filter(Vacancy.id == vacancy_id).first()


def get_all_vacancies(db: Session) -> List[Vacancy]:
    return db.query(Vacancy).order_by(Vacancy.created_at.desc()).all()


def get_vacancy_by_hash(db: Session, file_hash: str) -> Optional[Vacancy]:
    """Get vacancy by file hash to check for duplicates"""
    return db.query(Vacancy).filter(Vacancy.file_hash == file_hash).first()


def create_vacancy(db: Session, vacancy_id: str, title: str, description: str,
                  requirements: List[str] = None, created_by: int = None, file_hash: str = None) -> Vacancy:
    vacancy = Vacancy(
        id=vacancy_id,
        title=title,
        description=description,
        requirements=json.dumps(requirements) if requirements else None,
        file_hash=file_hash,
        created_by=created_by
    )
    db.add(vacancy)
    db.commit()
    db.refresh(vacancy)
    return vacancy


def update_vacancy(db: Session, vacancy_id: str, title: str = None,
                  description: str = None, requirements: List[str] = None) -> bool:
    vacancy = get_vacancy(db, vacancy_id)
    if vacancy:
        if title is not None:
            vacancy.title = title
        if description is not None:
            vacancy.description = description
        if requirements is not None:
            vacancy.requirements = json.dumps(requirements)
        db.commit()
        return True
    return False


def delete_vacancy(db: Session, vacancy_id: str) -> bool:
    """Delete vacancy and all related data (matching results, interview sessions, referral codes, voice interview data)"""
    vacancy = get_vacancy(db, vacancy_id)
    if vacancy:
        try:
            # Get all candidates who had matching results for this vacancy (for cleanup)
            candidates_with_matches = db.query(MatchingResult.candidate_id).filter(
                MatchingResult.vacancy_id == vacancy_id
            ).distinct().all()

            candidate_ids = [c[0] for c in candidates_with_matches]

            # Delete all matching results for this vacancy
            matching_results = db.query(MatchingResult).filter(MatchingResult.vacancy_id == vacancy_id).all()

            # Delete associated analysis files
            for result in matching_results:
                if result.analysis_file_path and os.path.exists(result.analysis_file_path):
                    try:
                        os.remove(result.analysis_file_path)
                        print(f"Deleted analysis file: {result.analysis_file_path}")
                    except Exception as e:
                        print(f"Error deleting analysis file {result.analysis_file_path}: {e}")

            # Delete the matching results
            db.query(MatchingResult).filter(MatchingResult.vacancy_id == vacancy_id).delete()

            # Delete all interview sessions for this vacancy
            db.query(InterviewSession).filter(InterviewSession.vacancy_id == vacancy_id).delete()

            # Delete all referral codes for this vacancy
            db.query(ReferralCode).filter(ReferralCode.vacancy_id == vacancy_id).delete()

            # Clear referral codes for candidates who had voice interviews for this vacancy
            if candidate_ids:
                # Find candidates with referral codes that were used for this vacancy
                candidates_to_clear = db.query(Candidate).filter(
                    Candidate.id.in_(candidate_ids),
                    Candidate.referral_code.isnot(None)
                ).all()

                for candidate in candidates_to_clear:
                    # Check if this referral code was created for this vacancy
                    referral = db.query(ReferralCode).filter(
                        ReferralCode.id == candidate.referral_code,
                        ReferralCode.vacancy_id == vacancy_id
                    ).first()

                    if referral:
                        candidate.referral_code = None
                        print(f"Cleared referral code for candidate {candidate.id}")

            # Finally, delete the vacancy itself
            db.delete(vacancy)
            db.commit()
            return True
        except Exception as e:
            db.rollback()
            print(f"Error deleting vacancy {vacancy_id}: {e}")
            return False
    return False


def delete_candidate(db: Session, candidate_id: str) -> bool:
    """Delete candidate and all related data (matching results, referral codes, etc.)"""
    candidate = get_candidate(db, candidate_id)
    if candidate:
        try:
            # Delete all matching results for this candidate
            db.query(MatchingResult).filter(MatchingResult.candidate_id == candidate_id).delete()

            # Delete all voice interview sessions and messages for this candidate
            # First get all session IDs for this candidate
            session_ids = db.query(VoiceInterviewSession.id).filter(VoiceInterviewSession.candidate_id == candidate_id).all()
            session_ids = [s[0] for s in session_ids]

            if session_ids:
                # Delete all voice messages for these sessions
                db.query(VoiceMessage).filter(VoiceMessage.session_id.in_(session_ids)).delete()
                # Delete all voice interview sessions
                db.query(VoiceInterviewSession).filter(VoiceInterviewSession.candidate_id == candidate_id).delete()

            # Delete all interview sessions for this candidate (legacy)
            db.query(InterviewSession).filter(InterviewSession.user_id == candidate.telegram_user_id).delete()

            # Delete referral codes created by this candidate (if any)
            db.query(ReferralCode).filter(ReferralCode.user_id == candidate.telegram_user_id).delete()

            # If candidate has a referral code, clear it from the referral code table
            if candidate.referral_code:
                # Find and delete the referral code entry
                referral = db.query(ReferralCode).filter(ReferralCode.id == candidate.referral_code).first()
                if referral:
                    db.delete(referral)

            # Delete the candidate
            db.delete(candidate)
            db.commit()
            return True
        except Exception as e:
            db.rollback()
            print(f"Error deleting candidate {candidate_id}: {e}")
            return False
    return False


def migrate_vacancies_from_json(db: Session, json_file_path: str) -> int:
    """Migrate vacancies from JSON file to database"""
    try:
        with open(json_file_path, 'r', encoding='utf-8') as f:
            data = json.load(f)

        migrated_count = 0
        for vacancy_data in data.get('vacancies', []):
            # Check if vacancy already exists
            if not get_vacancy(db, vacancy_data['id']):
                create_vacancy(
                    db=db,
                    vacancy_id=vacancy_data['id'],
                    title=vacancy_data['title'],
                    description=vacancy_data['description_ru'],
                    requirements=vacancy_data.get('requirements_ru', [])
                )
                migrated_count += 1

        db.commit()
        return migrated_count
    except Exception as e:
        db.rollback()
        raise e


# Candidate CRUD operations
def create_candidate(db: Session, candidate_id: str, resume_text: str = None,
                    resume_file_path: str = None, created_by: int = None) -> Candidate:
    """Create a new candidate"""
    import secrets
    import string

    # Generate unique referral code
    while True:
        referral_code = ''.join(secrets.choice(string.ascii_letters + string.digits) for _ in range(16))
        if not db.query(Candidate).filter(Candidate.referral_code == referral_code).first():
            break

    candidate = Candidate(
        id=candidate_id,
        resume_text=resume_text,
        resume_file_path=resume_file_path,
        referral_code=referral_code,
        created_by=created_by
    )
    db.add(candidate)
    db.commit()
    db.refresh(candidate)
    return candidate


def get_candidate(db: Session, candidate_id: str) -> Optional[Candidate]:
    """Get candidate by ID"""
    return db.query(Candidate).filter(Candidate.id == candidate_id).first()


def get_candidate_by_referral_code(db: Session, referral_code: str) -> Optional[Candidate]:
    """Get candidate by referral code"""
    return db.query(Candidate).filter(Candidate.referral_code == referral_code).first()


def update_candidate_telegram_user(db: Session, candidate_id: str, telegram_user_id: int) -> bool:
    """Link candidate to Telegram user"""
    candidate = get_candidate(db, candidate_id)
    if candidate:
        candidate.telegram_user_id = telegram_user_id
        db.commit()
        return True
    return False


def get_candidate_by_telegram_user(db: Session, telegram_user_id: int) -> Optional[Candidate]:
    """Get candidate by linked Telegram user ID"""
    return db.query(Candidate).filter(Candidate.telegram_user_id == telegram_user_id).first()


def get_candidate_by_resume_hash(db: Session, file_hash: str) -> Optional[Candidate]:
    """Get candidate by resume file hash"""
    # Look for candidates with resume_file_path containing the hash
    candidates = db.query(Candidate).filter(Candidate.resume_file_path.isnot(None)).all()

    for candidate in candidates:
        if candidate.resume_file_path and file_hash in candidate.resume_file_path:
            return candidate

    return None


def get_matching_result_by_candidate_and_vacancy(db: Session, candidate_id: str, vacancy_id: str) -> Optional[MatchingResult]:
    """Get matching result by candidate and vacancy"""
    return db.query(MatchingResult).filter(
        MatchingResult.candidate_id == candidate_id,
        MatchingResult.vacancy_id == vacancy_id
    ).first()


def update_candidate_info(db: Session, candidate_id: str, full_name: str = None,
                         contacts: dict = None, telegram_username: str = None) -> bool:
    """Update candidate information from LLM analysis"""
    candidate = get_candidate(db, candidate_id)
    if candidate:
        if full_name is not None:
            candidate.full_name = full_name
        if contacts is not None:
            candidate.contacts = json.dumps(contacts, ensure_ascii=False)
        if telegram_username is not None:
            candidate.telegram_username = telegram_username
        db.commit()
        return True
    return False


def get_candidates_by_vacancy(db: Session, vacancy_id: str) -> List[Candidate]:
    """Get all candidates matched with a specific vacancy"""
    return db.query(Candidate).join(MatchingResult).filter(
        MatchingResult.vacancy_id == vacancy_id
    ).distinct().all()


# Matching Result CRUD operations
def create_matching_result(db: Session, matching_id: str, candidate_id: str,
                          vacancy_id: str, stage: str = "file_matching") -> MatchingResult:
    """Create a new matching result"""
    matching_result = MatchingResult(
        id=matching_id,
        candidate_id=candidate_id,
        vacancy_id=vacancy_id,
        stage=stage
    )
    db.add(matching_result)
    db.commit()
    db.refresh(matching_result)
    return matching_result


def get_matching_result(db: Session, matching_id: str) -> Optional[MatchingResult]:
    """Get matching result by ID"""
    return db.query(MatchingResult).filter(MatchingResult.id == matching_id).first()


def get_matching_results_by_vacancy(db: Session, vacancy_id: str) -> List[MatchingResult]:
    """Get all matching results for a vacancy"""
    return db.query(MatchingResult).filter(MatchingResult.vacancy_id == vacancy_id).all()


def get_matching_results_by_candidate(db: Session, candidate_id: str) -> List[MatchingResult]:
    """Get all matching results for a candidate"""
    return db.query(MatchingResult).filter(MatchingResult.candidate_id == candidate_id).all()


def get_matching_results_by_status(db: Session, status: str) -> List[MatchingResult]:
    """Get all matching results by status"""
    return db.query(MatchingResult).filter(MatchingResult.status == status).all()


def update_matching_result(db: Session, matching_id: str, match_percentage: float = None,
                          analysis_text: str = None, analysis_file_id: str = None,
                          analysis_file_path: str = None, status: str = None) -> bool:
    """Update matching result with LLM analysis"""
    matching_result = get_matching_result(db, matching_id)
    if matching_result:
        if match_percentage is not None:
            matching_result.match_percentage = match_percentage
        if analysis_text is not None:
            matching_result.analysis_text = analysis_text
        if analysis_file_id is not None:
            matching_result.analysis_file_id = analysis_file_id
        if analysis_file_path is not None:
            matching_result.analysis_file_path = analysis_file_path
        if status is not None:
            matching_result.status = status
        db.commit()
        return True
    return False


def update_matching_stage(db: Session, matching_id: str, stage: str,
                         voice_analysis_file_id: str = None) -> bool:
    """Update matching stage (e.g., from file_matching to voice_interview)"""
    matching_result = get_matching_result(db, matching_id)
    if matching_result:
        matching_result.stage = stage
        if voice_analysis_file_id:
            matching_result.voice_analysis_file_id = voice_analysis_file_id
        db.commit()
        return True
    return False


# Voice Interview Session CRUD operations
def create_voice_interview_session(db: Session, candidate_id: str, vacancy_id: str,
                                  matching_result_id: str) -> VoiceInterviewSession:
    """Create a new voice interview session"""
    session_id = f"voice_{candidate_id}_{vacancy_id}_{int(datetime.now().timestamp())}"

    session = VoiceInterviewSession(
        id=session_id,
        candidate_id=candidate_id,
        vacancy_id=vacancy_id,
        matching_result_id=matching_result_id,
        status="active",
        total_questions=0,
        current_question=0,
        duration_seconds=0,
        profanity_warnings=0
    )

    db.add(session)
    db.commit()
    db.refresh(session)
    return session


def get_voice_interview_session(db: Session, session_id: str) -> Optional[VoiceInterviewSession]:
    """Get voice interview session by ID"""
    return db.query(VoiceInterviewSession).filter(VoiceInterviewSession.id == session_id).first()


def get_active_voice_session_by_candidate(db: Session, candidate_id: str) -> Optional[VoiceInterviewSession]:
    """Get active voice interview session for candidate"""
    return db.query(VoiceInterviewSession).filter(
        and_(
            VoiceInterviewSession.candidate_id == candidate_id,
            VoiceInterviewSession.status == "active"
        )
    ).first()


def update_voice_session_status(db: Session, session_id: str, status: str,
                               terminated_reason: str = None) -> bool:
    """Update voice interview session status"""
    session = get_voice_interview_session(db, session_id)
    if session:
        session.status = status
        if terminated_reason:
            session.terminated_reason = terminated_reason
        if status == "completed":
            session.completed_at = datetime.now()
        db.commit()
        return True
    return False


def update_voice_session_scores(db: Session, session_id: str,
                               match_percentage: float = None,
                               technical_score: float = None,
                               communication_score: float = None,
                               overall_recommendation: str = None) -> bool:
    """Update voice interview session scores"""
    session = get_voice_interview_session(db, session_id)
    if session:
        if match_percentage is not None:
            session.match_percentage = match_percentage
        if technical_score is not None:
            session.technical_score = technical_score
        if communication_score is not None:
            session.communication_score = communication_score
        if overall_recommendation is not None:
            session.overall_recommendation = overall_recommendation
        db.commit()
        return True
    return False


# Voice Message CRUD operations
def create_voice_message(db: Session, session_id: str, message_type: str,
                        content: str = None, audio_file_id: str = None,
                        audio_file_path: str = None, duration_seconds: float = None,
                        confidence_score: float = None, has_profanity: bool = False) -> VoiceMessage:
    """Create a voice message in interview session"""
    message_id = f"msg_{session_id}_{int(datetime.now().timestamp() * 1000)}"

    message = VoiceMessage(
        id=message_id,
        session_id=session_id,
        message_type=message_type,
        content=content,
        audio_file_id=audio_file_id,
        audio_file_path=audio_file_path,
        duration_seconds=duration_seconds,
        confidence_score=confidence_score,
        has_profanity=has_profanity
    )

    db.add(message)
    db.commit()
    db.refresh(message)
    return message


def get_voice_messages_by_session(db: Session, session_id: str) -> List[VoiceMessage]:
    """Get all voice messages for a session"""
    return db.query(VoiceMessage).filter(
        VoiceMessage.session_id == session_id
    ).order_by(VoiceMessage.created_at).all()


def update_voice_message_sentiment(db: Session, message_id: str, sentiment: str) -> bool:
    """Update voice message sentiment analysis"""
    message = db.query(VoiceMessage).filter(VoiceMessage.id == message_id).first()
    if message:
        message.sentiment = sentiment
        db.commit()
        return True
    return False


# Interview Analysis CRUD operations
def create_interview_analysis(db: Session, session_id: str, analysis_type: str,
                             question_text: str = None, candidate_response: str = None,
                             analysis_text: str = None, score: float = None,
                             weight: float = 1.0) -> InterviewAnalysis:
    """Create interview analysis record"""
    analysis_id = f"analysis_{session_id}_{analysis_type}_{int(datetime.now().timestamp())}"

    analysis = InterviewAnalysis(
        id=analysis_id,
        session_id=session_id,
        analysis_type=analysis_type,
        question_text=question_text,
        candidate_response=candidate_response,
        analysis_text=analysis_text,
        score=score,
        weight=weight
    )

    db.add(analysis)
    db.commit()
    db.refresh(analysis)
    return analysis


def get_interview_analyses_by_session(db: Session, session_id: str) -> List[InterviewAnalysis]:
    """Get all analyses for a session"""
    return db.query(InterviewAnalysis).filter(
        InterviewAnalysis.session_id == session_id
    ).order_by(InterviewAnalysis.created_at).all()


def update_interview_analysis_details(db: Session, analysis_id: str,
                                    confirmed_skills: str = None,
                                    missing_skills: str = None,
                                    red_flags: str = None) -> bool:
    """Update interview analysis details"""
    analysis = db.query(InterviewAnalysis).filter(InterviewAnalysis.id == analysis_id).first()
    if analysis:
        if confirmed_skills is not None:
            analysis.confirmed_skills = confirmed_skills
        if missing_skills is not None:
            analysis.missing_skills = missing_skills
        if red_flags is not None:
            analysis.red_flags = red_flags
        db.commit()
        return True
    return False


# Interview Report CRUD operations
def create_interview_report(db: Session, session_id: str) -> InterviewReport:
    """Create interview report record"""
    report_id = f"report_{session_id}_{int(datetime.now().timestamp())}"

    report = InterviewReport(
        id=report_id,
        session_id=session_id,
        status="generating"
    )

    db.add(report)
    db.commit()
    db.refresh(report)
    return report


def get_interview_report(db: Session, report_id: str) -> Optional[InterviewReport]:
    """Get interview report by ID"""
    return db.query(InterviewReport).filter(InterviewReport.id == report_id).first()


def get_interview_reports_by_session(db: Session, session_id: str) -> List[InterviewReport]:
    """Get all reports for a session"""
    return db.query(InterviewReport).filter(
        InterviewReport.session_id == session_id
    ).order_by(InterviewReport.created_at.desc()).all()


def update_interview_report_content(db: Session, report_id: str,
                                  report_title: str = None,
                                  executive_summary: str = None,
                                  detailed_analysis: str = None,
                                  recommendations: str = None) -> bool:
    """Update interview report content"""
    report = get_interview_report(db, report_id)
    if report:
        if report_title is not None:
            report.report_title = report_title
        if executive_summary is not None:
            report.executive_summary = executive_summary
        if detailed_analysis is not None:
            report.detailed_analysis = detailed_analysis
        if recommendations is not None:
            report.recommendations = recommendations
        db.commit()
        return True
    return False


def update_interview_report_files(db: Session, report_id: str,
                                transcript_file_path: str = None,
                                report_file_path: str = None,
                                transcript_file_id: str = None,
                                report_file_id: str = None,
                                status: str = None) -> bool:
    """Update interview report file paths"""
    report = get_interview_report(db, report_id)
    if report:
        if transcript_file_path is not None:
            report.transcript_file_path = transcript_file_path
        if report_file_path is not None:
            report.report_file_path = report_file_path
        if transcript_file_id is not None:
            report.transcript_file_id = transcript_file_id
        if report_file_id is not None:
            report.report_file_id = report_file_id
        if status is not None:
            report.status = status
        db.commit()
        return True
    return False


# Utility functions
def get_voice_sessions_by_candidate(db: Session, candidate_id: str) -> List[VoiceInterviewSession]:
    """Get all voice interview sessions for a candidate"""
    return db.query(VoiceInterviewSession).filter(
        VoiceInterviewSession.candidate_id == candidate_id
    ).order_by(VoiceInterviewSession.started_at.desc()).all()


def get_voice_sessions_by_vacancy(db: Session, vacancy_id: str) -> List[VoiceInterviewSession]:
    """Get all voice interview sessions for a vacancy"""
    return db.query(VoiceInterviewSession).filter(
        VoiceInterviewSession.vacancy_id == vacancy_id
    ).order_by(VoiceInterviewSession.started_at.desc()).all()


def increment_profanity_warnings(db: Session, session_id: str) -> int:
    """Increment profanity warnings count and return new count"""
    session = get_voice_interview_session(db, session_id)
    if session:
        session.profanity_warnings += 1
        db.commit()
        return session.profanity_warnings
    return 0


def update_session_duration(db: Session, session_id: str, duration_seconds: int) -> bool:
    """Update session total duration"""
    session = get_voice_interview_session(db, session_id)
    if session:
        session.duration_seconds = duration_seconds
        db.commit()
        return True
    return False
