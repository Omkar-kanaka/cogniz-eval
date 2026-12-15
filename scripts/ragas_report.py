"""Optional: scores a finished run with Ragas (faithfulness, answer relevancy) and adds a 'Ragas' sheet.

Usage:  python scripts/ragas_report.py reports/results_20261215_101500.xlsx
Uses the same Vertex AI judge model and service account as the DeepEval checks (.env).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import pandas as pd  # noqa: E402
from openpyxl import load_workbook  # noqa: E402

from cogniz_eval.config import get_settings  # noqa: E402
from cogniz_eval.judge import _vertex_llm  # noqa: E402


def main(path: str):
    from ragas import EvaluationDataset, evaluate
    from ragas.llms import LangchainLLMWrapper
    from ragas.metrics import Faithfulness, ResponseRelevancy
    from langchain_google_vertexai import VertexAIEmbeddings
    from ragas.embeddings import LangchainEmbeddingsWrapper

    s = get_settings()
    df = pd.read_excel(path, sheet_name="Results")
    df = df[df["Cogniz answer"].notna() & (df["Cogniz result"].notna() | df["Golden result"].notna())]
    data = [{"user_input": r["Prompt"], "response": r["Cogniz answer"],
             "retrieved_contexts": [str(r["Cogniz result"] if pd.notna(r["Cogniz result"]) else r["Golden result"])]}
            for _, r in df.iterrows()]
    llm = LangchainLLMWrapper(_vertex_llm(s.judge_model, s.vertex_project, s.vertex_location, s.google_credentials))
    emb = LangchainEmbeddingsWrapper(VertexAIEmbeddings(model_name="text-embedding-005", project=s.vertex_project,
                                                        location=s.vertex_location))
    result = evaluate(EvaluationDataset.from_list(data), metrics=[Faithfulness(), ResponseRelevancy()], llm=llm, embeddings=emb)
    out = result.to_pandas()
    out.insert(0, "Test ID", df["Test ID"].tolist())
    with pd.ExcelWriter(path, engine="openpyxl", mode="a", if_sheet_exists="replace") as w:
        out.to_excel(w, sheet_name="Ragas", index=False)
    print(f"Ragas scores added to {path}")


if __name__ == "__main__":
    main(sys.argv[1])
