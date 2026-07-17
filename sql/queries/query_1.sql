SELECT
    coalesce(VendorID, 0) AS VendorID,
    coalesce(payment_type, 0) AS payment_type,
    date_trunc('month', tpep_pickup_datetime) AS pickup_month,
    SUM(fare_amount) AS total_fare,
    SUM(tip_amount) AS total_tip,
    SUM(trip_distance) / COUNT(*) AS avg_distance,
    COUNT(*) AS trip_count
FROM yellow_taxi_trips
GROUP BY VendorID, payment_type, pickup_month
ORDER BY pickup_month, total_fare DESC;
