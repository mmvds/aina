from typing import List, Optional, Dict, Any
from pydantic import BaseModel


class Vacancy(BaseModel):
    id: str
    title: str
    description_ru: str
    requirements_ru: List[str]


class VacanciesResponse(BaseModel):
    vacancies: List[Vacancy]


class StartInterviewRequest(BaseModel):
    vacancy_id: str
    candidate_name: Optional[str] = ""
    # base64 resume content is allowed but not required; file upload endpoint also exists
    resume_text: Optional[str] = None


class Question(BaseModel):
    text_ru: str


class StartInterviewResponse(BaseModel):
    session_id: str
    vacancy_id: str
    questions_ru: List[Question]


class AnswerRequest(BaseModel):
    session_id: str
    answer_ru: str


class AnswerResponse(BaseModel):
    session_id: str
    next_question_ru: Optional[str] = None
    done: bool = False


class MatchResult(BaseModel):
    score_percent: float
    matched_skills_ru: List[str]
    gaps_ru: List[str]


class ReportResponse(BaseModel):
    session_id: str
    vacancy_id: str
    score_percent: float
    summary_ru: str
    strengths_ru: List[str]
    gaps_ru: List[str]
    recommendation_ru: str
