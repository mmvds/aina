from sqlalchemy import Column, Integer, String, DateTime, Boolean, ForeignKey, Text, Float
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from . import Base


class User(Base):
    """Telegram user model"""
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)  # Telegram user ID
    username = Column(String, nullable=True, index=True)
    first_name = Column(String, nullable=True)
    last_name = Column(String, nullable=True)
    role = Column(String, default="candidate")  # admin, hr, candidate
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    # Relationships
    hr_settings = relationship("HRSettings", back_populates="user", uselist=False)
    referral_codes = relationship("ReferralCode", back_populates="user")


class HRSettings(Base):
    """HR specific settings"""
    __tablename__ = "hr_settings"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), unique=True)
    match_threshold = Column(Integer, default=30)  # Personal match threshold for HR
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    # Relationships
    user = relationship("User", back_populates="hr_settings")


class ReferralCode(Base):
    """Referral codes for job invitations"""
    __tablename__ = "referral_codes"

    id = Column(String, primary_key=True, index=True)  # Referral code
    user_id = Column(Integer, ForeignKey("users.id"))  # HR who created the code
    vacancy_id = Column(String, nullable=False)  # Vacancy ID
    expires_at = Column(DateTime(timezone=True), nullable=False)
    used = Column(Boolean, default=False)
    used_by = Column(Integer, nullable=True)  # User who used the code
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    # Relationships
    user = relationship("User", back_populates="referral_codes")


class InterviewSession(Base):
    """Interview sessions"""
    __tablename__ = "interview_sessions"

    id = Column(String, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"))
    vacancy_id = Column(String, nullable=False)
    resume_text = Column(Text, nullable=True)
    status = Column(String, default="active")  # active, completed, cancelled
    score = Column(Integer, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    completed_at = Column(DateTime(timezone=True), nullable=True)


class Vacancy(Base):
    """Job vacancies"""
    __tablename__ = "vacancies"

    id = Column(String, primary_key=True, index=True)  # Unique vacancy ID
    title = Column(String, nullable=False)
    description = Column(Text, nullable=False)
    requirements = Column(Text, nullable=True)  # JSON string of requirements list
    file_hash = Column(String, nullable=True, index=True)  # Hash of the original file content
    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)  # HR who created the vacancy
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    # Relationships
    creator = relationship("User")


class SystemSettings(Base):
    """Global system settings"""
    __tablename__ = "system_settings"

    id = Column(Integer, primary_key=True, index=True)
    key = Column(String, unique=True, nullable=False)
    value = Column(String, nullable=False)
    description = Column(String, nullable=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class Candidate(Base):
    """Job candidates with their resumes"""
    __tablename__ = "candidates"

    id = Column(String, primary_key=True, index=True)  # Unique candidate ID
    full_name = Column(String, nullable=True)
    contacts = Column(Text, nullable=True)  # JSON string with contact information
    resume_text = Column(Text, nullable=True)  # Parsed resume text
    resume_file_path = Column(String, nullable=True)  # Local file path for original resume
    referral_code = Column(String, nullable=True, unique=True)  # Referral code for voice interview
    telegram_user_id = Column(Integer, nullable=True)  # Linked Telegram user ID
    telegram_username = Column(String, nullable=True)  # Telegram username if available
    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)  # User who uploaded the resume
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    # Relationships
    creator = relationship("User")
    matching_results = relationship("MatchingResult", back_populates="candidate")


class MatchingResult(Base):
    """Results of matching candidates with vacancies"""
    __tablename__ = "matching_results"

    id = Column(String, primary_key=True, index=True)
    candidate_id = Column(String, ForeignKey("candidates.id"), nullable=False)
    vacancy_id = Column(String, ForeignKey("vacancies.id"), nullable=False)
    match_percentage = Column(Float, nullable=True)  # Match percentage (0-100)
    stage = Column(String, default="file_matching")  # file_matching, voice_interview
    analysis_text = Column(Text, nullable=True)  # LLM analysis text
    analysis_file_id = Column(String, nullable=True)  # Telegram file ID for analysis
    analysis_file_path = Column(String, nullable=True)  # Local file path for analysis RTF
    voice_analysis_file_id = Column(String, nullable=True)  # Telegram file ID for voice analysis
    status = Column(String, default="processing")  # processing, completed, failed
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    # Relationships
    candidate = relationship("Candidate", back_populates="matching_results")
    vacancy = relationship("Vacancy")


class VoiceInterviewSession(Base):
    """Voice interview session between candidate and HR bot"""
    __tablename__ = "voice_interview_sessions"

    id = Column(String, primary_key=True, index=True)
    candidate_id = Column(String, ForeignKey("candidates.id"), nullable=False)
    vacancy_id = Column(String, ForeignKey("vacancies.id"), nullable=False)
    matching_result_id = Column(String, ForeignKey("matching_results.id"), nullable=False)

    # Session status
    status = Column(String, default="active")  # active, completed, terminated, paused

    # Session metrics
    total_questions = Column(Integer, default=0)
    current_question = Column(Integer, default=0)
    duration_seconds = Column(Integer, default=0)

    # Analysis results
    match_percentage = Column(Float, nullable=True)  # Final match percentage
    technical_score = Column(Float, nullable=True)  # Technical skills score
    communication_score = Column(Float, nullable=True)  # Communication skills score
    overall_recommendation = Column(String, nullable=True)  # hire, reject, review

    # Content moderation
    profanity_warnings = Column(Integer, default=0)
    terminated_reason = Column(String, nullable=True)

    # Timestamps
    started_at = Column(DateTime(timezone=True), server_default=func.now())
    completed_at = Column(DateTime(timezone=True), nullable=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    # Relationships
    candidate = relationship("Candidate", backref="voice_interview_sessions")
    vacancy = relationship("Vacancy", backref="voice_interview_sessions")
    matching_result = relationship("MatchingResult", backref="voice_interview_sessions")
    messages = relationship("VoiceMessage", back_populates="session", order_by="VoiceMessage.created_at")


class VoiceMessage(Base):
    """Individual voice/text messages in interview session"""
    __tablename__ = "voice_messages"

    id = Column(String, primary_key=True, index=True)
    session_id = Column(String, ForeignKey("voice_interview_sessions.id"), nullable=False)

    # Message type and content
    message_type = Column(String, nullable=False)  # bot_question, candidate_voice, candidate_text
    content = Column(Text, nullable=True)  # Original text or transcription
    audio_file_id = Column(String, nullable=True)  # Telegram audio file ID
    audio_file_path = Column(String, nullable=True)  # Local audio file path
    video_file_path = Column(String, nullable=True)  # Generated video response path

    # Analysis
    sentiment = Column(String, nullable=True)  # positive, negative, neutral
    confidence_score = Column(Float, nullable=True)  # STT confidence (0-1)
    has_profanity = Column(Boolean, default=False)

    # Timing
    duration_seconds = Column(Float, nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    # Relationships
    session = relationship("VoiceInterviewSession", back_populates="messages")


class InterviewAnalysis(Base):
    """Detailed analysis of interview responses"""
    __tablename__ = "interview_analyses"

    id = Column(String, primary_key=True, index=True)
    session_id = Column(String, ForeignKey("voice_interview_sessions.id"), nullable=False)

    # Analysis type
    analysis_type = Column(String, nullable=False)  # skills, experience, communication, overall

    # Content
    question_text = Column(Text, nullable=True)
    candidate_response = Column(Text, nullable=True)
    analysis_text = Column(Text, nullable=True)

    # Scores
    score = Column(Float, nullable=True)  # Individual score (0-100)
    weight = Column(Float, default=1.0)  # Weight in overall calculation

    # Classification
    confirmed_skills = Column(Text, nullable=True)  # JSON array of confirmed skills
    missing_skills = Column(Text, nullable=True)  # JSON array of missing skills
    red_flags = Column(Text, nullable=True)  # JSON array of concerns

    created_at = Column(DateTime(timezone=True), server_default=func.now())

    # Relationships
    session = relationship("VoiceInterviewSession", backref="analyses")


class InterviewReport(Base):
    """Generated interview reports for HR"""
    __tablename__ = "interview_reports"

    id = Column(String, primary_key=True, index=True)
    session_id = Column(String, ForeignKey("voice_interview_sessions.id"), nullable=False)

    # Report content
    report_title = Column(String, nullable=True)
    executive_summary = Column(Text, nullable=True)
    detailed_analysis = Column(Text, nullable=True)
    recommendations = Column(Text, nullable=True)

    # Files
    transcript_file_path = Column(String, nullable=True)  # DOCX transcript
    report_file_path = Column(String, nullable=True)  # DOCX report
    transcript_file_id = Column(String, nullable=True)  # Telegram file ID
    report_file_id = Column(String, nullable=True)  # Telegram file ID

    # Status
    status = Column(String, default="generating")  # generating, completed, failed

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    # Relationships
    session = relationship("VoiceInterviewSession", backref="reports")
