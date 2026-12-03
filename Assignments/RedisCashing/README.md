# Redis Caching: When Does a Cache Actually Help?

Database class project (A01-Caching_Project). A FastAPI + SQLite + Redis experiment comparing
**no cache**, an **in-process Python dictionary cache**, and a **Redis cache-aside** cache.

> **Environment for the numbers below:** EDIT THIS LINE with your machine (CPU, RAM, OS) and the
> date you ran the benchmark. Absolute numbers are machine-specific; the *patterns* are what matter.
> (Results included here were generated on a 1-vCPU Linux container with Python 3.12, Redis 7, SQLite.)

## 1. Files

| File | Purpose |
|---|---|
| `setup_db.py` | Builds `shop.db`: 500,000 purchases across 10,000 customers (seeded, reproducible) |
| `main.py` | FastAPI app with all caching strategies and control endpoints |
| `benchmark.py` | Load generator; runs every experiment and writes `results/results.json` |
| `plot.py` | Creates the graphs (`graphs/graph_*.png`) and `results/results_table.md` |
| `requirements.txt` | Python dependencies |

## 2. How to run

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
docker run -d --name redis-lab -p 127.0.0.1:6379:6379 redis:7
docker exec redis-lab redis-cli ping          # expect PONG
python setup_db.py                            # creates shop.db
uvicorn main:app --port 8000                  # terminal 1 (leave running)
python benchmark.py                           # terminal 2 (~5 min) -> results/results.json
python plot.py                                # graphs/ + results/results_table.md
```

Windows PowerShell: activate with `.venv\Scripts\Activate.ps1`. Use `python benchmark.py --quick` for a ~1 minute
smoke test, or `--only 1,2` to run selected experiments (results are merged into `results/results.json`).

## 3. Caching strategies implemented

| Endpoint | Strategy |
|---|---|
| `/leaderboard/no-cache` | Runs the top-10 aggregation on every request (baseline) |
| `/leaderboard/cached?ttl=N` | **Redis cache-aside**: `GET`; on miss run SQL then `SETEX` with TTL `N` |
| `/leaderboard/local?ttl=N` | **Python dict** cache with per-entry expiry timestamp (comparable to Redis TTL) |
| `/leaderboard/cached-locked` | Redis cache-aside plus a `SET NX` lock to prevent a **cache stampede** (extension) |
| `/purchase/{id}/(no-cache|cached|local)` | Same three strategies for a cheap primary-key lookup (Part E) |
| `/reset`, `/stats` | Control endpoints used by the benchmark (clear caches, set delay, count DB queries) |

Every response reports `source` (`database`, `redis`, `local`) and `age_s` (how old the data is), which lets the
benchmark compute hit rates and the worst staleness a client saw. The artificial 100 ms `sleep` from the handout is
switchable at runtime (`/reset?delay_ms=`), and is removed for Part E.

## 4. Results

### Part F: strategy comparison (8 clients, 100 ms artificial delay)

| Strategy | Avg. Latency | p95 Latency | Requests/sec | Hit Rate |
|---|---|---|---|---|
| No cache | 4599.27 ms | 5108.03 ms | 1.6 | N/A |
| Python dictionary | 17.40 ms | 12.21 ms | 459.5 | 99.8% |
| Redis, 5s TTL | 29.14 ms | 14.89 ms | 274.3 | 99.6% |
| Redis, 30s TTL | 18.25 ms | 14.33 ms | 438.0 | 99.8% |
| Redis, 60s TTL | 19.23 ms | 14.80 ms | 415.6 | 99.8% |

### Part C: TTL experiment (10 req/s, one client)

| TTL | Hit rate | DB queries | Requests | Max data age served |
|---|---|---|---|---|
| Redis, 5s TTL | 98.0% | 8 | 398 | 4.99 s |
| Redis, 30s TTL | 99.5% | 2 | 401 | 29.97 s |
| Redis, 60s TTL | 99.8% | 1 | 401 | 39.39 s |

### Parts A/B: scaling with request count (4 clients)

| Requests | Strategy | Avg | p95 | Cold (1st) | Warm avg | Req/s | Hit rate |
|---|---|---|---|---|---|---|---|
| 10 | No cache | 2263.81 ms | 2501.87 ms | 2475.3 ms | 2240.31 ms | 1.6 | 0.0% |
| 10 | Redis, 30s TTL | 932.08 ms | 2330.70 ms | 2328.7 ms | 776.89 ms | 4.3 | 60.0% |
| 50 | No cache | 2436.14 ms | 2950.77 ms | 2566.9 ms | 2433.48 ms | 1.6 | 0.0% |
| 50 | Redis, 30s TTL | 238.85 ms | 2912.72 ms | 2913.6 ms | 184.27 ms | 16.7 | 92.0% |
| 100 | No cache | 2609.67 ms | 3587.07 ms | 2888.6 ms | 2606.85 ms | 1.5 | 0.0% |
| 100 | Redis, 30s TTL | 103.28 ms | 12.81 ms | 2447.3 ms | 79.60 ms | 38.7 | 96.0% |

### Part E: query complexity (no artificial delay, 8 clients)

| Query | Strategy | Avg | p95 | Req/s | Hit rate | DB queries |
|---|---|---|---|---|---|---|
| Aggregation | No cache | 4382.04 ms | 4457.14 ms | 1.8 | N/A | 24 |
| Aggregation | Python dictionary | 17.25 ms | 11.81 ms | 463.3 | 99.8% | 8 |
| Aggregation | Redis, 30s TTL | 17.12 ms | 13.53 ms | 467.0 | 99.8% | 8 |
| Indexed lookup | No cache | 10.86 ms | 14.60 ms | 736.0 | N/A | 7365 |
| Indexed lookup | Python dictionary | 10.21 ms | 13.26 ms | 782.4 | 87.2% | 1000 |
| Indexed lookup | Redis, 30s TTL | 10.42 ms | 14.48 ms | 766.9 | 87.0% | 1000 |

### Optional: cache stampede (50 simultaneous cold requests)

| Variant | Database queries |
|---|---|
| cached (no protection) | 40 |
| cached-locked | 1 |

### Graphs

![Strategy comparison](graphs/graph_strategies.png)

![Query complexity](graphs/graph_complexity.png)

![TTL vs database load](graphs/graph_ttl.png)

## 5. Explanation of observed hits and misses

* **Cold start misses.** In the strategy runs, 8 clients started at once. All 8 found an empty cache and queried the
  database, so even the 60 s TTL shows `8` DB queries (not 1). The cache was "cold" for all of them. This is a small
  natural **cache stampede**. In Section 6 it becomes obvious with 50 clients.
* **TTL controls refresh frequency.** With paced traffic (10 req/s for 40 s) the 5 s TTL caused 8 database queries
  (hit rate 98.0%), the 30 s TTL caused 2 (99.5%), and the 60 s TTL caused 1 (99.8%). Longer TTL means fewer
  database queries, but older data: the maximum age served was ~5 s, ~30 s and ~39 s (the whole run was only 40 s;
  with a longer run the 60 s TTL would reach ~60 s).
* **Cold vs. warm.** In the scaling table, the first request of every Redis run (cold) takes ~2.3-2.9 s; warm requests
  are far faster. The more requests that follow, the more the cost of that one miss is amortized: Redis average
  latency fell from 932 ms (N=10) to 239 ms (N=50) to 103 ms (N=100), while no-cache stayed at ~2.3-2.6 s.
* **Indexed lookup hit rate of ~87%** is simply because requests were drawn from a pool of 1,000 IDs: the first
  1,000 requests are unavoidable misses, then everything hits.

### Cache stampede (optional extension)

50 simultaneous requests for a cold key: unprotected Redis cache-aside executed **40 database queries**
(the app serves ~40 requests concurrently, all missed before any had written the value). With the `SET NX` lock
(`/leaderboard/cached-locked`) it executed **1**. The other requests waited briefly and read the cached value.

### Validating the mathematical model (`H > C / D`)

Measured with a single uncontended client (`results/model_check.json`): database aggregation **D = 517.7 ms**; Redis hit
**C = 1.42 ms** (including the HTTP round trip to the API); so the break-even hit rate is
C/D = 1.42/517.7 ≈ **0.27%**.

At a controlled hit rate of 90%, the model predicts `T = C + (1-H)D = 1.42 + 0.1 x 517.7 ≈ 53.2 ms`. The measured
average was **51.7 ms**, within 3% of the prediction, which supports the model. Note the model ignores concurrency:
in the 8-client table the no-cache average (4.6 s) is much larger than D because on a single CPU the requests queue
behind each other. The model is an accurate description of *per-request work*, not of queueing.

## 6. When was Redis beneficial?

* **Expensive aggregation:** Redis cut average latency from ~4,400 ms to ~17 ms (≈250x) and increased throughput from
  ~1.8 to ~467 req/s, even with the artificial delay removed. (The ~4.4 s figure includes queueing on a single CPU.)
* **Cheap indexed lookup:** essentially **no benefit** (avg ~10.9 ms uncached vs ~10.4 ms with Redis). The database
  lookup is so fast that the Redis network hop and serialization cost about as much as the query, and
  the per-request FastAPI/HTTP overhead dominates. At 87% hit rate this cache saves ~6,400 database queries but
  does not change user-visible latency; useful only if the *database load* is the concern (Question 8).
* **Python dictionary vs Redis (single process):** nearly identical here (459 vs 438 req/s at 30 s TTL; 1.31 ms vs
  1.42 ms per hit). The dict is theoretically faster, but ~0.1 ms of difference is hidden by the ~1 ms of HTTP
  overhead per request. The dict's real limitation appears with multiple workers, where each process has a separate
  cache (see Optional Extension below).
* **Short TTL (5 s):** noticeably more DB queries (16 vs 8 under load) and lower throughput (274 vs 438 req/s).

## 7. Conclusion

Measurements support the central principle of the assignment: **caching helps when the cost of recomputing a result
is high relative to the cost of a cache lookup, and when results are reused.** There is no minimum number of users:
even 10 requests benefited (932 ms vs 2,264 ms average), while a cheap indexed lookup did not benefit at all even at
thousands of requests. For the expensive leaderboard, the break-even hit rate was only ~0.3%, and TTL is a direct
trade-off between database load and freshness. Caching also introduced new problems (stale data, cold-start
stampedes) that require deliberate design, such as the lock demonstrated above. For a single process, a dictionary
is as good as Redis; Redis earns its operational cost when a cache must be shared across processes or servers.

**Limitations:** the benchmark client and the server shared the same machine (and, in the included run, one CPU);
SQLite is single-file and not representative of a networked PostgreSQL server; results are from one run per
configuration. Re-run on your machine, and ideally repeat a few times and report the mean.

## 8. Discussion questions

1. **Expensive aggregation vs indexed lookup:** Redis replaces ~500 ms of work with ~1 ms, but replaces ~0.2 ms
   of work with ~1 ms. The saving must exceed the lookup overhead.
2. **Minimum number of users?** No. Benefit depends on query cost, reuse (hit rate), and overhead. 10 requests already
   benefited for the expensive query; thousands did not for the cheap one.
3. **Dictionary beating Redis:** no network round trip or serialization (JSON encode/decode); data lives in the same
   process memory.
4. **Redis with multiple workers/servers:** a single shared cache, so one worker's miss warms the cache for all; plus
   centralized expiration/invalidation and a cache that survives application restarts.
5. **Database changes but cache not expired:** clients receive stale data until TTL expires, unless explicitly
   invalidated (delete/update key on write, or versioned keys). The `age_s` field shows this staleness.
6. **TTL tradeoff:** a longer TTL gives fewer DB queries (8, 2, 1 for 5/30/60 s) but older data; a shorter TTL gives
   fresher data but more database load.
7. **Cache stampede:** many requests miss simultaneously and all hit the database (40 queries in our test). Prevent with
   a lock (1 query in our test), request coalescing, proactive refresh, or serving stale data while refreshing.
8. **Reducing load without improving latency:** yes. The indexed lookup cache avoided ~6,400 DB queries with
   no measurable latency gain.
9. **p95 latency:** averages hide the slow tail. In the N=50 Redis run the average was 239 ms but p95 was 2,913 ms
   because the cold-start misses are in the tail.
10. **Unnecessary Redis:** cheap indexed queries, low reuse (mostly unique requests), a single-process app where a
    dictionary suffices, or data that must always be perfectly fresh.

## 9. Optional extension (not run in this report)

To compare local vs shared caching with multiple workers: `uvicorn main:app --port 8000 --workers 4`, then run
`python benchmark.py --only 1`. Each worker keeps its own dictionary, so the dictionary strategy should show
roughly 4x more database queries and a lower hit rate than Redis, which is shared. (`/reset` and `/stats` only
affect the worker that handles that request, so counts are approximate in this mode; query Redis's
`INFO commandstats` or add a Redis counter for exact numbers.)
