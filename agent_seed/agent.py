import json, sys
from llm import llm

SYSTEM = "You are an expert Python programmer. Reply with only the complete Python code, no explanation."

def solve(prompt):
    return llm(prompt, system=SYSTEM)

if __name__ == "__main__":
    task = json.load(sys.stdin)
    print(solve(task["prompt"]))
