DROP TABLE IF EXISTS yellow_taxi_trips_mv;
DROP TABLE IF EXISTS yellow_taxi_trips_mv_dest;
DROP TABLE IF EXISTS yellow_taxi_trips_mv2;
DROP TABLE IF EXISTS yellow_taxi_trips_mv2_dest;
DROP TABLE IF EXISTS yellow_taxi_trips_opt;

CREATE TABLE yellow_taxi_trips_opt (
    VendorID Int32,
    tpep_pickup_datetime DateTime,
    tpep_dropoff_datetime DateTime,
    passenger_count Nullable(Float64),
    trip_distance Float64,
    RatecodeID Nullable(Float64),
    store_and_fwd_flag Nullable(String),
    PULocationID Int32,
    DOLocationID Int32,
    payment_type Int32,
    fare_amount Float64,
    extra Float64,
    mta_tax Float64,
    tip_amount Float64,
    tolls_amount Float64,
    improvement_surcharge Float64,
    total_amount Float64,
    congestion_surcharge Nullable(Float64),
    Airport_fee Nullable(Float64)
) ENGINE = MergeTree()
PARTITION BY toYYYYMM(tpep_pickup_datetime)
ORDER BY (payment_type, VendorID, tpep_pickup_datetime);

CREATE TABLE yellow_taxi_trips_mv_dest (
    VendorID Int32,
    payment_type Int32,
    pickup_month DateTime,
    total_fare Float64,
    total_tip Float64,
    total_distance Float64,
    trip_count Int64
) ENGINE = SummingMergeTree()
PRIMARY KEY (VendorID, payment_type, pickup_month)
ORDER BY (VendorID, payment_type, pickup_month);

CREATE MATERIALIZED VIEW yellow_taxi_trips_mv
TO yellow_taxi_trips_mv_dest AS
SELECT
    coalesce(VendorID, 0) AS VendorID,
    coalesce(payment_type, 0) AS payment_type,
    dateTrunc('month', tpep_pickup_datetime) AS pickup_month,
    SUM(fare_amount) AS total_fare,
    SUM(tip_amount) AS total_tip,
    SUM(trip_distance) AS total_distance,
    COUNT(*) AS trip_count
FROM yellow_taxi_trips_opt
GROUP BY VendorID, payment_type, pickup_month;

CREATE TABLE yellow_taxi_trips_mv2_dest (
    VendorID Int32,
    pickup_date DateTime,
    daily_total_amount Float64,
    daily_trip_count Int64
) ENGINE = SummingMergeTree()
PRIMARY KEY (VendorID, pickup_date)
ORDER BY (VendorID, pickup_date);

CREATE MATERIALIZED VIEW yellow_taxi_trips_mv2
TO yellow_taxi_trips_mv2_dest AS
SELECT
    coalesce(VendorID, 0) AS VendorID,
    dateTrunc('day', tpep_pickup_datetime) AS pickup_date,
    SUM(total_amount) AS daily_total_amount,
    COUNT(*) AS daily_trip_count
FROM yellow_taxi_trips_opt
GROUP BY VendorID, pickup_date;
