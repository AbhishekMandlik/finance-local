"""Compare per-amount yes/no scoring with the saved A/B/C development run."""
import argparse
import json

from ambiguity_rules import ASK
from ambiguity_screen import ROOT, ChoiceScorer, report

PROMPT = (
    "Message: {question}\n"
    "Amount: {amount}\n"
    "Has the user decided that this is what they themselves will invest each month?\n"
    "Answer Y or N."
)


def messages_for(question, amount):
    return [{"role": "user", "content": PROMPT.format(question=question, amount=amount)}]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--adapter")
    args = parser.parse_args()
    previous = json.loads((ROOT / "artifacts" / "ambiguity-screen.json").read_text())
    rows = previous["cases"]
    scorer = ChoiceScorer(args.adapter)
    calls = 0
    for row in rows:
        # Preserve the original trigger and guards for a matched comparison.
        if row["scores"] is None:
            row["yes_no"] = row["qwen"]
            continue
        scores = {}
        for label, amount in zip(("A", "B"), row["candidates"]):
            scores[label] = scorer.score_labels(
                messages_for(row["question"], amount["source"]), ("Y", "N")
            )
            calls += 1
        accepted = [label for label, score in scores.items() if score["Y"] > score["N"]]
        row["yes_no"] = accepted[0] if len(accepted) == 1 else ASK
        row["yes_no_scores"] = scores

    metrics = {
        "cases": len(rows),
        "scored_cases": sum("yes_no_scores" in row for row in rows),
        "scored_should_ask": sum("yes_no_scores" in row and row["expected"] == ASK for row in rows),
        "per_amount_calls": calls,
        "abc": report(rows, "qwen"),
        "yes_no": report(rows, "yes_no"),
    }
    output = "ambiguity-yes-no-tuned.json" if args.adapter else "ambiguity-yes-no.json"
    (ROOT / "artifacts" / output).write_text(
        json.dumps({"metrics": metrics, "cases": rows}, indent=2, ensure_ascii=False) + "\n"
    )
    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()
