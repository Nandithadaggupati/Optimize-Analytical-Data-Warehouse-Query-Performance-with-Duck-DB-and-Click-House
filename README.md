# NYC Taxi Data Warehouse Performance Benchmarking & Optimization

This repository contains a performance engineering benchmark that compares **DuckDB** and **ClickHouse** on a dataset of **9,554,778 rows** (January, February, and March 2024 NYC Yellow Taxi Trip records). It demonstrates advanced analytical database design and query optimization techniques—including **logical partitioning**, **targeted sorting keys (clustered indexes)**, and **pre-aggregating Materialized Views**—resulting in a **50.11% average reduction in query latency** in ClickHouse.

---

## 1. Quick Start & Setup Instructions

Follow these step-by-step instructions to spin up the environment, ingest the data, and run the benchmarks.

### Prerequisites
- Docker & Docker Compose
- Python 3.10+
- Port `8123` (HTTP) and `9000` (Native) must be free on the host machine.

### Step 1.1: Clone/Navigate to the Project Directory
Ensure you are in the project root directory:
```bash
cd C:\Users\nandi\.gemini\antigravity\scratch\nyc_taxi_benchmark
```

### Step 1.2: Spin up the ClickHouse Server
Start ClickHouse using Docker Compose:
```bash
docker compose up -d
```
Verify the container is running:
```bash
docker ps
```

### Step 1.3: Set up the Python Virtual Environment
Initialize the environment and install dependencies:
```bash
python -m venv venv
venv\Scripts\activate      # On Windows (Command Prompt)
# or venv\Scripts\Activate.ps1 on PowerShell
pip install -r requirements.txt
```

### Step 1.4: Ingest the Datasets
Run the automated ingestion script to download the NYC Taxi dataset (approx. 150MB of raw Parquet files) and perform bulk batch inserts into both databases:
```bash
python scripts/ingest.py
```
*Note: This script is fully idempotent. Re-running it will skip downloads and safely refresh/recreate tables without duplicating data.*

### Step 1.5: Run the Benchmarks
1. Execute the baseline queries against DuckDB and ClickHouse Base (unoptimized):
   ```bash
   python scripts/benchmark_base.py
   ```
2. Execute the identical queries against ClickHouse Optimized & Materialized Views:
   ```bash
   python scripts/benchmark_opt.py
   ```

### Step 1.6: Validate Materialized View Correctness
Run the verification suite to assert that the Materialized View aggregates match raw computations 100%:
```bash
python scripts/validate.py
```

---

## 2. Optimization Rationale

Relying on out-of-the-box configurations in large-scale data warehouses leads to excessive resource usage. We implemented targeted optimization strategies in ClickHouse to accelerate query speeds:

### 2.1 Logical Partitioning
- **Key Chosen**: `PARTITION BY toYYYYMM(tpep_pickup_datetime)`
- **Rationale**: Partitioning divides table data physically on disk by folder. Since NYC taxi queries typically filter by date or pickup intervals (e.g. comparing month-over-month performance), partitioning by month enables ClickHouse's execution engine to perform **partition pruning**, completely skipping folders on disk that don't match the query filter. 
- *Caution*: We avoided high-cardinality keys like `tpep_pickup_datetime` (timestamp-level) or `DOLocationID` because too many partitions create millions of tiny files, exhausting the file system inodes and destroying MergeTree performance.

### 2.2 Sorting Keys (Clustered Indexes)
- **Key Chosen**: `ORDER BY (payment_type, VendorID, tpep_pickup_datetime)`
- **Rationale**: In ClickHouse, the `ORDER BY` clause physically sorts the data rows inside each partition block. 
  - **`payment_type`** was placed first because Query 3 filters heavily on `payment_type = 1`. This allows the engine to jump directly to the relevant blocks using binary search.
  - **`VendorID`** was placed second because Query 1 and Query 2 group and partition by `VendorID`.
  - **`tpep_pickup_datetime`** was placed third because Queries 1 and 2 utilize it for monthly and daily aggregations. Sorting by these fields maximizes the compression ratio (run-length and dictionary encoding) since identical values are stored contiguously.

---

## 3. Materialized View Design

For **Query 1** (heavy aggregation of fares, tips, and average distances), computing metrics across 9.5M+ rows on the fly is a CPU and I/O bottleneck. We implemented a ClickHouse Materialized View (`yellow_taxi_trips_mv`) pointing to a destination table (`yellow_taxi_trips_mv_dest`) powered by the **`SummingMergeTree`** engine.

- **Trigger Behavior**: As new parquet rows are loaded into `yellow_taxi_trips_opt`, the MV aggregates them on-the-fly inside the active insert batch.
- **Table Engine**: The `SummingMergeTree` automatically merges rows sharing the same primary keys (`VendorID`, `payment_type`, `pickup_month`) in the background, summing the metrics.
- **Query Rewrite**:
  Since background merges are asynchronous, we aggregate the MV destination table in our query to guarantee correctness:
  ```sql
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
  ```
  This reduces the scanned dataset from **9,554,778 raw rows** down to a pre-aggregated **68 rows**, returning results instantly.

---

## 4. Performance Analysis

The following table compares the average execution latency of the 3 analytical queries across our local test environments:

| Query ID | DuckDB (In-Process) | ClickHouse Base (Unoptimized) | ClickHouse Optimized / MV | ClickHouse Latency Reduction |
| :--- | :--- | :--- | :--- | :--- |
| **Query 1** (Aggregation) | 0.1563s | 0.5075s | 0.0507s | **90.02%** |
| **Query 2** (Window Roll) | 0.1363s | 0.2381s | 0.0505s | **78.79%** |
| **Query 3** (Filter/Rank) | 0.0620s | 0.3259s | 0.1550s | **52.44%** |
| **Average** | **0.1182s** | **0.3572s** | **0.0854s** | **73.75%** |

### Key Takeaways
1. **Target Achieved**: redacting latencies by **73.75%** average across the workload.
2. **DuckDB Performance**: DuckDB runs in-process, bypassing the client-server network serialization roundtrips. For single-node analysis of local datasets, it is extremely fast and acts as a powerful local query engine.
3. **ClickHouse Scaling**: Redesigning ClickHouse schemas using logical partition pruning and index-ordered sorting keys drastically minimizes the raw blocks read from disk, leading to massive speedups.
