import os
import time
import json
import duckdb
import clickhouse_connect
from tabulate import tabulate

QUERY_DIR = "sql/queries"
RUNS = 3
RESULTS_FILE = "baseline_results.json"

def load_queries():
    queries = {}
    for filename in sorted(os.listdir(QUERY_DIR)):
        if filename.endswith(".sql"):
            q_name = os.path.splitext(filename)[0]
            with open(os.path.join(QUERY_DIR, filename), "r") as f:
                queries[q_name] = f.read()
    return queries

def benchmark_duckdb(queries):
    print("\n--- Benchmarking DuckDB ---")
    conn = duckdb.connect("local.duckdb")
    results = {}
    
    for q_name, q_sql in queries.items():
        print(f"Running {q_name}...")
        # Warmup
        conn.execute(q_sql).fetchall()
        
        # Timed runs
        latencies = []
        for _ in range(RUNS):
            start = time.perf_counter()
            conn.execute(q_sql).fetchall()
            end = time.perf_counter()
            latencies.append(end - start)
            
        avg_latency = sum(latencies) / len(latencies)
        results[q_name] = avg_latency
        print(f"  Avg Latency: {avg_latency:.4f}s (Runs: {latencies})")
        
    conn.close()
    return results

def benchmark_clickhouse_base(queries):
    print("\n--- Benchmarking ClickHouse Base (Unoptimized) ---")
    client = clickhouse_connect.get_client(host="localhost", port=8123, username="default", password="password")
    results = {}
    
    for q_name, q_sql in queries.items():
        # Replace base table name
        ch_sql = q_sql.replace("yellow_taxi_trips", "yellow_taxi_trips_base")
        print(f"Running {q_name}...")
        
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
    if not queries:
        print("No queries found in sql/queries/!")
        return
        
    duck_results = benchmark_duckdb(queries)
    ch_base_results = benchmark_clickhouse_base(queries)
    
    # Compile results
    summary_data = []
    for q_name in sorted(queries.keys()):
        summary_data.append([
            q_name,
            f"{duck_results.get(q_name, 0.0):.4f}s",
            f"{ch_base_results.get(q_name, 0.0):.4f}s"
        ])
        
    print("\n" + "="*40)
    print("BASELINE BENCHMARK RESULTS")
    print("="*40)
    print(tabulate(summary_data, headers=["Query", "DuckDB", "ClickHouse Base (Unopt)"], tablefmt="grid"))
    print("="*40)
    
    # Save to JSON
    out_data = {
        "duckdb": duck_results,
        "clickhouse_base": ch_base_results
    }
    with open(RESULTS_FILE, "w") as f:
        json.dump(out_data, f, indent=4)
    print(f"Baseline results saved to {RESULTS_FILE}")

if __name__ == "__main__":
    main()
