"""Train a one-token SIP commitment adapter on fresh synthetic contrasts."""
from argparse import Namespace
from collections import Counter
from itertools import chain
import random

import numpy as np
from mlx_lm.lora import CONFIG_DEFAULTS, train_model

from ambiguity_screen import ROOT, ChoiceScorer, encode_label, render_prompt
from ambiguity_yes_no import messages_for
from engine import MODEL


COMMITMENTS = (
    ("I've budgeted {a} every month for this SIP.", "My budget could accommodate {a} every month for this SIP."),
    ("My standing instruction will be {a} each month.", "I'm weighing a standing instruction of {a} each month."),
    ("I'd wondered if {a} was affordable, but that's what I'm investing monthly.",
     "I'd planned on {a} monthly, but I need to decide again."),
    ("The most I can spare is {a} a month, and I've committed all of it to the SIP.",
     "The most I can spare is {a} a month, and I may invest less."),
    ("If you need my monthly SIP amount, I've already set it at {a}.",
     "If my expenses fall, I might start a SIP at {a} monthly."),
    ("I could increase it later. For now my monthly SIP is fixed at {a}.",
     "I could start at {a} each month. I'm still comparing my options."),
    ("It took some thought, and my final SIP amount is {a} per month.",
     "It might end up being {a} per month once I work through my expenses."),
    ("I haven't chosen a fund yet. My monthly SIP budget is firmly {a}.",
     "I've picked the fund. I haven't approved the suggested {a} monthly contribution."),
)
OWNERSHIP = (
    "The figure from my aunt's statement is {a} each month. My monthly order will be {b}.",
    "I'll invest {a} monthly. The {b} figure is the monthly amount our adviser uses herself.",
    "The {a} monthly debit is mine. Separately, my flatmate has a monthly SIP of {b}.",
    "For my SIP I authorized {b} a month. The {a} monthly example came from a coworker.",
)
CORRECTIONS = (
    "My draft used {a} monthly. I crossed it out and set the SIP to {b} each month.",
    "Use {a} for each month's contribution. Disregard the {b} I mentioned earlier.",
    "I settled on {b} monthly after revising the original {a} estimate.",
    "The new monthly debit is {a}. The superseded monthly instruction was {b}.",
)


def examples(seed, repeats, validation=False):
    rng = random.Random(seed)
    values = range(1605, 12705, 50) if validation else range(1600, 12700, 50)
    for _ in range(repeats):
        for yes, no in COMMITMENTS:
            a = f"₹{rng.choice(values):,}"
            yield yes.format(a=a), a, "Y"
            yield no.format(a=a), a, "N"
        for index, template in enumerate(chain(OWNERSHIP, CORRECTIONS)):
            a, b = (f"₹{value:,}" for value in rng.sample(values, 2))
            question = template.format(a=a, b=b)
            use_a = index in (1, 2, 5, 7)
            yield question, a if use_a else b, "Y"
            yield question, b if use_a else a, "N"


def prepare(tokenizer, rows):
    dataset = []
    for question, amount, label in rows:
        prompt = render_prompt(tokenizer, messages_for(question, amount))
        prefix = tokenizer.encode(prompt, add_special_tokens=False)
        tokens = encode_label(tokenizer, prompt, label, prefix)
        dataset.append((tokens, len(prefix)))
    return dataset


class TokenDataset(list):
    """Supply already-tokenized examples to the MLX-LM dataset cache."""

    @staticmethod
    def process(example):
        return example


def main():
    scorer = ChoiceScorer()
    train_rows = list(examples(241, 10))
    valid_rows = list(examples(650, 2, validation=True))
    train_set = TokenDataset(prepare(scorer.tokenizer, train_rows))
    valid_set = TokenDataset(prepare(scorer.tokenizer, valid_rows))
    tokens, offset = train_set[0]
    rendered = scorer.tokenizer.decode(tokens[:offset])
    question, amount, label = train_rows[0]
    inference = render_prompt(scorer.tokenizer, messages_for(question, amount))
    assert rendered == inference and inference.endswith("<think>\n\n</think>\n\n")
    assert scorer.tokenizer.decode(tokens[offset:]) == label
    print(f"Verified training/inference prefix through the empty think block:\n{rendered}{label}", flush=True)
    print(f"Train {Counter(row[2] for row in train_rows)}; validation {Counter(row[2] for row in valid_rows)}", flush=True)
    np.random.seed(241)
    config = dict(
        CONFIG_DEFAULTS, model=MODEL, data="synthetic SIP contrasts",
        train=True, seed=241, batch_size=4,
        num_layers=4, iters=80, learning_rate=1e-4, save_every=80,
        steps_per_eval=40, val_batches=8, max_seq_length=256, mask_prompt=True,
        adapter_path=str(ROOT / "artifacts" / "yes-no-adapter"),
    )
    train_model(Namespace(**config), scorer.model, train_set, valid_set)


if __name__ == "__main__":
    main()
