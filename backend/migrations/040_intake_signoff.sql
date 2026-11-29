ALTER TABLE wash_days
    ADD COLUMN intake_stopped boolean,
    ADD COLUMN received_signed_at timestamptz,
    ADD COLUMN status_signed_at timestamptz;

-- 既有实收账按正常开洗日补齐签署，签署时间记为当晚 20:00。
UPDATE wash_days
SET intake_stopped = false,
    received_signed_at = work_on + time '20:00',
    status_signed_at = work_on + time '20:00'
WHERE is_open AND received_sleeves IS NOT NULL;

ALTER TABLE wash_days
    ADD CONSTRAINT wash_days_signoff CHECK (
        (received_sleeves IS NULL) = (received_signed_at IS NULL)
        AND (intake_stopped IS NULL) = (status_signed_at IS NULL)
        AND (is_open OR (intake_stopped IS NULL AND status_signed_at IS NULL))
    );
