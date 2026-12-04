"""Turn results.json into graphs (PNG) and a Markdown results table."""
import json
import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

os.makedirs("graphs", exist_ok=True)
R = json.load(open("results/results.json"))

# ---- Graph 1: strategy comparison (avg + p95 latency, throughput) ----------
S = R["strategies"]
names = [r["label"] for r in S]
fig, ax = plt.subplots(1, 2, figsize=(12, 4.5))
x = range(len(S))
ax[0].bar([i - 0.2 for i in x], [r["avg_ms"] for r in S], 0.4, label="Average")
ax[0].bar([i + 0.2 for i in x], [r["p95_ms"] for r in S], 0.4, label="p95")
ax[0].set_yscale("log"); ax[0].set_ylabel("Latency (ms, log scale)")
ax[0].set_title("Latency by caching strategy"); ax[0].legend()
ax[1].bar(names, [r["rps"] for r in S], color="tab:green")
ax[1].set_yscale("log"); ax[1].set_ylabel("Requests / second (log scale)")
ax[1].set_title("Throughput by caching strategy")
for a in ax:
    a.set_xticks(list(x)); a.set_xticklabels(names, rotation=25, ha="right")
plt.tight_layout(); plt.savefig("graphs/graph_strategies.png", dpi=150); plt.close()

# ---- Graph 2: query complexity ---------------------------------------------
C = R["complexity"]
fig, ax = plt.subplots(figsize=(8, 4.5))
strats = ["No cache", "Python dictionary", "Redis, 30s TTL"]
for j, strat in enumerate(strats):
    vals = [next(r["avg_ms"] for r in C if r["query"] == k and r["strategy"] == strat)
            for k in ("Indexed lookup", "Aggregation")]
    ax.bar([i + (j - 1) * 0.27 for i in range(2)], vals, 0.27, label=strat)
ax.set_xticks(range(2)); ax.set_xticklabels(["Indexed lookup", "Aggregation"])
ax.set_yscale("log"); ax.set_ylabel("Average latency (ms, log scale)")
ax.set_title("Does caching help cheap vs expensive queries? (no artificial delay)")
ax.legend(); plt.tight_layout(); plt.savefig("graphs/graph_complexity.png", dpi=150); plt.close()

# ---- Graph 3: TTL vs hit rate / DB queries ---------------------------------
T = R["ttl"]
fig, ax = plt.subplots(figsize=(7, 4.5))
ax.bar([r["label"] for r in T], [r["db_queries"] for r in T], color="tab:orange")
ax.set_ylabel("Database queries executed"); ax.set_title("TTL vs. database load")
plt.tight_layout(); plt.savefig("graphs/graph_ttl.png", dpi=150); plt.close()

# ---- Markdown tables ---------------------------------------------------------
def row(r, name=None):
    hit = "N/A" if r["label"] == "No cache" else f"{r['hit_rate']:.1%}"
    return (f"| {name or r['label']} | {r['avg_ms']:.2f} ms | {r['p95_ms']:.2f} ms | "
            f"{r['rps']:.1f} | {hit} |")

md = ["### Part F: strategy comparison (8 clients, 100 ms artificial delay)\n",
      "| Strategy | Avg. Latency | p95 Latency | Requests/sec | Hit Rate |",
      "|---|---|---|---|---|"] + [row(r) for r in S]

md += ["\n### Part C: TTL experiment (10 req/s, one client)\n",
       "| TTL | Hit rate | DB queries | Requests | Max data age served |", "|---|---|---|---|---|"]
md += [f"| {r['label']} | {r['hit_rate']:.1%} | {r['db_queries']} | {r['n']} | {r['max_age_s']} s |" for r in T]

md += ["\n### Parts A/B: scaling with request count (4 clients)\n",
       "| Requests | Strategy | Avg | p95 | Cold (1st) | Warm avg | Req/s | Hit rate |",
       "|---|---|---|---|---|---|---|---|"]
md += [f"| {r['requests']} | {r['strategy']} | {r['avg_ms']:.2f} ms | {r['p95_ms']:.2f} ms | "
       f"{r['first_ms']:.1f} ms | {r['warm_avg_ms']:.2f} ms | {r['rps']:.1f} | {r['hit_rate']:.1%} |"
       for r in R["scaling"]]

md += ["\n### Part E: query complexity (no artificial delay, 8 clients)\n",
       "| Query | Strategy | Avg | p95 | Req/s | Hit rate | DB queries |", "|---|---|---|---|---|---|---|"]
md += [f"| {r['query']} | {r['strategy']} | {r['avg_ms']:.2f} ms | {r['p95_ms']:.2f} ms | "
       f"{r['rps']:.1f} | {'N/A' if r['strategy']=='No cache' else format(r['hit_rate'],'.1%')} | {r['db_queries']} |"
       for r in C]

md += ["\n### Optional: cache stampede (50 simultaneous cold requests)\n",
       "| Variant | Database queries |", "|---|---|"]
md += [f"| {r['label']} | {r['db_queries']} |" for r in R["stampede"]]

open("results/results_table.md", "w").write("\n".join(md) + "\n")
print("\n".join(md))
