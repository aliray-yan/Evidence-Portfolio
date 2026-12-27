-- Earlier recovery runs could leave a failed conversion message after successful processing.
UPDATE cases SET processing_error = NULL
WHERE processing_error IS NOT NULL AND processing_status IN ('partial','ready')
  AND EXISTS (SELECT 1 FROM jobs WHERE jobs.case_id=cases.id AND jobs.status='completed')
  AND EXISTS (SELECT 1 FROM evidence WHERE evidence.case_id=cases.id AND evidence.kind='video');
