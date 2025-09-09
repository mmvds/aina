import os
import json
import logging
import httpx
from typing import Optional, Dict, Any, List
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Disable httpx logging to prevent API key leakage
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)

OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")
OPENROUTER_BASE_URL = os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")
OPENROUTER_MODEL = os.getenv("OPENROUTER_MODEL", "openai/gpt-4o-mini")
USE_OPENROUTER = os.getenv("USE_OPENROUTER", "false").lower() == "true"
GENERATE_QUESTIONS_WITH_LLM = os.getenv("GENERATE_QUESTIONS_WITH_LLM", "false").lower() == "true"
GENERATE_REPORT_WITH_LLM = os.getenv("GENERATE_REPORT_WITH_LLM", "false").lower() == "true"
QUESTION_COUNT = int(os.getenv("QUESTION_COUNT", "10"))


async def llm_complete(messages: list) -> Optional[str]:
    if not USE_OPENROUTER or not OPENROUTER_API_KEY:
        return None
    headers = {
        "Authorization": f"Bearer {OPENROUTER_API_KEY}",
        "Content-Type": "application/json",
    }
    payload: Dict[str, Any] = {
        "model": OPENROUTER_MODEL,
        "messages": messages,
    }
    async with httpx.AsyncClient(timeout=60) as client:
        r = await client.post(f"{OPENROUTER_BASE_URL}/chat/completions", headers=headers, json=payload)
        r.raise_for_status()
        data = r.json()
        return data.get("choices", [{}])[0].get("message", {}).get("content")


async def generate_questions_ru(vacancy_title: str, description_ru: str, requirements_ru: List[str], candidate_notes_ru: str, gaps_ru: List[str]) -> Optional[List[str]]:
    """Ask the LLM to produce Russian interview questions as JSON array of strings."""
    if not (USE_OPENROUTER and GENERATE_QUESTIONS_WITH_LLM):
        return None
    sys = {
        "role": "system",
        "content": (
            "You are an interviewing assistant. Generate targeted interview questions in Russian. "
            "Inputs: vacancy title, Russian description, Russian requirements, and Russian candidate notes. "
            "Focus on clarifying gaps, verifying core requirements, and avoiding any discriminatory/forbidden topics. "
            "Return ONLY a compact JSON array of strings (no extra text)."
        ),
    }
    user = {
        "role": "user",
        "content": json.dumps(
            {
                "vacancy_title": vacancy_title,
                "description_ru": description_ru,
                "requirements_ru": requirements_ru,
                "candidate_notes_ru": candidate_notes_ru,
                "gaps_ru": gaps_ru,
                "count": QUESTION_COUNT,
                "language": "ru"
            }, ensure_ascii=False
        ),
    }
    content = await llm_complete([sys, user])
    if not content:
        return None
    try:
        data = json.loads(content)
        if isinstance(data, list):
            return [str(x) for x in data][:QUESTION_COUNT]
    except Exception:
        return None
    return None


async def generate_report_ru(vacancy_title: str, candidate_name: str, score_percent: float, matched_ru: List[str], gaps_ru: List[str]) -> Optional[Dict[str, str]]:
    """Ask the LLM to produce a Russian summary and recommendation as JSON."""
    if not (USE_OPENROUTER and GENERATE_REPORT_WITH_LLM):
        return None
    sys = {
        "role": "system",
        "content": (
            "You are an assistant that writes concise Russian hiring reports. "
            "Return ONLY JSON with keys: summary_ru (<=120 words) and recommendation_ru (short)."
        ),
    }
    user = {
        "role": "user",
        "content": json.dumps(
            {
                "vacancy_title": vacancy_title,
                "candidate_name": candidate_name,
                "score_percent": score_percent,
                "strengths_ru": matched_ru,
                "gaps_ru": gaps_ru,
                "language": "ru"
            }, ensure_ascii=False
        ),
    }
    content = await llm_complete([sys, user])
    if not content:
        return None
    try:
        data = json.loads(content)
        if isinstance(data, dict):
            s = str(data.get("summary_ru", ""))
            r = str(data.get("recommendation_ru", ""))
            return {"summary_ru": s, "recommendation_ru": r}
    except Exception:
        return None
    return None


class LLMService:
    """LLM Service wrapper for OpenRouter integration"""

    async def generate_response(self, prompt: str, max_tokens: int = 200, temperature: float = 0.7) -> Optional[str]:
        """
        Generate response using OpenRouter LLM

        Args:
            prompt: Input prompt
            max_tokens: Maximum tokens to generate
            temperature: Sampling temperature

        Returns:
            Generated response or None if failed
        """
        if not USE_OPENROUTER or not OPENROUTER_API_KEY:
            logging.warning("OpenRouter not configured, returning None")
            return None

        try:
            messages = [
                {
                    "role": "user",
                    "content": prompt
                }
            ]

            # Call existing llm_complete function
            response = await llm_complete(messages)

            if response and len(response.strip()) > 0:
                # Truncate if too long
                if len(response) > max_tokens * 4:  # Rough approximation
                    response = response[:max_tokens * 4] + "..."
                return response
            else:
                logging.warning("Empty response from LLM")
                return None

        except Exception as e:
            logging.error(f"Error generating LLM response: {e}")
            return None


# Create global instance
llm_service = LLMService()
