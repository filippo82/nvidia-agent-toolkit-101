"""Candidate-only execution. Expected answers and tests stay on the host."""

import contextlib
import json
import runpy
import sys


class Discard:
    def write(self, text):
        return len(text)

    def flush(self):
        pass


inputs = json.load(sys.stdin)
output = sys.stdout
try:
    with contextlib.redirect_stdout(Discard()), contextlib.redirect_stderr(Discard()):
        solve = runpy.run_path("/candidate/solution.py")["solve"]
        results, mutated = [], []
        for value in inputs:
            before = json.dumps(value, sort_keys=True)
            results.append(solve(value))
            mutated.append(json.dumps(value, sort_keys=True) != before)
    output.write(json.dumps({"results": results, "mutated": mutated}, allow_nan=False))
except BaseException:
    output.write('{"candidate_error":true}')
