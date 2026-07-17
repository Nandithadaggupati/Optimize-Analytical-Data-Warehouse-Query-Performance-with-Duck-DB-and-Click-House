import pandas as pd
import clickhouse_connect

RAW_AGG_QUERY = """
SELECT
    coalesce(VendorID, 0) AS VendorID,
    coalesce(payment_type, 0) AS payment_type,
    dateTrunc('month', tpep_pickup_datetime) AS pickup_month,
    SUM(fare_amount) AS total_fare,
    SUM(tip_amount) AS total_tip,
    SUM(trip_distance) AS total_distance,
    COUNT(*) AS trip_count
FROM yellow_taxi_trips_opt
GROUP BY VendorID, payment_type, pickup_month
ORDER BY pickup_month, total_fare DESC
"""

MV_AGG_QUERY = """
SELECT
    VendorID,
    payment_type,
    pickup_month,
    SUM(t.total_fare) AS total_fare,
    SUM(t.total_tip) AS total_tip,
    SUM(t.total_distance) AS total_distance,
    SUM(t.trip_count) AS trip_count
FROM yellow_taxi_trips_mv_dest AS t
GROUP BY VendorID, payment_type, pickup_month
ORDER BY pickup_month, total_fare DESC
"""

def validate_mv():
    print("Connecting to ClickHouse...")
    client = clickhouse_connect.get_client(host="localhost", port=8123, username="default", password="password")
    
    print("Running raw aggregation on base table...")
    raw_df = client.query_df(RAW_AGG_QUERY)
    
    print("Running aggregation on Materialized View...")
    mv_df = client.query_df(MV_AGG_QUERY)
    
    client.close()
    
    print(f"Raw aggregation results returned {len(raw_df)} groups.")
    print(f"MV aggregation results returned {len(mv_df)} groups.")
    
    if len(raw_df) != len(mv_df):
        print(f"FAIL: Row count mismatch! Raw count: {len(raw_df)}, MV count: {len(mv_df)}")
        exit(1)
        
    # Sort and normalize columns to ensure deterministic comparison
    sort_cols = ["pickup_month", "VendorID", "payment_type"]
    raw_df = raw_df.sort_values(by=sort_cols).reset_index(drop=True)
    mv_df = mv_df.sort_values(by=sort_cols).reset_index(drop=True)
    
    # Cast types and round float values to avoid floating-point precision differences
    float_cols = ["total_fare", "total_tip", "total_distance"]
    for col in float_cols:
        raw_df[col] = raw_df[col].astype(float).round(4)
        mv_df[col] = mv_df[col].astype(float).round(4)
        
    int_cols = ["VendorID", "payment_type", "trip_count"]
    for col in int_cols:
        raw_df[col] = raw_df[col].astype(int)
        mv_df[col] = mv_df[col].astype(int)
        
    raw_df["pickup_month"] = pd.to_datetime(raw_df["pickup_month"])
    mv_df["pickup_month"] = pd.to_datetime(mv_df["pickup_month"])
    
    # Compare dataframes
    print("Comparing dataframes...")
    try:
        pd.testing.assert_frame_equal(raw_df, mv_df, check_dtype=False)
        print("\n" + "="*40)
        print("SUCCESS: Data validation passed!")
        print("Materialized View matches base table 100%.")
        print("Mismatched rows: 0")
        print("="*40)
    except AssertionError as e:
        print("\nFAIL: Mismatched rows found!")
        print(e)
        exit(1)

if __name__ == "__main__":
    validate_mv()
