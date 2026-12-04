"""
Redis caching lab: FastAPI app exposing the same data three ways
(no cache, Redis cache-aside, in-process dict cache).

Run:  uvicorn main:app --port 8000
"""
import json
import sqlite3
import threading
import time
from contextlib import closing

import redis
from fastapi import FastAPI

app = FastAPI()
cache = redis.Redis(host="localhost", port=6379, decode_responses=True)

# --- runtime configuration & counters (reset between experiments) ----------
config = {"delay_ms": 100}          # artificial latency; set to 0 for Part E
stats = {"db_queries": 0}
stats_lock = threading.Lock()
local_cache = {}                    # key -> (expires_at, payload)
local_lock = threading.Lock()
KEY_PREFIXES = ("leaderboard:", "purchase:")


def count_db_query():
    with stats_lock:
        stats["db_queries"] += 1


# --- "database" functions ---------------------------------------------------
def expensive_query():
    """Top-10 spenders: a full-table aggregation (the expensive query)."""
    count_db_query()
    if config["delay_ms"]:
        time.sleep(config["delay_ms"] / 1000)
    with closing(sqlite3.connect("shop.db")) as db:
        return db.execute("""
            SELECT customer_id, SUM(amount)
            FROM purchases
            GROUP BY customer_id
            ORDER BY SUM(amount) DESC
            LIMIT 10
        """).fetchall()


def cheap_query(purchase_id: int):
    """Single-row primary-key lookup (the cheap query)."""
    count_db_query()
    if config["delay_ms"]:
        time.sleep(config["delay_ms"] / 1000)
    with closing(sqlite3.connect("shop.db")) as db:
        return db.execute(
            "SELECT purchase_id, customer_id, amount FROM purchases "
            "WHERE purchase_id = ?", (purchase_id,)
        ).fetchone()


# --- generic cache helpers --------------------------------------------------
def wrap(data):
    return {"data": data, "computed_at": time.time()}


def respond(source, payload):
    return {"source": source, "age_s": round(time.time() - payload["computed_at"], 3),
            "data": payload["data"]}


def redis_cached(key, ttl, fn):
    raw = cache.get(key)
    if raw is not None:
        return respond("redis", json.loads(raw))
    payload = wrap(fn())
    cache.setex(key, ttl, json.dumps(payload))
    return respond("database", payload)


def dict_cached(key, ttl, fn):
    now = time.monotonic()
    entry = local_cache.get(key)
    if entry and entry[0] > now:
        return respond("local", entry[1])
    payload = wrap(fn())
    with local_lock:
        local_cache[key] = (now + ttl, payload)
    return respond("database", payload)


def leaderboard_key(ttl):
    # ttl=30 uses the exact key from the handout; other TTLs get their own key
    return "leaderboard:top10" if ttl == 30 else f"leaderboard:top10:ttl{ttl}"


# --- leaderboard endpoints (expensive aggregation) ---------------------------
@app.get("/leaderboard/no-cache")
def no_cache():
    return respond("database", wrap(expensive_query()))


@app.get("/leaderboard/cached")
def cached(ttl: int = 30):
    return redis_cached(leaderboard_key(ttl), ttl, expensive_query)


@app.get("/leaderboard/local")
def local(ttl: int = 30):
    return dict_cached(f"leaderboard:{ttl}", ttl, expensive_query)


@app.get("/leaderboard/cached-locked")
def cached_locked(ttl: int = 30):
    """Stampede protection: only the request that wins SET NX hits the DB;
    the others wait briefly and re-read the cache."""
    key = leaderboard_key(ttl)
    raw = cache.get(key)
    if raw is not None:
        return respond("redis", json.loads(raw))
    lock_key = key + ":lock"
    if cache.set(lock_key, "1", nx=True, ex=10):
        try:
            payload = wrap(expensive_query())
            cache.setex(key, ttl, json.dumps(payload))
            return respond("database", payload)
        finally:
            cache.delete(lock_key)
    for _ in range(100):                      # wait up to ~5 s
        time.sleep(0.05)
        raw = cache.get(key)
        if raw is not None:
            return respond("redis-waited", json.loads(raw))
    return respond("database", wrap(expensive_query()))   # fallback


# --- purchase endpoints (cheap indexed lookup) -------------------------------
@app.get("/purchase/{pid}/no-cache")
def purchase_no_cache(pid: int):
    return respond("database", wrap(cheap_query(pid)))


@app.get("/purchase/{pid}/cached")
def purchase_cached(pid: int, ttl: int = 30):
    return redis_cached(f"purchase:{pid}", ttl, lambda: cheap_query(pid))


@app.get("/purchase/{pid}/local")
def purchase_local(pid: int, ttl: int = 30):
    return dict_cached(f"purchase:{pid}", ttl, lambda: cheap_query(pid))


# --- control endpoints used by benchmark.py ----------------------------------
@app.get("/stats")
def get_stats():
    return {**stats, "delay_ms": config["delay_ms"]}


@app.post("/reset")
def reset(delay_ms: int = 100):
    """Zero counters, clear both caches, set artificial delay."""
    config["delay_ms"] = delay_ms
    with stats_lock:
        stats["db_queries"] = 0
    with local_lock:
        local_cache.clear()
    for prefix in KEY_PREFIXES:
        for k in cache.scan_iter(prefix + "*"):
            cache.delete(k)
    return {"ok": True, "delay_ms": delay_ms}
