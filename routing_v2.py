"""Evidence-backed routing and comparison of parser, base Qwen, and QLoRA."""
import argparse
import json
import statistics
import time
from pathlib import Path

from candidates import FIELDS, SYSTEM, extract, parser_only, request_text, required_guard, resolve
from engine import MODEL
from locked_cases import cases


FEW_SHOT = [
    ("₹1200 each month into a SIP over 4 years at 7% yearly.",
     {"action":"sip","monthly":"c1","annual_return":"c3","months":"c2"}),
    ("Project a SIP of INR 1600 per month for 25 months.",
     {"action":"sip","monthly":"c1","annual_return":None,"months":"c2"}),
    ("What is a recurring deposit?",
     {"action":"outside","monthly":None,"annual_return":None,"months":None}),
]


class Selector:
    def __init__(self, adapter=None):
        from mlx_lm import load

        self.model, self.tokenizer = load(MODEL, adapter_path=adapter)

    def predict(self, question, candidates):
        from mlx_lm import generate
        from mlx_lm.sample_utils import make_sampler

        messages = [{"role":"system","content":SYSTEM}]
        for example, output in FEW_SHOT:
            messages += [{"role":"user","content":request_text(example,extract(example))},
                         {"role":"assistant","content":json.dumps(output,separators=(",",":"))}]
        messages.append({"role":"user","content":request_text(question,candidates)})
        prompt = self.tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True, enable_thinking=False)
        suffix = "<think>\n\n</think>\n\n"
        if not prompt.endswith(suffix):
            prompt += suffix
        tokens = self.tokenizer.encode(prompt,add_special_tokens=False)
        return json.loads(generate(self.model,self.tokenizer,prompt=tokens,max_tokens=80,
                                   sampler=make_sampler(temp=0),verbose=False))


def route(question, selector=None):
    guard = required_guard(question)
    if guard:
        return guard
    candidates = extract(question)
    if selector is None:
        selection = parser_only(question, candidates)
        if selection["action"] == "outside":
            return {"action":"outside"}
    else:
        selection = selector.predict(question, candidates)
    try:
        return resolve(selection,candidates)
    except (TypeError,ValueError) as error:
        raise ValueError("Candidate selection is invalid") from error


def benchmark(kind, adapter, output):
    mx = None
    selector = None
    if kind != "parser":
        import mlx.core as mx

        mx.reset_peak_memory()
        selector = Selector(adapter)
        route("Project a SIP of INR 2200 monthly at 7% for 27 months.",selector)
    rows = []
    for index, (question, expected, family) in enumerate(cases(),1):
        started = time.perf_counter()
        try:
            actual = route(question,selector)
        except (ValueError,TypeError):
            actual = None
        rows.append(dict(question=question, expected=expected, actual=actual, family=family,
                         seconds=round(time.perf_counter()-started,5), guarded=required_guard(question) is not None))
        if index%20==0:
            print(kind,index,flush=True)
    metric = dict(count=len(rows), exact=sum(row["actual"]==row["expected"] for row in rows),
                  invalid=sum(row["actual"] is None for row in rows),
                  false_calculate=sum(row["expected"]["action"]!="sip" and (row["actual"] or {}).get("action")=="sip" for row in rows),
                  median_ms=round(statistics.median(row["seconds"] for row in rows)*1000,2),
                  unguarded_median_ms=round(statistics.median(row["seconds"] for row in rows if not row["guarded"])*1000,2))
    metric["by_action"] = {action: dict(
        total=sum(r["expected"]["action"]==action for r in rows),
        exact=sum(r["expected"]["action"]==action and r["actual"]==r["expected"] for r in rows),
    ) for action in ("sip","clarify","outside")}
    if mx:
        metric["peak_mlx_gib"] = round(mx.get_peak_memory()/2**30,3)
    output.parent.mkdir(exist_ok=True, parents=True)
    output.write_text(json.dumps({"metrics":metric,"cases":rows},indent=2,ensure_ascii=False)+"\n")
    print(json.dumps(metric),flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("kind",choices=["parser","base","tuned"])
    parser.add_argument("--adapter")
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    benchmark(args.kind,args.adapter,args.output)
