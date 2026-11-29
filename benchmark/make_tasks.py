"""Build benchmark/tasks.jsonl from MBPP (sanitized) with a fixed dev/val/heldout split.
Run on the VPS (needs `pip install datasets`). Pick a SMALL base model so there is headroom."""
import json, random
from datasets import load_dataset, concatenate_datasets
ds = load_dataset("google-research-datasets/mbpp", "sanitized")
all_ = concatenate_datasets([ds[s] for s in ds])
items = []
for r in all_:
    text = r.get("prompt") or r.get("text")
    tests = "\n".join(r["test_imports"]) + "\n" + "\n".join(r["test_list"])
    prompt = f"{text}\nYour code should pass this test:\n{r['test_list'][0]}"
    items.append({"id": r["task_id"], "prompt": prompt, "tests": tests})
random.Random(1234).shuffle(items)
splits = [("dev", 60), ("val", 100), ("heldout", 150)]
i = 0
with open("benchmark/tasks.jsonl", "w") as f:
    for name, n in splits:
        for t in items[i:i + n]:
            f.write(json.dumps({**t, "split": name}) + "\n")
        i += n
print("wrote", i, "tasks")
