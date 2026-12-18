"""Optional AI judge (step 5): DeepEval metrics scored by Gemini.

Two ways to reach Gemini (.env JUDGE_PROVIDER):
  vertex  - Vertex AI with a service-account key (JUDGE_CREDENTIALS, VERTEX_PROJECT, VERTEX_LOCATION);
            the account needs the "Vertex AI User" role and the Vertex AI API enabled.
  api_key - a Gemini API key (GEMINI_API_KEY).

Off unless JUDGE_ENABLED=true. Numbers are never judged here; code compares numbers. The judge scores wording:
does the answer stick to the data, answer the question, and follow the expected behaviour for the test?
"""

from __future__ import annotations

import logging
from functools import lru_cache
from typing import Any

from .config import Settings

log = logging.getLogger("cogniz")


@lru_cache(maxsize=1)
def _gemini_llm(model: str, api_key: str):
    from langchain_google_genai import ChatGoogleGenerativeAI

    return ChatGoogleGenerativeAI(model=model, google_api_key=api_key, temperature=0)


@lru_cache(maxsize=1)
def _vertex_llm(model: str, key_file: str, project: str | None, location: str):
    import json

    from google.oauth2 import service_account
    from langchain_google_genai import ChatGoogleGenerativeAI

    creds = service_account.Credentials.from_service_account_file(
        key_file, scopes=["https://www.googleapis.com/auth/cloud-platform"]
    )
    if not project:
        with open(key_file, encoding="utf-8") as fh:
            project = json.load(fh)["project_id"]
    return ChatGoogleGenerativeAI(
        model=model, vertexai=True, project=project, location=location, credentials=creds, temperature=0
    )


def _text(msg) -> str:
    """Newer Gemini models return content as a list of parts (text + signatures); DeepEval needs plain text."""
    c = msg.content
    if isinstance(c, str):
        return c
    return "".join(p.get("text", "") if isinstance(p, dict) else str(p) for p in c)


def judge_llm(s: Settings):
    """The Gemini chat model the judge uses, from the provider chosen in .env."""
    if s.judge_provider == "vertex":
        if not s.judge_credentials or not s.judge_credentials.exists():
            raise RuntimeError(
                f"JUDGE_PROVIDER=vertex but JUDGE_CREDENTIALS is missing or not found: {s.judge_credentials}"
            )
        return _vertex_llm(s.judge_model, str(s.judge_credentials), s.vertex_project, s.vertex_location)
    if not s.gemini_api_key:
        raise RuntimeError("JUDGE_PROVIDER=api_key but GEMINI_API_KEY is not set in .env")
    return _gemini_llm(s.judge_model, s.gemini_api_key)


def deepeval_model(s: Settings):
    """A DeepEval model wrapper around the Gemini chat model."""
    from deepeval.models.base_model import DeepEvalBaseLLM

    llm: Any = judge_llm(s)

    class GeminiJudge(DeepEvalBaseLLM):
        def __init__(self):
            self.model: Any = llm

        def load_model(self):
            return self.model

        def generate(self, prompt: str, *args, **kwargs) -> str:
            return _text(self.model.invoke(prompt))

        async def a_generate(self, prompt: str, *args, **kwargs) -> str:
            return _text(await self.model.ainvoke(prompt))

        def get_model_name(self) -> str:
            return f"gemini:{s.judge_model} ({s.judge_provider})"

    return GeminiJudge()


def judge_answer(s: Settings, prompt: str, answer: str, result_rows: str, expected: str) -> dict[str, float | str]:
    """Returns {metric: score 0..1}, or {metric_error: message} when a metric could not be scored.

    result_rows = the query result as text (what Cogniz should rely on).
    """
    from deepeval.metrics import AnswerRelevancyMetric, FaithfulnessMetric, GEval
    from deepeval.test_case import LLMTestCase, LLMTestCaseParams

    model = deepeval_model(s)
    tc = LLMTestCase(
        input=prompt, actual_output=answer, retrieval_context=[result_rows], expected_output=expected or None
    )
    metrics = [FaithfulnessMetric(threshold=0.8, model=model), AnswerRelevancyMetric(threshold=0.7, model=model)]
    if expected:
        metrics.append(
            GEval(
                name="Expected behaviour",
                criteria="Does the actual output follow every point of the expected behaviour? "
                "Ignore exact numbers; judge wording, labels, warnings, refusals and what is shown.",
                evaluation_params=[
                    LLMTestCaseParams.INPUT,
                    LLMTestCaseParams.ACTUAL_OUTPUT,
                    LLMTestCaseParams.EXPECTED_OUTPUT,
                ],
                threshold=0.7,
                model=model,
            )
        )
    scores: dict[str, float | str] = {}
    for m in metrics:
        name = "ExpectedBehaviour" if isinstance(m, GEval) else str(type(m).__name__)
        log.info("   judge: measuring %s...", name)
        try:
            m.measure(tc)
            if m.score is None:
                raise ValueError("metric returned no score")
            scores[name] = round(float(m.score), 2)
        except Exception as e:  # a judge failure never fails a test by itself
            scores[f"{type(m).__name__!s}_error"] = str(e)[:100]
    return scores
