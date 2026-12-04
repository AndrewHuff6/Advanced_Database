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
