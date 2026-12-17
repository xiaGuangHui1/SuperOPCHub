"""Collect public research, compile bounded ranking candidates and run offline trials."""

import argparse
import hashlib
import html
import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

from services.evolve.lab import ZONE

API = Path(__file__).resolve().parents[2]
SOURCES = {
    "paper": "https://arxiv.org/abs/2210.11934",
    "recent": "https://arxiv.org/list/cs.IR/recent",
    "project": "https://api.github.com/repos/castorini/pyserini/releases/latest",
    "engine": "https://www.elastic.co/docs/reference/elasticsearch/rest-apis/reciprocal-rank-fusion",
}


def digest(b):
    return hashlib.sha256(b).hexdigest()


def clean(text):
    return " ".join(html.unescape(re.sub("<[^>]+>", " ", text)).split())[:180]


def parse(key, text):
    if key == "project":
        obj = json.loads(text)
        return [clean(obj["tag_name"] + " " + obj["published_at"])]
    if key == "recent":
        titles = re.findall(
            r"list-title mathjax[^>]*>.*?</span>(.*?)</div>", text, re.DOTALL
        )
        return [
            clean(t)
            for t in titles
            if re.search("retriev|rank|search|fusion", t, re.IGNORECASE)
        ][:6]
    return [clean(re.search(r"<title>(.*?)</title>", text, re.DOTALL).group(1))]


def collect():
    sources = {}
    for key, url in SOURCES.items():
        try:
            data = subprocess.check_output(
                [
                    "curl",
                    "-fsS",
                    "--proto",
                    "=https",
                    "--max-time",
                    "12",
                    "--max-filesize",
                    "4000000",
                    url,
                ],
                timeout=15,
                stderr=subprocess.DEVNULL,
            )
            items = parse(key, data.decode())
            if not items or not all(items):
                raise ValueError("empty")
            sources[key] = {
                "url": url,
                "items": items,
                "digest": digest(json.dumps(items).encode()),
            }
        except (
            OSError,
            subprocess.SubprocessError,
            ValueError,
            KeyError,
            AttributeError,
            TypeError,
        ) as exc:
            sources[key] = {"url": url, "error": type(exc).__name__}
    return sources


# Only locally defined expressions and validated numeric constants enter the program.
def compile_candidate(family, weight):
    if type(weight) is not int or weight not in (1, 2, 4):
        raise ValueError("unknown weight")
    expression = {
        "rrf": f"1/(10+i+1)+{weight}/(10+order.index(i)+1)",
        "linear": f"(n-i)/n+{weight}*e[i]/max(e)",
    }[family]
    return f"""import json,sys
def rank(e):
    n=len(e)
    if not any(e):
        return list(range(n))
    order=sorted(range(n),key=lambda i:-e[i])
    return sorted(range(n),key=lambda i:-({expression}))
print(json.dumps([rank(e) for e in json.load(sys.stdin)]))
"""


def run(code, inputs):
    with tempfile.TemporaryDirectory() as tmp:
        result = subprocess.run(
            [sys.executable, "-I", "-S", "-B", "-c", code],
            cwd=tmp,
            env={},
            input=json.dumps(inputs),
            text=True,
            timeout=6,
            capture_output=True,
            check=True,
        )
    ranks = json.loads(result.stdout)
    if len(ranks) != len(inputs) or any(
        sorted(order) != list(range(len(e)))
        for order, e in zip(ranks, inputs, strict=True)
    ):
        raise ValueError("invalid permutation")
    return ranks


def fixtures(size=8):
    from services.local_search import query

    if not query.DB_PATH.is_file():
        raise FileNotFoundError("缺少本地索引")
    rows = []
    for case in json.loads((API / "evals/cases.json").read_text()):
        res = query.search(case["demand"], size=size)
        terms = {t.casefold() for t in res["tokens"] if len(t) > 1}
        evidence = []
        relevant = []
        for item in res["items"]:
            profile = " ".join(
                str(item.get(k) or "") for k in ("role", "skills", "summary", "name")
            ).casefold()
            evidence.append(sum(t in profile for t in terms))
            relevant.append(
                item.get("role") in case.get("expect_roles", [])
                or any(k.casefold() in profile for k in case.get("expect_keywords", []))
            )
        rows.append({"id": case["id"], "e": evidence, "labels": relevant})
    return rows


def score(rows, orders):
    hits = empty = positive = negative = 0
    details = {}
    for row, order in zip(rows, orders, strict=True):
        if row["id"].startswith("L1-"):
            positive += 1
            ok = any(row["labels"][i] for i in order[:3])
            hits += ok
        else:
            negative += 1
            ok = not order
            empty += ok
        details[row["id"]] = ok
    return {
        "hits": hits,
        "positive": positive,
        "empty": empty,
        "negative": negative,
        "cases": details,
    }


def trial(rows, code=None):
    inputs = [r["e"] for r in rows]
    orders = run(code, inputs) if code else [list(range(len(e))) for e in inputs]
    return score(rows, orders)


def experiment(rows, sources, wider=None):
    # Fixed split by case number, prior to candidate selection.
    dev = [r for r in rows if int(r["id"].split("-")[1]) % 3]
    check = [r for r in rows if r not in dev]
    if not dev or not check:
        raise ValueError("missing split")
    families = []
    if (
        "reciprocal rank fusion"
        in str(sources.get("engine", {}).get("items", "")).lower()
    ):
        families.append("rrf")
    if "fusion functions" in str(sources.get("paper", {}).get("items", "")).lower():
        families.append("linear")
    if not families:
        return {"status": "缺少可核验的融合资料，跳过实验"}, None
    gaps = [r["id"] for r in dev if r["id"].startswith("L1-") and not any(r["labels"])]
    pools = {8: rows}
    if gaps and wider is not None:
        if [r["id"] for r in wider] != [r["id"] for r in rows]:
            raise ValueError("unaligned cases")
        pools[24] = wider
    dev_ids = {r["id"] for r in dev}
    candidates = []
    for depth, pool in pools.items():
        development = [r for r in pool if r["id"] in dev_ids]
        for family in families:
            for weight in (1, 2, 4):
                code = compile_candidate(family, weight)
                result = trial(development, code)
                candidates.append(
                    {
                        "family": family,
                        "depth": depth,
                        "weight": weight,
                        "hits": result["hits"],
                        "empty": result["empty"],
                    }
                )
    best = max(
        candidates, key=lambda c: (c["hits"], c["empty"], -c["depth"], -c["weight"])
    )
    code = compile_candidate(best["family"], best["weight"])
    before = trial(check)
    validation = [r for r in pools[best["depth"]] if r["id"] not in dev_ids]
    after = trial(validation, code)
    wins = [k for k, v in after["cases"].items() if v and not before["cases"][k]]
    losses = [k for k, v in after["cases"].items() if not v and before["cases"][k]]
    return {
        "hypothesis": (
            "扩大召回再融合简介和原排名，能否找回缺失的正例？"
            if gaps
            else "融合原排序与简介覆盖度能否提高前三命中？"
        ),
        "missing_in_dev": gaps,
        "recovered_in_pool": [
            r["id"] for r in pools.get(24, []) if r["id"] in gaps and any(r["labels"])
        ],
        "development": trial(dev),
        "candidates": candidates,
        "selected": best,
        "before": before,
        "after": after,
        "wins": wins,
        "losses": losses,
        "status": "仅建议人工复核" if wins and not losses else "未通过，维持原排序",
        "code_sha256": digest(code.encode()),
    }, code


def save(folder, name, content):
    path = folder / name
    path.write_text(content, encoding="utf-8")
    if path.read_text(encoding="utf-8") != content:
        raise OSError("write verification failed")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    os.umask(0o077)
    now = datetime.now(ZONE)
    sources = collect()
    rows = fixtures()
    wider = fixtures(24)
    result, code = experiment(rows, sources, wider)
    folder = args.out.expanduser() / now.strftime("%Y%m%d-%H%M%S-%f")
    folder.mkdir(parents=True)
    features = {"8": rows, "24": wider}
    manifest = {
        "date": now.isoformat(),
        "sources": sources,
        "experiment": result,
        "input_sha256": digest(json.dumps(features).encode()),
    }
    save(folder, "features.json", json.dumps(features))
    if code:
        save(folder, "candidate.py", code)
    save(folder, "report.json", json.dumps(manifest, ensure_ascii=False, indent=2))
    print(folder)


if __name__ == "__main__":
    main()
