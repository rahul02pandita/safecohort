"""Show how the pipeline responds to bad inputs:  python run_bad_inputs.py"""
import sys

from clinical.break_tests import run_bad_inputs

results = run_bad_inputs()
for r in results:
    print(f"[{'PASS' if r['passed'] else 'FAIL'}] {r['test']}\n   Input:    {r['input']}\n   Response: {r['response']}")
    if r["answer_after"] is not None:
        print(f"   Research answer: {r['answer_before']} before, {r['answer_after']} after")
    print()
sys.exit(0 if all(r["passed"] for r in results) else 1)
