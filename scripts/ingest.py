import os
import requests
import pandas as pd
import duckdb
import clickhouse_connect

# Target parquet files from NYC TLC CDN
DATASET_DIR = "data"
MONTHS = ["2024-01", "2024-02", "2024-03"]

def download_datasets():
    os.makedirs(DATASET_DIR, exist_ok=True)
    fpaths = []
    for month in MONTHS:
        url = f"https://d37ci6vzurychx.cloudfront.net/trip-data/yellow_tripdata_{month}.parquet"
        filename = f"yellow_tripdata_{month}.parquet"
        local_path = os.path.join(DATASET_DIR, filename)
        fpaths.append(local_path)
        
        if os.path.exists(local_path):
            print(f"File {filename} already exists locally. Skipping download.")
            continue
            
        print(f"Downloading {url}...")
        response = requests.get(url, stream=True)
        response.raise_for_status()
        with open(local_path, "wb") as f:
            for chunk in response.iter_content(chunk_size=1024 * 1024):
                f.write(chunk)
        print(f"Successfully downloaded {filename}.")
    return fpaths

def normalize_dataframe(df):
    # Normalize column names to lowercase for robust matching
    df.columns = [c.lower() for c in df.columns]
    
    col_mapping = {
        'vendorid': 'VendorID',
        'tpep_pickup_datetime': 'tpep_pickup_datetime',
        'tpep_dropoff_datetime': 'tpep_dropoff_datetime',
        'passenger_count': 'passenger_count',
        'trip_distance': 'trip_distance',
        'ratecodeid': 'RatecodeID',
        'store_and_fwd_flag': 'store_and_fwd_flag',
        'pulocationid': 'PULocationID',
        'dolocationid': 'DOLocationID',
        'payment_type': 'payment_type',
        'fare_amount': 'fare_amount',
        'extra': 'extra',
        'mta_tax': 'mta_tax',
        'tip_amount': 'tip_amount',
        'tolls_amount': 'tolls_amount',
        'improvement_surcharge': 'improvement_surcharge',
        'total_amount': 'total_amount',
        'congestion_surcharge': 'congestion_surcharge',
        'airport_fee': 'Airport_fee'
    }
    
    rename_dict = {k: v for k, v in col_mapping.items() if k in df.columns}
    df = df.rename(columns=rename_dict)
    
    # Fill missing expected columns with None
    for col in col_mapping.values():
        if col not in df.columns:
            df[col] = None
            
    # Reorder columns to match expected order
    ordered_cols = list(col_mapping.values())
    df = df[ordered_cols]
    
    # Cast types for compatibility
    float_cols = ['passenger_count', 'trip_distance', 'RatecodeID', 'fare_amount', 'extra', 
                  'mta_tax', 'tip_amount', 'tolls_amount', 'improvement_surcharge', 
                  'total_amount', 'congestion_surcharge', 'Airport_fee']
    for col in float_cols:
        df[col] = pd.to_numeric(df[col], errors='coerce').astype('float64')
        
    int_cols = ['VendorID', 'PULocationID', 'DOLocationID', 'payment_type']
    for col in int_cols:
        df[col] = pd.to_numeric(df[col], errors='coerce').fillna(0).astype('int32')
        
    df['tpep_pickup_datetime'] = pd.to_datetime(df['tpep_pickup_datetime'])
    df['tpep_dropoff_datetime'] = pd.to_datetime(df['tpep_dropoff_datetime'])
    
    # Convert store_and_fwd_flag to standard string (excluding pandas NaNs)
    df['store_and_fwd_flag'] = df['store_and_fwd_flag'].astype(str).replace({'nan': None, '<NA>': None})
    
    return df

def run_ddl(conn, ddl_path, is_duckdb=True):
    with open(ddl_path, "r") as f:
        ddl = f.read()
    
    # Execute commands (handling multiple queries split by semicolon)
    for cmd in ddl.split(";"):
        cmd_stripped = cmd.strip()
        if cmd_stripped:
            if is_duckdb:
                conn.execute(cmd_stripped)
            else:
                conn.command(cmd_stripped)

def ingest_all():
    # 1. Download files
    fpaths = download_datasets()
    
    # 2. Init DuckDB
    print("\nInitializing DuckDB database...")
    db_path = "local.duckdb"
    duck_conn = duckdb.connect(db_path)
    run_ddl(duck_conn, "sql/ddl/duckdb_init.sql", is_duckdb=True)
    
    # 3. Init ClickHouse
    print("Initializing ClickHouse database schemas...")
    ch_client = clickhouse_connect.get_client(
        host="localhost", 
        port=8123, 
        username="default", 
        password="password",
        connect_timeout=120,
        send_receive_timeout=120
    )
    run_ddl(ch_client, "sql/ddl/clickhouse_base.sql", is_duckdb=False)
    run_ddl(ch_client, "sql/ddl/clickhouse_opt.sql", is_duckdb=False)
    
    # 4. Read, normalize and load data file by file
    for fpath in fpaths:
        print(f"\nProcessing {fpath}...")
        df = pd.read_parquet(fpath)
        print(f"Read {len(df)} raw rows. Normalizing columns...")
        df_norm = normalize_dataframe(df)
        
        # Load to DuckDB
        print("Inserting into DuckDB...")
        duck_conn.register("temp_df", df_norm)
        duck_conn.execute("INSERT INTO yellow_taxi_trips SELECT * FROM temp_df")
        duck_conn.unregister("temp_df")
        
        # Load to ClickHouse Base in chunks
        print("Inserting into ClickHouse Base Table in chunks...")
        chunk_size = 500000
        for i in range(0, len(df_norm), chunk_size):
            chunk = df_norm.iloc[i : i + chunk_size]
            ch_client.insert_df("yellow_taxi_trips_base", chunk)
            
        # Load to ClickHouse Optimized in chunks
        print("Inserting into ClickHouse Optimized Table in chunks...")
        for i in range(0, len(df_norm), chunk_size):
            chunk = df_norm.iloc[i : i + chunk_size]
            ch_client.insert_df("yellow_taxi_trips_opt", chunk)
        
    # Verify counts
    duck_count = duck_conn.execute("SELECT COUNT(*) FROM yellow_taxi_trips").fetchone()[0]
    ch_base_count = ch_client.command("SELECT COUNT(*) FROM yellow_taxi_trips_base")
    ch_opt_count = ch_client.command("SELECT COUNT(*) FROM yellow_taxi_trips_opt")
    ch_mv_count = ch_client.command("SELECT COUNT(*) FROM yellow_taxi_trips_mv_dest")
    
    print("\n" + "="*40)
    print("INGESTION COMPLETE & VERIFIED")
    print(f"DuckDB row count:              {duck_count}")
    print(f"ClickHouse Base row count:     {ch_base_count}")
    print(f"ClickHouse Opt row count:      {ch_opt_count}")
    print(f"ClickHouse MV Dest row count:  {ch_mv_count}")
    print("="*40)
    
    duck_conn.close()
    ch_client.close()

if __name__ == "__main__":
    ingest_all()
