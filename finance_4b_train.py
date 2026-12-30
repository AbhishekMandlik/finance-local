"""Train QLoRA without changing the app's default checkpoint."""
from argparse import Namespace
from collections import Counter

import mlx.core as mx
import numpy as np
from mlx_lm.lora import CONFIG_DEFAULTS, train_model

from ambiguity_screen import render_prompt
from ambiguity_yes_no_training import TokenDataset
from finance_4b_data import split_data
from finance_chat import FinanceChat

MODEL = "Qwen/Qwen3-4B-MLX-4bit"
ADAPTER = "artifacts/finance-4b-adapter"


def encode(tokenizer, rows):
    dataset = TokenDataset()
    for messages, answer, _ in rows:
        prompt = render_prompt(tokenizer, messages)
        prefix = tokenizer.encode(prompt, add_special_tokens=False)
        full = tokenizer.encode(prompt + answer + "<|im_end|>", add_special_tokens=False)
        if full[:len(prefix)] != prefix or len(full) > 768:
            raise ValueError("Example exceeds the limit or its token prefix differs from inference.")
        dataset.append((full, len(prefix)))
    return dataset


if __name__ == "__main__":
    train, valid = split_data()
    print("Training examples:", len(train), Counter(row[2] for row in train), flush=True)
    print("Validation examples:", len(valid), flush=True)
    chat = FinanceChat(adapter=None, model_id=MODEL)
    train_set = encode(chat.tokenizer, train)
    valid_set = encode(chat.tokenizer, valid)
    print("All training and validation prefixes match the app", flush=True)
    np.random.seed(419)
    config = dict(CONFIG_DEFAULTS, model=MODEL, data="Finance Local tool and explanation examples",
                  train=True, seed=419, batch_size=2, num_layers=4, iters=108,
                  learning_rate=4e-5, save_every=54, steps_per_eval=54, val_batches=-1,
                  max_seq_length=768, mask_prompt=True, adapter_path=ADAPTER)
    train_model(Namespace(**config), chat.model, train_set, valid_set)
    print(f"Peak training MLX allocation: {mx.get_peak_memory() / 2**30:.2f} GiB", flush=True)
