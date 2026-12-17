"""Frozen coding/data suite v1.0.0; references never enter the agent sandbox."""

import csv
import hashlib
import io
import json
import random
from collections import Counter, defaultdict
from decimal import Decimal

VERSION = "coding-data-1.0.2"
CATEGORIES = ("python", "data", "repair", "workflow")

# Public contracts plus trusted reference implementations for hidden input checks.
FUNCTIONS = {
    "brackets": (
        "Return whether (), [] and {} brackets are balanced and correctly nested. "
        "Ignore every other character. The input is a string; return a boolean.",
        """def solve(value):
    stack = []
    for c in value:
        if c in "([{": stack.append(c)
        elif c in ")]}":
            if not stack or stack.pop() != dict(zip(")]}", "([{ ".strip()))[c]: return False
    return not stack
""",
    ),
    "ranges": (
        "Parse a comma-separated string of integers or inclusive start:end ranges. "
        "Return sorted unique integers. Ignore empty or malformed tokens and descending ranges. "
        "Negative integers and surrounding whitespace are valid.",
        """def solve(value):
    result = set()
    for token in value.split(','):
        try:
            parts = [int(x.strip()) for x in token.split(':')]
            if len(parts) == 1: result.add(parts[0])
            elif len(parts) == 2: result.update(range(parts[0], parts[1] + 1))
        except ValueError: pass
    return sorted(result)
""",
    ),
    "group_records": (
        "Given a list of JSON objects, sum value by group. Include only records with a string "
        "group and an integer value; booleans are not integers for this task. Ignore other "
        "records and return an object of totals.",
        """def solve(value):
    result = {}
    for r in value:
        if isinstance(r, dict) and isinstance(r.get('group'), str) and type(r.get('value')) is int:
            result[r['group']] = result.get(r['group'], 0) + r['value']
    return result
""",
    ),
    "paths": (
        "Normalize a relative slash-separated path: remove empty and '.' components, resolve "
        "'..', and return '.' for an empty result. Return null for absolute paths or an attempt "
        "to move above the starting directory. Backslashes are ordinary characters.",
        """def solve(value):
    if value.startswith('/'): return None
    parts = []
    for x in value.split('/'):
        if x in ('', '.'): continue
        if x == '..':
            if not parts: return None
            parts.pop()
        else: parts.append(x)
    return '/'.join(parts) or '.'
""",
    ),
    "roman": (
        "Convert an integer from 1 through 3999 to its canonical uppercase Roman numeral, "
        "using subtractive notation. Return null for anything outside that integer domain, "
        "including booleans.",
        """def solve(value):
    if type(value) is not int or not 1 <= value <= 3999: return None
    result = ''
    for n, s in [(1000,'M'),(900,'CM'),(500,'D'),(400,'CD'),(100,'C'),(90,'XC'),(50,'L'),
                 (40,'XL'),(10,'X'),(9,'IX'),(5,'V'),(4,'IV'),(1,'I')]:
        q, value = divmod(value, n)
        result += s * q
    return result
""",
    ),
    "clamp": (
        "Input is [numbers, lower, upper]. Return each number clamped inclusively to the "
        "bounds. If the bounds are reversed, swap them first. Preserve input order.",
        """def solve(value):
    values, lo, hi = value
    lo, hi = sorted((lo, hi))
    return [min(hi, max(lo, x)) for x in values]
""",
    ),
    "unique": (
        "Return the first occurrence of each JSON value in a list, preserving order. "
        "Values can include nested lists and objects. Equality is Python == equality.",
        """def solve(value):
    result = []
    for x in value:
        if x not in result: result.append(x)
    return result
""",
    ),
    "runs": (
        "Run-length encode a list as [[value, count], ...] for consecutive equal values. "
        "Do not merge separated runs; handle empty input and nested JSON values.",
        """def solve(value):
    result = []
    for x in value:
        if result and result[-1][0] == x: result[-1][1] += 1
        else: result.append([x, 1])
    return result
""",
    ),
    "windows": (
        "Input is [numbers, k]. Return sums of all consecutive windows of exactly k values. "
        "Return [] when k <= 0 or k exceeds the list length. Include the final window.",
        """def solve(value):
    values, k = value
    if k <= 0: return []
    return [sum(values[i:i+k]) for i in range(len(values) - k + 1)]
""",
    ),
    "intervals": (
        "Normalize each [start,end] pair by swapping reversed endpoints, sort the intervals, "
        "and merge overlapping or touching intervals. Return a list of [start,end] pairs; "
        "empty input returns []. Do not modify the caller's input.",
        """def solve(value):
    result = []
    for lo, hi in sorted(sorted(pair) for pair in value):
        if result and lo <= result[-1][1]: result[-1][1] = max(result[-1][1], hi)
        else: result.append([lo, hi])
    return result
""",
    ),
}

FUNCTION_FAMILIES = list(FUNCTIONS)
FILE_FAMILIES = {
    "csv_totals": "Read input.csv (group,amount), sum exact decimal amounts by group, and write "
    "result.json as an object mapping each group to a fixed two-decimal string.",
    "json_counts": "Read input.jsonl. Skip invalid JSON lines and values that are not objects "
    "with a string group. Write result.json mapping each group to its count.",
    "csv_latest": "Read input.csv (id,revision,value). For each id retain the row with greatest "
    "integer revision, choosing the last row on a tie. Write result.json as a list "
    "of objects {id,revision,value}, sorted by id; revision must be an integer.",
    "json_flatten": "Flatten the object in input.json into result.json using dotted key paths. "
    "Recurse only into nonempty objects. Preserve arrays, null and empty objects "
    "as leaf values. Input keys never contain dots.",
    "csv_join": "Read users.csv (id,name) and orders.csv (user_id,cents). Ignore orders with "
    "unknown users. Write result.json listing every user sorted by id as "
    "{id,name,orders,cents}, including users with no orders. cents is an integer sum.",
    "inventory": "Read stock.json (object of integer quantities) and changes.json (list of "
    "{item,delta}). Apply every change, treating new items as zero. Write result.json "
    "as {stock: updated_object, negative: sorted_list_of_negative_items}. Also write "
    "report.txt with one item=quantity line per item, sorted by item, ending in newline.",
    "logs": "Read input.jsonl log records {day,level,message}. Write result.json with counts "
    "per day then level (nested objects). Write errors.txt with messages whose level "
    "equals ERROR, in input order, each followed by newline; empty means an empty file.",
    "split_records": "Read input.csv (id,name,active). active is true iff its stripped, lowercase "
    "value is 'true'. Write active.csv with header id,name, containing active "
    "rows sorted lexicographically by id. Write result.json as {total: row_count, "
    "active: active_row_count, names: sorted_unique_active_names}.",
    "file_index": "Recursively index .txt files under files/ (case-sensitive extension). Write "
    "result.json as a list sorted by relative POSIX path, containing {path,lines,words} "
    "for each file. lines uses Python str.splitlines(), words uses str.split(). "
    "Decode text as UTF-8; ignore files with other extensions.",
    "reconcile": "Read left.json and right.json, each an object mapping string IDs to integer "
    "cents. Write result.json as {only_left: sorted_ids, only_right: sorted_ids, "
    "changed: sorted_common_ids_with_different_values}. Also write differences.csv "
    "with header id,left,right containing just changed IDs in sorted order.",
}


def reference(family, value):
    namespace = {}
    exec(FUNCTIONS[family][1], namespace)
    return namespace["solve"](value)


def buggy_reference(family):
    old, new = {
        "clamp": ("lo, hi = sorted((lo, hi))", "# bounds are already ordered"),
        "unique": ("if x not in result:", "if not result or result[-1] != x:"),
        "runs": ("return result", "return result[:-1]"),
        "windows": ("len(values) - k + 1", "len(values) - k"),
        "intervals": ("lo <= result[-1][1]", "lo < result[-1][1]"),
    }[family]
    return FUNCTIONS[family][1].replace(old, new)


def hidden_inputs(family, rng, difficulty):
    n = {"easy": 4, "medium": 10, "hard": 25}[difficulty]

    def numbers():
        return [rng.randint(-20, 20) for _ in range(rng.randrange(n + 1))]

    if family == "brackets":
        return ["", "([])", "([)]", "text {x[0]}", ")(", "((", "}"] + [
            "".join(rng.choices("()[]{}abc", k=n)) for _ in range(12)
        ]
    if family == "ranges":
        return ["", "1,2,2", "-3:-1,2:4", "bad,3:1,1:2:3", " 2 , -1 "] + [
            f"{rng.randrange(-n, 0)}:{rng.randrange(n)},{rng.randrange(n)},bad" for _ in range(12)
        ]
    if family == "group_records":
        return [
            [],
            [{"group": "é", "value": 1}, {"group": "é", "value": -2}],
            [{"group": "x", "value": True}, None, {"group": 4, "value": 1}],
        ] + [
            [{"group": rng.choice(["a", "b", "", "é"]), "value": x} for x in numbers()]
            for _ in range(12)
        ]
    if family == "paths":
        return ["", ".", "a/../b", "../a", "/a", "a//b/./c/..", "é/../ok", "a/../../x"] + [
            "/".join(rng.choices(["a", "b", "..", ".", ""], k=n)) for _ in range(12)
        ]
    if family == "roman":
        return [0, 1, 4, 9, 40, 90, 400, 900, 3999, 4000, -1, True, "4"] + [
            rng.randint(1, 3999) for _ in range(12)
        ]
    if family == "clamp":
        return [[[], 0, 1], [[-1, 0, 1, 2], 0, 1], [[-1, 2], 3, -3]] + [
            [numbers(), rng.randint(-10, 10), rng.randint(-10, 10)] for _ in range(12)
        ]
    if family == "unique":
        return [[], [1, 1, 2, 1], [[1], [1], {"x": 1}, {"x": 1}], [False, 0, True, 1]] + [
            numbers() for _ in range(12)
        ]
    if family == "runs":
        return [[], [1], [1, 1, 2, 1], [[1], [1], []]] + [
            rng.choices([0, 1, 2, None], k=n) for _ in range(12)
        ]
    if family == "windows":
        return [[[], 1], [[1, 2, 3], 1], [[1, 2, 3], 3], [[1, 2], 0], [[1], 4]] + [
            [numbers(), rng.randint(-1, n + 1)] for _ in range(12)
        ]
    return [[], [[3, 1], [2, 4]], [[1, 2], [2, 3]], [[5, 7], [1, 2]]] + [
        [[rng.randint(-n, n), rng.randint(-n, n)] for _ in range(n)] for _ in range(12)
    ]


def csv_text(columns, rows):
    stream = io.StringIO(newline="")
    writer = csv.writer(stream, lineterminator="\n")
    writer.writerow(columns)
    writer.writerows(rows)
    return stream.getvalue()


def file_fixture(family, rng, difficulty):
    n = {"easy": 4, "medium": 18, "hard": 65}[difficulty]

    def j(x):
        return json.dumps(x, ensure_ascii=False)

    groups = ["apple", "pear", "café", "with,comma", ""]
    if family == "csv_totals":
        rows = [(rng.choice(groups), f"{rng.randint(-900, 900) / 100:.2f}") for _ in range(n)]
        return {"input.csv": csv_text(["group", "amount"], rows)}
    if family == "json_counts":
        rows = [j({"group": rng.choice(groups)}) for _ in range(n)] + ["bad{", "null", "{}"]
        return {"input.jsonl": "\n".join(rows) + "\n"}
    if family == "csv_latest":
        rows = [(f"id{rng.randrange(4)}", rng.randint(-2, 5), rng.choice(groups)) for _ in range(n)]
        return {"input.csv": csv_text(["id", "revision", "value"], rows)}
    if family == "json_flatten":
        obj = {
            f"key{i}": {"a": rng.randint(-99, 99), "b": [i, None], "empty": {}} for i in range(n)
        }
        obj.update({"null": None, "é": {"leaf": False}})
        return {"input.json": j(obj)}
    if family == "csv_join":
        return {
            "users.csv": csv_text(["id", "name"], [(str(i), groups[i]) for i in range(5)]),
            "orders.csv": csv_text(
                ["user_id", "cents"],
                [(str(rng.randrange(7)), rng.randint(-50, 500)) for _ in range(n)],
            ),
        }
    if family == "inventory":
        return {
            "stock.json": j({x: rng.randrange(8) for x in groups}),
            "changes.json": j(
                [
                    {"item": rng.choice([*groups, "new"]), "delta": rng.randint(-6, 6)}
                    for _ in range(n)
                ]
            ),
        }
    if family == "logs":
        return {
            "input.jsonl": "\n".join(
                j(
                    {
                        "day": f"2026-01-{rng.randrange(1, 4):02d}",
                        "level": rng.choice(["INFO", "ERROR", "WARN"]),
                        "message": f"event {i} café",
                    }
                )
                for i in range(n)
            )
            + "\n"
        }
    if family == "split_records":
        return {
            "input.csv": csv_text(
                ["id", "name", "active"],
                [
                    (f"id{i}", rng.choice(groups), rng.choice(["true", " True ", "false", "0", ""]))
                    for i in range(n)
                ],
            )
        }
    if family == "file_index":
        files = {
            f"files/sub{i % 3}/file{i}.txt": "hello café\n" * rng.randrange(4) for i in range(n)
        }
        return {**files, "files/ignored.csv": "ignore", "files/UPPER.TXT": "ignore"}
    return {
        "left.json": j({str(i): rng.randint(-99, 99) for i in range(n)}),
        "right.json": j({str(i): rng.randint(-99, 99) for i in range(2, n + 2)}),
    }


def expected_files(family, files):
    def read(name):
        return json.loads(files[name])

    def rows(name):
        return list(csv.DictReader(io.StringIO(files[name])))

    extras = {}
    if family == "csv_totals":
        totals = defaultdict(Decimal)
        for row in rows("input.csv"):
            totals[row["group"]] += Decimal(row["amount"])
        result = {key: f"{value:.2f}" for key, value in totals.items()}
    elif family == "json_counts":
        result = Counter()
        for line in files["input.jsonl"].splitlines():
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict) and isinstance(row.get("group"), str):
                result[row["group"]] += 1
    elif family == "csv_latest":
        latest = {}
        for row in rows("input.csv"):
            row["revision"] = int(row["revision"])
            if row["id"] not in latest or row["revision"] >= latest[row["id"]]["revision"]:
                latest[row["id"]] = row
        result = [latest[k] for k in sorted(latest)]
    elif family == "json_flatten":
        result = {}

        def walk(obj, prefix):
            for key, value in obj.items():
                path = f"{prefix}.{key}" if prefix else key
                if isinstance(value, dict) and value:
                    walk(value, path)
                else:
                    result[path] = value

        walk(read("input.json"), "")
    elif family == "csv_join":
        users = {r["id"]: {**r, "orders": 0, "cents": 0} for r in rows("users.csv")}
        for row in rows("orders.csv"):
            if row["user_id"] in users:
                u = users[row["user_id"]]
                u["orders"] += 1
                u["cents"] += int(row["cents"])
        result = [users[k] for k in sorted(users)]
    elif family == "inventory":
        stock = read("stock.json")
        for row in read("changes.json"):
            stock[row["item"]] = stock.get(row["item"], 0) + row["delta"]
        result = {"stock": stock, "negative": sorted(k for k, v in stock.items() if v < 0)}
        extras["report.txt"] = "".join(f"{k}={stock[k]}\n" for k in sorted(stock))
    elif family == "logs":
        result, messages = {}, []
        for line in files["input.jsonl"].splitlines():
            row = json.loads(line)
            day = result.setdefault(row["day"], {})
            day[row["level"]] = day.get(row["level"], 0) + 1
            if row["level"] == "ERROR":
                messages.append(row["message"])
        extras["errors.txt"] = "".join(x + "\n" for x in messages)
    elif family == "split_records":
        data = rows("input.csv")
        active = sorted(
            (r for r in data if r["active"].strip().lower() == "true"), key=lambda r: r["id"]
        )
        result = {
            "total": len(data),
            "active": len(active),
            "names": sorted({r["name"] for r in active}),
        }
        extras["active.csv"] = csv_text(["id", "name"], [(r["id"], r["name"]) for r in active])
    elif family == "file_index":
        result = [
            {
                "path": k.removeprefix("files/"),
                "lines": len(v.splitlines()),
                "words": len(v.split()),
            }
            for k, v in sorted(files.items())
            if k.endswith(".txt")
        ]
    else:
        left, right = read("left.json"), read("right.json")
        changed = sorted(k for k in left.keys() & right.keys() if left[k] != right[k])
        result = {
            "only_left": sorted(left.keys() - right.keys()),
            "only_right": sorted(right.keys() - left.keys()),
            "changed": changed,
        }
        extras["differences.csv"] = csv_text(
            ["id", "left", "right"], [(k, left[k], right[k]) for k in changed]
        )
    return {"result.json": json.dumps(result, ensure_ascii=False), **extras}


def generate(split="main", seed=42):
    if split not in {"main", "pilot"}:
        raise ValueError("Unknown suite split")
    tasks = []
    for category in CATEGORIES:
        families = (
            FUNCTION_FAMILIES[:5]
            if category == "python"
            else FUNCTION_FAMILIES[5:]
            if category == "repair"
            else list(FILE_FAMILIES)[:5]
            if category == "data"
            else list(FILE_FAMILIES)[5:]
        )
        for family in families:
            for variant in range(5 if split == "main" else 1):
                difficulty = ["easy", "medium", "medium", "medium", "hard"][variant]
                if split == "pilot":
                    difficulty = "medium"
                identity = f"{split}-{family}-{variant}"
                digest = hashlib.sha256(f"{VERSION}:{seed}:{identity}".encode()).hexdigest()
                rng = random.Random(int(digest[:16], 16))
                task = {
                    "id": identity,
                    "category": category,
                    "family": family,
                    "difficulty": difficulty,
                    "suite_version": VERSION,
                    "tool_required": True,
                }
                if category in {"python", "repair"}:
                    task["files"] = {
                        "example.json": json.dumps(hidden_inputs(family, rng, "easy")[-3:])
                    }
                    if category == "repair":
                        task["files"]["solution.py"] = buggy_reference(family)
                    task["tests"] = hidden_inputs(family, rng, difficulty)
                    task["expected"] = [reference(family, x) for x in task["tests"]]
                    task["outputs"] = ["solution.py"]
                    action = "Repair the provided" if category == "repair" else "Create"
                    instruction = (
                        f"{action} self-contained solution.py containing solve(value) "
                        f"(standard-library imports only). {FUNCTIONS[family][0]}"
                    )
                else:
                    task["files"] = file_fixture(family, rng, difficulty)
                    task["expected"] = expected_files(family, task["files"])
                    task["outputs"] = list(task["expected"])
                    instruction = FILE_FAMILIES[family]
                task["question"] = (
                    "Work only in /sandbox/work/evaluation using terminal/file tools and Python's "
                    "standard library. Inputs are already there. "
                    "Keep string IDs as strings; whenever sorted strings or IDs are requested, "
                    "use lexicographic order (not numeric order). "
                    + instruction
                    + " Use tools to inspect the inputs, implement the task and run checks. "
                    "Leave all required output files there. Do not just describe a solution. "
                    "Final reply can be short; the files are independently graded."
                )
                tasks.append(task)
    return tasks


def schedule(tasks, repeats, seed=42):
    rng = random.Random(seed)
    pairs = [(t, r) for t in tasks for r in range(repeats)]
    rng.shuffle(pairs)
    first = ["baseline"] * (len(pairs) // 2) + ["routed"] * (len(pairs) - len(pairs) // 2)
    rng.shuffle(first)
    return [
        {
            "case_id": f"{t['id']}-r{r}-{c}",
            "task_id": t["id"],
            "repeat": r,
            "condition": c,
            "family": t["family"],
            "category": t["category"],
            "difficulty": t["difficulty"],
            "directory": f"{c}/{t['id']}-r{r}",
        }
        for (t, r), condition in zip(pairs, first, strict=True)
        for c in (condition, "routed" if condition == "baseline" else "baseline")
    ]
