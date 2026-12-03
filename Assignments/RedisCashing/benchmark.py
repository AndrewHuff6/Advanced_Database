"""
Benchmark driver for the Redis caching lab.

Requires the FastAPI server (uvicorn main:app --port 8000) and Redis running.
Usage:  python benchmark.py            # all experiments -> results.json
        python benchmark.py --quick    # shorter runs for a smoke test
"""
import argparse
import os
import json
import random
import statistics
import threading
import time

import requests

BASE = "http://localhost:8000"


def reset(delay_ms):
    requests.post(f"{BASE}/reset", params={"delay_ms": delay_ms}).raise_for_status()


def db_queries():
    return requests.get(f"{BASE}/stats").json()["db_queries"]


def run_load(make_url, workers, duration=None, total=None, rate=None):
    """Closed-loop load generator. Stop after `duration` seconds or `total`
    requests. If `rate` is given, requests are paced to that many per second."""
    lat, sources, ages = [], [], []
    lock = threading.Lock()
    counter = [0]
    t0 = time.perf_counter()

    def worker():
        s = requests.Session()
        while True:
            with lock:
                i = counter[0]
                counter[0] += 1
            if total is not None and i >= total:
                return
            if duration is not None and time.perf_counter() - t0 >= duration:
                return
            if rate:
                wait = t0 + i / rate - time.perf_counter()
                if wait > 0:
                    time.sleep(wait)
            start = time.perf_counter()
            body = s.get(make_url(i)).json()
            ms = (time.perf_counter() - start) * 1000
            with lock:
                lat.append((start, ms))
                sources.append(body["source"])
                ages.append(body["age_s"])

    threads = [threading.Thread(target=worker) for _ in range(workers)]
    for t in threads: t.start()
    for t in threads: t.join()
    elapsed = time.perf_counter() - t0

    ordered = [ms for _, ms in sorted(lat)]
    ms_sorted = sorted(ordered)
    n = len(ms_sorted)
    return {
        "n": n,
        "avg_ms": round(statistics.mean(ms_sorted), 3),
        "min_ms": round(ms_sorted[0], 3),
        "p50_ms": round(ms_sorted[n // 2], 3),
        "p95_ms": round(ms_sorted[min(n - 1, int(0.95 * n))], 3),
        "max_ms": round(ms_sorted[-1], 3),
        "rps": round(n / elapsed, 1),
        "hit_rate": round(sum(s != "database" for s in sources) / n, 4),
        "first_ms": round(ordered[0], 3),                 # cold-cache request
        "warm_avg_ms": round(statistics.mean(ordered[1:]), 3) if n > 1 else None,
        "max_age_s": round(max(ages), 2),                 # worst staleness served
    }


def experiment(label, make_url, delay_ms, **load):
    reset(delay_ms)
    r = run_load(make_url, **load)
    r["db_queries"] = db_queries()
    r["label"] = label
    print(f"  {label:<28} avg={r['avg_ms']:>8.2f}ms p95={r['p95_ms']:>8.2f}ms "
          f"rps={r['rps']:>8.1f} hit={r['hit_rate']:.1%} db={r['db_queries']}")
    return r


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--only", default="1,2,3,4,5",
                    help="comma-separated experiment numbers to run (results merge into results.json)")
    args = ap.parse_args()
    q = args.quick
    want = set(args.only.split(","))
    dur = 3 if q else 10          # strategy comparison duration
    ttl_dur = 12 if q else 40     # TTL experiment duration
    try:
        out = json.load(open("results/results.json"))
    except FileNotFoundError:
        out = {}

    LB = "/leaderboard"
    strategies = [
        ("No cache", f"{BASE}{LB}/no-cache"),
        ("Python dictionary", f"{BASE}{LB}/local?ttl=30"),
        ("Redis, 5s TTL", f"{BASE}{LB}/cached?ttl=5"),
        ("Redis, 30s TTL", f"{BASE}{LB}/cached?ttl=30"),
        ("Redis, 60s TTL", f"{BASE}{LB}/cached?ttl=60"),
    ]

    if "1" in want:
        print("\n[1] Strategy comparison (8 concurrent clients, 100 ms DB delay)")
        out["strategies"] = [
            experiment(name, lambda i, u=url: u, 100, workers=8, duration=dur)
            for name, url in strategies
        ]

    if "2" in want:
        print(f"\n[2] TTL experiment (10 req/s for {ttl_dur}s, 1 client)")
        out["ttl"] = [
            experiment(f"Redis, {t}s TTL", lambda i, t=t: f"{BASE}{LB}/cached?ttl={t}",
                       100, workers=1, duration=ttl_dur, rate=10)
            for t in (5, 30, 60)
        ]

    if "3" in want:
        print("\n[3] Scaling with number of requests (4 clients)")
        out["scaling"] = []
        for n in ((10, 25) if q else (10, 50, 100)):
            for name, url in (("No cache", f"{BASE}{LB}/no-cache"),
                              ("Redis, 30s TTL", f"{BASE}{LB}/cached?ttl=30")):
                r = experiment(f"{name} (N={n})", lambda i, u=url: u, 100,
                               workers=4, total=n)
                r["strategy"], r["requests"] = name, n
                out["scaling"].append(r)

    if "4" in want:
        print("\n[4] Query complexity, artificial delay removed (8 clients)")
        pool = random.Random(1).sample(range(1, 500001), 1000)
        kinds = {
            "Aggregation": lambda mode, i: f"{BASE}{LB}/{mode}" + ("?ttl=30" if mode != "no-cache" else ""),
            "Indexed lookup": lambda mode, i: f"{BASE}/purchase/{pool[i % 1000]}/{mode}"
                                              + ("?ttl=30" if mode != "no-cache" else ""),
        }
        out["complexity"] = []
        for kind, fn in kinds.items():
            for strat, mode in (("No cache", "no-cache"), ("Python dictionary", "local"),
                                ("Redis, 30s TTL", "cached")):
                r = experiment(f"{kind} / {strat}", lambda i, m=mode, f=fn: f(m, i),
                               0, workers=8, duration=dur)
                r["query"], r["strategy"] = kind, strat
                out["complexity"].append(r)

    if "5" in want:
        print("\n[5] Cache stampede: 50 simultaneous requests on a cold key")
        out["stampede"] = []
        for name, path in (("cached (no protection)", "cached"), ("cached-locked", "cached-locked")):
            reset(100)
            barrier = threading.Barrier(50)
            srcs = []
            def hit():
                s = requests.Session()
                barrier.wait()
                srcs.append(s.get(f"{BASE}{LB}/{path}?ttl=30").json()["source"])
            ts = [threading.Thread(target=hit) for _ in range(50)]
            [t.start() for t in ts]; [t.join() for t in ts]
            r = {"label": name, "db_queries": db_queries(), "requests": 50}
            out["stampede"].append(r)
            print(f"  {name:<28} database queries = {r['db_queries']} for 50 requests")

    os.makedirs("results", exist_ok=True)
    with open("results/results.json", "w") as f:
        json.dump(out, f, indent=2)
    print("\nSaved results/results.json  (next: python plot.py)")


if __name__ == "__main__":
    main()
