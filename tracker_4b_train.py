"""Local tracker-only QLoRA run. Keep the serving model unchanged."""
from argparse import Namespace

import mlx.core as mx
import numpy as np
from mlx_lm.lora import CONFIG_DEFAULTS, train_model

from finance_4b_train import MODEL, encode
from finance_chat import FinanceChat, tracker_messages
from tracker_4b_data import REPORTS, TRAIN, VALID, history_for

ADAPTER = "artifacts/tracker-4b-adapter"


def prepare(rows):
    return [(tracker_messages(question, REPORTS[state], history_for(previous)), answer, "tracker")
            for state, question, answer, *previous in rows]


if __name__ == "__main__":
    assert len(TRAIN) == 50
    chat = FinanceChat(adapter=None, model_id=MODEL)
    train = encode(chat.tokenizer, prepare(TRAIN))
    valid = encode(chat.tokenizer, prepare(VALID))
    print(f"Verified exact inference prefixes for {len(train)} training and {len(valid)} validation conversations.", flush=True)
    np.random.seed(619)
    config = dict(CONFIG_DEFAULTS, model=MODEL, data="50 curated SIP tracker conversations",
                  train=True, seed=619, batch_size=2, num_layers=4, iters=30,
                  learning_rate=2e-5, save_every=15, steps_per_eval=15, val_batches=-1,
                  max_seq_length=768, mask_prompt=True, adapter_path=ADAPTER)
    train_model(Namespace(**config), chat.model, train, valid)
    print(f"Peak training MLX allocation: {mx.get_peak_memory() / 2**30:.2f} GiB", flush=True)
