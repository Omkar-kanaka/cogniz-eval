"""Optional: scores a finished run with Ragas (faithfulness, answer relevancy) and adds a 'Ragas' sheet.

Usage:  python scripts/ragas_report.py reports/results_20261215_101500.xlsx
Uses the same Gemini judge as the DeepEval checks (.env: JUDGE_PROVIDER, JUDGE_CREDENTIALS or GEMINI_API_KEY).
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import pandas as pd

from cogniz_eval.config import get_settings
from cogniz_eval.judge import judge_llm


def main(path: str):
    from langchain_google_genai import GoogleGenerativeAIEmbeddings
    from ragas import EvaluationDataset, evaluate
    from ragas.embeddings import LangchainEmbeddingsWrapper
    from ragas.llms import LangchainLLMWrapper
    from ragas.metrics import Faithfulness, ResponseRelevancy

    s = get_settings()
    df = pd.read_excel(path, sheet_name="Results")
    df = df[df["Cogniz answer"].notna() & (df["Cogniz result"].notna() | df["Golden result"].notna())]
    data = [
        {
            "user_input": r["Prompt"],
            "response": r["Cogniz answer"],
            "retrieved_contexts": [str(r["Cogniz result"] if pd.notna(r["Cogniz result"]) else r["Golden result"])],
        }
        for _, r in df.iterrows()
    ]
    judge = judge_llm(s)
    llm = LangchainLLMWrapper(judge)
    if s.judge_provider == "vertex":  # same service account, project and location as the judge
        emb_model = GoogleGenerativeAIEmbeddings(
            model="text-embedding-005",
            vertexai=True,
            project=judge.project,
            location=judge.location,
            credentials=judge.credentials,
        )
    else:
        emb_model = GoogleGenerativeAIEmbeddings(model="models/text-embedding-004", google_api_key=s.gemini_api_key)
    emb = LangchainEmbeddingsWrapper(emb_model)
    result = evaluate(
        EvaluationDataset.from_list(data), metrics=[Faithfulness(), ResponseRelevancy()], llm=llm, embeddings=emb
    )
    out = result.to_pandas()
    out.insert(0, "Test ID", df["Test ID"].tolist())
    with pd.ExcelWriter(path, engine="openpyxl", mode="a", if_sheet_exists="replace") as w:
        out.to_excel(w, sheet_name="Ragas", index=False)
    print(f"Ragas scores added to {path}")


if __name__ == "__main__":
    main(sys.argv[1])
