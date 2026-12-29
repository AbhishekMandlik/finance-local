"""Compare the same ten personal-finance questions across local checkpoints."""
import argparse
import json
import statistics
import time
from pathlib import Path

import mlx.core as mx

from finance_chat import ADAPTER, FinanceChat
from engine import MODEL

QUESTIONS = (
    "If a fixed-rate bond costs more than face value, is current yield higher or lower than its coupon rate? Why?",
    "A bond shows a high yield to maturity. What checks should I make before taking that at face value?",
    "I ran a SIP projection at 9%. What could make the amount I actually get lower?",
    "In simple terms, why does each monthly SIP instalment earn a different amount by the end?",
    "A company shows P/E of 12 and weakening operating cash flow. What concrete checks should I make in its filings?",
    "How can a very high ROE coexist with weak operating cash flow?",
    "The shareholding table shows promoters have pledged shares. What could go wrong and what should I look up?",
    "I may need my emergency savings in three months. What are the tradeoffs of putting them in an equity fund?",
    "I have extra cash and a loan. How do I decide whether to prepay the loan or invest the money?",
    "What is the current yield and market price of an HDFC Bank bond today?",
)
MODELS = {
    "base": (MODEL, None),
    "tuned": (MODEL, ADAPTER),
    "4b": ("Qwen/Qwen3-4B-MLX-4bit", None),
    "3.5-4b": ("mlx-community/Qwen3.5-4B-MLX-4bit", None),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=MODELS)
    args = parser.parse_args()
    model, adapter = MODELS[args.mode]
    mx.reset_peak_memory()
    chat = FinanceChat(adapter=adapter, model_id=model)
    rows = []
    for question in QUESTIONS:
        started = time.perf_counter()
        reply = chat.answer(question)["message"]
        rows.append({"question": question, "reply": reply, "seconds": round(time.perf_counter() - started, 2)})
        print(f"{len(rows)}/{len(QUESTIONS)}", flush=True)
    result = {
        "mode": args.mode, "model": model,
        "median_seconds": round(statistics.median(row["seconds"] for row in rows), 2),
        "peak_mlx_gib": round(mx.get_peak_memory() / 2**30, 2),
        "answers": rows,
    }
    output = Path(__file__).resolve().parent / "artifacts" / f"finance-answers-{args.mode}.json"
    output.parent.mkdir(exist_ok=True)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
