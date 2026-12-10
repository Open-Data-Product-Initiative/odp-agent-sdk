"""Run one Semantics benchmark case and record request and model usage counts."""

import argparse
import hashlib
import json
import threading
import time
from pathlib import Path
from urllib import parse, request

import open_data_products.generation as generation
from open_data_products.cli import main

parser = argparse.ArgumentParser()
parser.add_argument("payload")
parser.add_argument("output")
parser.add_argument("--config", required=True)
parser.add_argument("--llm-config", default="generation.config.yaml")
parser.add_argument("--cache-dir", required=True)
parser.add_argument("--llm", action="store_true")
mode = parser.add_mutually_exclusive_group()
mode.add_argument("--record-llm", type=Path)
mode.add_argument("--replay-llm", type=Path)
parser.add_argument("--cache-empty-ttl", type=int, default=3600)
parser.add_argument("--search-time-limit", type=int)
args = parser.parse_args()
output = Path(args.output)
output.mkdir(parents=True, exist_ok=True)
counts = {
    "vocabulary_exact": 0,
    "vocabulary_broad": 0,
    "llm_http": 0,
    "other_http": 0,
    "llm_calls": 0,
    "llm_failed_calls": 0,
    "input_tokens": 0,
    "output_tokens": 0,
    "usage_responses": 0,
}
lock = threading.Lock()
recorded = []
replayed = json.loads(args.replay_llm.read_text()) if args.replay_llm else []
counts["llm_seconds"] = 0.0
counts["replay_mismatches"] = 0
counts["replay_used"] = 0
original_open = request.OpenerDirector.open


def counted_open(self, fullurl, *a, **kw):
    url = fullurl.full_url if hasattr(fullurl, "full_url") else fullurl
    parsed = parse.urlsplit(url)
    if "/sparql" in parsed.path:
        kind = "vocabulary_exact"
    elif parsed.path.endswith("/search"):
        kind = "vocabulary_broad"
    elif (
        "/chat/completions" in parsed.path
        or "/responses" in parsed.path
        or "/messages" in parsed.path
    ):
        kind = "llm_http"
    else:
        kind = "other_http"
    with lock:
        counts[kind] += 1
    return original_open(self, fullurl, *a, **kw)


request.OpenerDirector.open = counted_open
original_create = generation.create_generation_client


def counted_create(settings):
    client = original_create(settings)

    def call(prompt, model):
        with lock:
            counts["llm_calls"] += 1
        started = time.monotonic()
        try:
            digest = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
            if args.replay_llm:
                index = counts["replay_used"]
                if (
                    index >= len(replayed)
                    or replayed[index]["prompt_sha256"] != digest
                    or replayed[index]["model"] != model
                ):
                    counts["replay_mismatches"] += 1
                    raise ValueError(
                        "Model replay prompt does not match the recorded request"
                    )
                counts["replay_used"] += 1
                return replayed[index]["response"]
            result = client(prompt, model)
            if args.record_llm:
                recorded.append(
                    {"prompt_sha256": digest, "model": model, "response": result}
                )
            return result
        except Exception:
            with lock:
                counts["llm_failed_calls"] += 1
            raise
        finally:
            with lock:
                counts["llm_seconds"] += time.monotonic() - started

    return call


generation.create_generation_client = counted_create
original_read = generation._read_provider_json


def counted_read(response):
    data = original_read(response)
    usage = data.get("usage") or {}
    if isinstance(usage, dict) and (
        "prompt_tokens" in usage or "input_tokens" in usage
    ):
        with lock:
            counts["usage_responses"] += 1
            counts["input_tokens"] += (
                usage.get("prompt_tokens", usage.get("input_tokens", 0)) or 0
            )
            counts["output_tokens"] += (
                usage.get("completion_tokens", usage.get("output_tokens", 0)) or 0
            )
    return data


generation._read_provider_json = counted_read
command = [
    "semantics",
    "analyze",
    "--payload",
    args.payload,
    "--output",
    str(output / "report.json"),
    "--config",
    args.config,
    "--cache-dir",
    args.cache_dir,
    "--cache-empty-ttl",
    str(args.cache_empty_ttl),
]
if args.search_time_limit is not None:
    command += ["--search-time-limit", str(args.search_time_limit)]
if args.llm:
    command += ["--llm", "--llm-config", args.llm_config]
start = time.monotonic()
exit_code = 1
try:
    exit_code = main(command)
finally:
    metrics = {
        "elapsed_seconds": round(time.monotonic() - start, 3),
        "exit_code": exit_code,
        "llm_enabled": args.llm,
        **counts,
    }
    metrics["llm_seconds"] = round(metrics["llm_seconds"], 3)
    if args.replay_llm:
        metrics["replay_unused"] = len(replayed) - metrics["replay_used"]
    if args.record_llm:
        args.record_llm.write_text(json.dumps(recorded, indent=2) + "\n")
    (output / "instrumentation.json").write_text(json.dumps(metrics, indent=2) + "\n")
    print(json.dumps(metrics), flush=True)
