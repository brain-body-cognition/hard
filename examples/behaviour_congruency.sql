WITH by_person AS (
    SELECT o.participant_id, c.condition_label,
           avg(t.response_time_ms) AS mean_ms
    FROM behaviour_trials t
    JOIN observation_units o USING (observation_unit_id)
    JOIN conditions c ON t.condition_id = c.condition_id
    WHERE t.correct = 1
    GROUP BY o.participant_id, c.condition_label
), paired AS (
    SELECT participant_id,
           max(mean_ms) FILTER (WHERE condition_label = 'congruent') AS congruent,
           max(mean_ms) FILTER (WHERE condition_label = 'incongruent') AS incongruent
    FROM by_person GROUP BY participant_id
)
SELECT count(*) AS paired_people, avg(incongruent - congruent) AS mean_cost_ms
FROM paired
WHERE congruent IS NOT NULL AND incongruent IS NOT NULL;
