WITH hourly_stats AS (
    SELECT
        hour(tpep_pickup_datetime) AS pickup_hour,
        DOLocationID,
        COUNT(*) AS trip_count,
        ROW_NUMBER() OVER (
            PARTITION BY hour(tpep_pickup_datetime)
            ORDER BY COUNT(*) DESC
        ) AS rank_num
    FROM yellow_taxi_trips
    WHERE payment_type = 1 AND trip_distance > 2.0
    GROUP BY pickup_hour, DOLocationID
)
SELECT
    pickup_hour,
    DOLocationID,
    trip_count
FROM hourly_stats
WHERE rank_num <= 5
ORDER BY pickup_hour, trip_count DESC;
