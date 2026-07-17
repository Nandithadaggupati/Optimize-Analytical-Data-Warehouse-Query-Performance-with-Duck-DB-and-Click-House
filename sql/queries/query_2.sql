WITH daily_stats AS (
    SELECT
        coalesce(VendorID, 0) AS VendorID,
        date_trunc('day', tpep_pickup_datetime) AS pickup_date,
        SUM(total_amount) AS daily_total_amount,
        COUNT(*) AS daily_trip_count
    FROM yellow_taxi_trips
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
