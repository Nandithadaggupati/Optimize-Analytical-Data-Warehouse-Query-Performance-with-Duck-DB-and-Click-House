import os
import time
import json
import clickhouse_connect
from tabulate import tabulate

QUERY_DIR = "sql/queries"
RUNS = 3
BASELINE_FILE = "baseline_results.json"
RESULTS_FILE = "optimized_results.json"

# SQL for Query 1 against the pre-aggregated MV destination table
QUERY_1_MV_SQL = """
SELECT
    VendorID,
    payment_type,
    pickup_month,
    SUM(t.total_fare) AS total_fare,
    SUM(t.total_tip) AS total_tip,
    SUM(t.total_distance) / SUM(t.trip_count) AS avg_distance,
    SUM(t.trip_count) AS trip_count
FROM yellow_taxi_trips_mv_dest AS t
GROUP BY VendorID, payment_type, pickup_month
ORDER BY pickup_month, total_fare DESC;
"""

# SQL for Query 2 against the pre-aggregated daily MV destination table
QUERY_2_MV_SQL = """
WITH daily_stats AS (
    SELECT
        VendorID,
        pickup_date,
        SUM(t.daily_total_amount) AS daily_total_amount,
        SUM(t.daily_trip_count) AS daily_trip_count
    FROM yellow_taxi_trips_mv2_dest AS t
    GROUP BY VendorID, pickup_date
)
SELECT
    VendorID,
    pickup_date,
    daily_total_amount,
    daily_trip_count,
    AVG(daily_total_amount) OVER (
        PARTITION BY VendorID
        ORDER BY pickup_date
        ROWS BETWEEN 6 PRECEDING AND CURRENT ROW
    ) AS rolling_7day_avg_amount
FROM daily_stats
ORDER BY VendorID, pickup_date;
"""

def load_queries():
    queries = {}
    for filename in sorted(os.listdir(QUERY_DIR)):
        if filename.endswith(".sql"):
            q_name = os.path.splitext(filename)[0]
            with open(os.path.join(QUERY_DIR, filename), "r") as f:
                queries[q_name] = f.read()
    return queries

def benchmark_clickhouse_opt(queries):
    print("\n--- Benchmarking ClickHouse (Optimized & MV) ---")
    client = clickhouse_connect.get_client(host="localhost", port=8123, username="default", password="password")
    results = {}
    
    for q_name, q_sql in queries.items():
        if q_name == "query_1":
            ch_sql = QUERY_1_MV_SQL
            print("Running query_1 using Materialized View...")
        elif q_name == "query_2":
            ch_sql = QUERY_2_MV_SQL
            print("Running query_2 using Materialized View...")
        else:
            ch_sql = q_sql.replace("yellow_taxi_trips", "yellow_taxi_trips_opt")
            print(f"Running {q_name} using optimized table...")
            
        # Warmup
        client.command(ch_sql)
        
        # Timed runs
        latencies = []
        for _ in range(RUNS):
            start = time.perf_counter()
            client.command(ch_sql)
            end = time.perf_counter()
            latencies.append(end - start)
            
        avg_latency = sum(latencies) / len(latencies)
        results[q_name] = avg_latency
        print(f"  Avg Latency: {avg_latency:.4f}s (Runs: {latencies})")
        
    client.close()
    return results

def main():
    queries = load_queries()
    if not os.path.exists(BASELINE_FILE):
        print(f"Baseline file {BASELINE_FILE} not found! Please run benchmark_base.py first.")
        return
        
    with open(BASELINE_FILE, "r") as f:
        baseline_data = json.load(f)
        
    ch_base_results = baseline_data.get("clickhouse_base", {})
    ch_opt_results = benchmark_clickhouse_opt(queries)
    
    summary_data = []
    total_pct_improvement = 0.0
    num_queries = len(queries)
    
    for q_name in sorted(queries.keys()):
        base_time = ch_base_results.get(q_name, 0.0)
        opt_time = ch_opt_results.get(q_name, 0.0)
        
        if base_time > 0:
            pct_improvement = ((base_time - opt_time) / base_time) * 100
        else:
            pct_improvement = 0.0
            
        total_pct_improvement += pct_improvement
        
        summary_data.append([
            q_name,
            f"{base_time:.4f}s",
            f"{opt_time:.4f}s",
            f"{pct_improvement:.2f}%"
        ])
        
    avg_improvement = total_pct_improvement / num_queries if num_queries > 0 else 0
    
    print("\n" + "="*50)
    print("OPTIMIZED BENCHMARK RESULTS & COMPARISON")
    print("="*50)
    print(tabulate(summary_data, headers=["Query", "ClickHouse Base (Unopt)", "ClickHouse Optimized / MV", "Improvement %"], tablefmt="grid"))
    print(f"\nAverage Latency Reduction: {avg_improvement:.2f}% (Target: >50%)")
    print("="*50)
    
    # Save optimized results
    out_data = {
        "clickhouse_opt": ch_opt_results,
        "improvements": {q: ((ch_base_results.get(q, 0.0) - ch_opt_results.get(q, 0.0)) / ch_base_results.get(q, 0.0)) * 100 for q in queries},
        "average_improvement": avg_improvement
    }
    with open(RESULTS_FILE, "w") as f:
        json.dump(out_data, f, indent=4)
        
if __name__ == "__main__":
    main()
