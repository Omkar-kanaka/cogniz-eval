"""Optional AI judge (step 5): DeepEval metrics scored by an LLM on Vertex AI, using the organisation service account.

Off unless JUDGE_ENABLED=true. Numbers are never judged here; code compares numbers. The judge scores wording:
does the answer stick to the data, answer the question, and follow the expected behaviour for the test?
"""

from __future__ import annotations

from functools import lru_cache

from .config import Settings


@lru_cache(maxsize=1)
def _vertex_llm(model: str, project: str, location: str, creds_path: str | None):
    from langchain_google_vertexai import ChatVertexAI

    creds = None
    if creds_path:
        from google.oauth2 import service_account

        creds = service_account.Credentials.from_service_account_file(
            creds_path, scopes=["https://www.googleapis.com/auth/cloud-platform"]
        )
    return ChatVertexAI(model=model, project=project, location=location, credentials=creds, temperature=0)


def deepeval_model(s: Settings):
    """A DeepEval model wrapper around the Vertex AI chat model (works for Gemini, or Claude on Vertex AI)."""
    from deepeval.models.base_model import DeepEvalBaseLLM

    llm = _vertex_llm(s.judge_model, s.vertex_project, s.vertex_location, s.google_credentials)

    class VertexJudge(DeepEvalBaseLLM):
        def __init__(self):
            self.model = llm

        def load_model(self):
            return self.model

        def generate(self, prompt: str, *args, **kwargs) -> str:
            return self.model.invoke(prompt).content

        async def a_generate(self, prompt: str, *args, **kwargs) -> str:
            return (await self.model.ainvoke(prompt)).content

        def get_model_name(self) -> str:
            return f"vertex:{s.judge_model}"

    return VertexJudge()


def judge_answer(s: Settings, prompt: str, answer: str, result_rows: str, expected: str) -> dict[str, float]:
    """Returns {metric: score 0..1}. result_rows = the query result as text (what Cogniz should rely on)."""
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
    scores = {}
    for m in metrics:
        try:
            m.measure(tc)
            scores[m.__class__.__name__ if not isinstance(m, GEval) else "ExpectedBehaviour"] = round(float(m.score), 2)
        except Exception as e:  # a judge failure never fails a test by itself
            scores[f"{m.__class__.__name__}_error"] = str(e)[:100]
    return scores
