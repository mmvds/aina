"""
Answer analysis service for voice interviews
Analyzes candidate responses for relevance, quality, and skills assessment
"""
import logging
import re
from typing import Dict, List, Optional, Tuple
from datetime import datetime

logger = logging.getLogger(__name__)


class AnswerAnalyzer:
    """Service for analyzing interview responses"""

    def __init__(self):
        """Initialize answer analyzer"""
        self.skill_keywords = {
            "python": ["python", "django", "flask", "pandas", "numpy", "jupyter"],
            "javascript": ["javascript", "js", "react", "vue", "angular", "node", "express"],
            "sql": ["sql", "mysql", "postgresql", "oracle", "mongodb", "database"],
            "git": ["git", "github", "gitlab", "version control", "merge", "commit"],
            "docker": ["docker", "kubernetes", "container", "microservice"],
            "aws": ["aws", "amazon web services", "ec2", "s3", "lambda"],
            "linux": ["linux", "ubuntu", "centos", "bash", "shell"],
            "testing": ["testing", "unittest", "pytest", "selenium", "tdd", "bdd"],
            "agile": ["agile", "scrum", "kanban", "sprint", "retrospective"],
            "communication": ["team", "communication", "presentation", "meeting", "collaboration"]
        }

        self.positive_indicators = [
            "да", "конечно", "разумеется", "безусловно", "определенно",
            "да, конечно", "да, умею", "да, знаю", "да, работал"
        ]

        self.negative_indicators = [
            "нет", "не знаю", "не умею", "не работал", "не сталкивался",
            "не уверен", "сложно сказать", "затрудняюсь ответить"
        ]

    def analyze_response(self, question: str, response: str, question_type: str = "general") -> Dict:
        """
        Analyze a candidate's response to a question

        Args:
            question: The question asked
            response: The candidate's response
            question_type: Type of question (technical, experience, etc.)

        Returns:
            Analysis dictionary with scores and insights
        """
        try:
            analysis = {
                "question_type": question_type,
                "response_length": len(response),
                "word_count": len(response.split()),
                "sentiment_score": self._analyze_sentiment(response),
                "relevance_score": self._analyze_relevance(question, response),
                "confidence_score": self._analyze_confidence(response),
                "skills_mentioned": self._extract_skills(response),
                "red_flags": self._detect_red_flags(response),
                "quality_score": 0,
                "recommendations": []
            }

            # Calculate overall quality score
            analysis["quality_score"] = self._calculate_quality_score(analysis)

            # Generate recommendations
            analysis["recommendations"] = self._generate_recommendations(analysis, question_type)

            return analysis

        except Exception as e:
            logger.error(f"Error analyzing response: {e}")
            return self._get_default_analysis()

    def _analyze_sentiment(self, response: str) -> float:
        """Analyze sentiment of the response (simplified version)"""
        response_lower = response.lower()

        positive_count = sum(1 for word in self.positive_indicators if word in response_lower)
        negative_count = sum(1 for word in self.negative_indicators if word in response_lower)

        total_indicators = positive_count + negative_count

        if total_indicators == 0:
            return 0.5  # Neutral

        return positive_count / total_indicators

    def _analyze_relevance(self, question: str, response: str) -> float:
        """Analyze how relevant the response is to the question"""
        question_lower = question.lower()
        response_lower = response.lower()

        # Extract key terms from question
        question_words = set(re.findall(r'\b\w+\b', question_lower))
        response_words = set(re.findall(r'\b\w+\b', response_lower))

        # Calculate overlap
        if not question_words:
            return 0.5

        overlap = len(question_words.intersection(response_words))
        relevance = overlap / len(question_words)

        return min(relevance, 1.0)

    def _analyze_confidence(self, response: str) -> float:
        """Analyze confidence level in the response"""
        response_lower = response.lower()

        # Confidence indicators
        confident_phrases = [
            "точно", "определенно", "конечно", "уверен", "знаю точно",
            "могу сказать", "опыт показывает", "практика показывает"
        ]

        # Uncertainty indicators
        uncertain_phrases = [
            "наверное", "возможно", "думаю", "похоже", "может быть",
            "не уверен", "трудно сказать", "сложно ответить"
        ]

        confident_count = sum(1 for phrase in confident_phrases if phrase in response_lower)
        uncertain_count = sum(1 for phrase in uncertain_phrases if phrase in response_lower)

        if confident_count > uncertain_count:
            return 0.8
        elif uncertain_count > confident_count:
            return 0.3
        else:
            return 0.5

    def _extract_skills(self, response: str) -> List[str]:
        """Extract mentioned skills from response"""
        response_lower = response.lower()
        mentioned_skills = []

        for skill_category, keywords in self.skill_keywords.items():
            for keyword in keywords:
                if keyword in response_lower and skill_category not in mentioned_skills:
                    mentioned_skills.append(skill_category)
                    break

        return mentioned_skills

    def _detect_red_flags(self, response: str) -> List[str]:
        """Detect potential red flags in the response"""
        response_lower = response.lower()
        red_flags = []

        # Short responses (potential lack of knowledge)
        if len(response.split()) < 10:
            red_flags.append("Очень краткий ответ")

        # Evasive language
        evasive_phrases = [
            "зависит от ситуации", "сложно сказать", "трудно ответить",
            "не помню точно", "не могу сказать"
        ]

        for phrase in evasive_phrases:
            if phrase in response_lower:
                red_flags.append("Уклончивый ответ")
                break

        # Lack of specific examples
        if "например" not in response_lower and "к примеру" not in response_lower:
            if len(response.split()) > 20:  # Only flag for longer responses
                red_flags.append("Отсутствие конкретных примеров")

        return red_flags

    def _calculate_quality_score(self, analysis: Dict) -> float:
        """Calculate overall quality score"""
        scores = []

        # Relevance weight: 40%
        scores.append(analysis["relevance_score"] * 0.4)

        # Confidence weight: 30%
        scores.append(analysis["confidence_score"] * 0.3)

        # Sentiment weight: 20%
        scores.append(analysis["sentiment_score"] * 0.2)

        # Length appropriateness: 10%
        word_count = analysis["word_count"]
        if 20 <= word_count <= 150:
            length_score = 1.0
        elif word_count < 20:
            length_score = word_count / 20.0
        else:
            length_score = max(0.5, 150.0 / word_count)
        scores.append(length_score * 0.1)

        return sum(scores)

    def _generate_recommendations(self, analysis: Dict, question_type: str) -> List[str]:
        """Generate recommendations based on analysis"""
        recommendations = []

        quality_score = analysis["quality_score"]
        red_flags = analysis["red_flags"]

        if quality_score < 0.3:
            recommendations.append("Требуется дополнительное рассмотрение - низкое качество ответа")
        elif quality_score < 0.6:
            recommendations.append("Рекомендуется уточнить детали ответа")

        if red_flags:
            for flag in red_flags:
                if "краткий" in flag.lower():
                    recommendations.append("Следует задать уточняющий вопрос")
                elif "уклончивый" in flag.lower():
                    recommendations.append("Проверить искренность ответа")

        if not analysis["skills_mentioned"] and question_type == "technical":
            recommendations.append("Требуется оценка технических навыков")

        return recommendations

    def _get_default_analysis(self) -> Dict:
        """Get default analysis for error cases"""
        return {
            "question_type": "general",
            "response_length": 0,
            "word_count": 0,
            "sentiment_score": 0.5,
            "relevance_score": 0.5,
            "confidence_score": 0.5,
            "skills_mentioned": [],
            "red_flags": ["Ошибка анализа"],
            "quality_score": 0.5,
            "recommendations": ["Требуется повторный анализ"]
        }

    def analyze_conversation_flow(self, conversation_history: List[Dict]) -> Dict:
        """
        Analyze the overall conversation flow and candidate's performance
        """
        if not conversation_history:
            return {"error": "Нет данных для анализа"}

        analysis = {
            "total_questions": 0,
            "total_responses": 0,
            "average_response_quality": 0,
            "skills_demonstrated": set(),
            "red_flags_count": 0,
            "conversation_quality": "unknown",
            "recommendations": []
        }

        quality_scores = []

        for msg in conversation_history:
            msg_type = msg.get("message_type", "")

            if msg_type == "bot_question":
                analysis["total_questions"] += 1
            elif msg_type in ["candidate_voice", "candidate_text"]:
                analysis["total_responses"] += 1

                # Analyze individual response
                response_analysis = self.analyze_response(
                    msg.get("question", ""),
                    msg.get("content", ""),
                    msg.get("question_type", "general")
                )

                quality_scores.append(response_analysis["quality_score"])
                analysis["skills_demonstrated"].update(response_analysis["skills_mentioned"])
                analysis["red_flags_count"] += len(response_analysis["red_flags"])

        # Calculate averages
        if quality_scores:
            analysis["average_response_quality"] = sum(quality_scores) / len(quality_scores)

        # Determine conversation quality
        avg_quality = analysis["average_response_quality"]
        if avg_quality >= 0.8:
            analysis["conversation_quality"] = "excellent"
        elif avg_quality >= 0.6:
            analysis["conversation_quality"] = "good"
        elif avg_quality >= 0.4:
            analysis["conversation_quality"] = "satisfactory"
        else:
            analysis["conversation_quality"] = "needs_improvement"

        # Generate overall recommendations
        analysis["recommendations"] = self._generate_overall_recommendations(analysis)

        return analysis

    def _generate_overall_recommendations(self, analysis: Dict) -> List[str]:
        """Generate overall conversation recommendations"""
        recommendations = []

        quality = analysis["conversation_quality"]
        red_flags = analysis["red_flags_count"]
        skills_count = len(analysis["skills_demonstrated"])

        if quality == "excellent":
            recommendations.append("Кандидат показал высокий уровень подготовки")
        elif quality == "good":
            recommendations.append("Кандидат показал хороший уровень, рекомендуется к рассмотрению")
        elif quality == "satisfactory":
            recommendations.append("Требуется дополнительное собеседование для уточнения деталей")
        else:
            recommendations.append("Кандидат нуждается в дополнительной подготовке")

        if red_flags > 3:
            recommendations.append("Обнаружено несколько тревожных сигналов - требует внимания")
        elif red_flags > 0:
            recommendations.append("Есть некоторые аспекты, требующие уточнения")

        if skills_count < 3:
            recommendations.append("Рекомендуется оценка дополнительных технических навыков")

        return recommendations


# Global instance
answer_analyzer = AnswerAnalyzer()
