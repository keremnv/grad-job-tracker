"""Bounded, local condition processing for one explicitly selected, monitored source."""
from . import runtime
from .common import digest
from .postgres import analyse_retained_version, analyse_version

# Screen at selection time. Match the actual projection basis and both downstream
# transformations, including the current mapping. Never upgrade retained evidence
# to an HTTP receipt by inference.
_PENDING = """
SELECT p.current_version_id AS version_id
FROM jobwatch.postings p
JOIN jobwatch.posting_versions v ON v.id = p.current_version_id
JOIN jobwatch.sources s ON s.id = p.source_id
WHERE s.id = %s AND s.provider = %s AND s.status = 'monitored'
  AND p.status = 'listed' AND p.verdict IN ('priority', 'review')
  AND v.origin = 'collector'
  AND (s.provider = 'workday' OR EXISTS (
    SELECT 1 FROM jobwatch.listing_observations o
    JOIN jobwatch.acquisition_runs r ON r.acquisition_run_id = o.run_ref
    JOIN jobwatch.coverage_assessments a ON a.coverage_assessment_id = o.coverage_ref
    WHERE o.seen_version = v.id AND o.outcome = 'seen'
      AND r.publication_status = 'published' AND a.capture_validity = 'valid'
  ))
  AND NOT EXISTS (
    SELECT 1 FROM jobwatch.research_condition_analysis c
    JOIN jobwatch.analysis_artifacts result ON result.artifact_id = c.artifact_id
    JOIN jobwatch.analysis_artifacts projection
      ON projection.artifact_id = result.input_manifest->'projection'->>'artifact'
    JOIN jobwatch.analysis_artifacts annotated
      ON annotated.artifact_id = result.input_manifest->'condition_document'->>'artifact'
    JOIN jobwatch.transformation_executions pe ON pe.execution_id = projection.execution
    JOIN jobwatch.transformations pt ON pt.transformation_id = pe.operation
    JOIN jobwatch.transformation_executions ae ON ae.execution_id = annotated.execution
    JOIN jobwatch.transformations at ON at.transformation_id = ae.operation
    WHERE c.version_id = v.id AND c.is_latest_interpretation
      AND c.transformation_revision = %s AND c.mapping_digest = %s
      AND pt.revision = %s AND at.revision = %s
      AND CASE WHEN s.provider = 'greenhouse'
          THEN projection.input_manifest->'source_document'->>'capture' IS NOT NULL
          ELSE projection.input_manifest->'source_document'->>'evidence_origin' = 'collector'
          END
  )
ORDER BY v.id
"""


def process_conditions(collector, source_id, *, limit, retained_workday=False):
    """Resume from durable artifacts. A failed version stays visible to the next pass."""
    if type(source_id) is not int or source_id < 1 or type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError('Specify one source and a batch of 1..100 versions')
    if type(retained_workday) is not bool:
        raise ValueError('Expected an explicit processing mode')
    provider = 'workday' if retained_workday else 'greenhouse'
    analyse = analyse_retained_version if retained_workday else analyse_version
    revisions = runtime.revisions()
    params = (source_id, provider, revisions['conditions'], digest(runtime.CONDITION_MAPPING),
              revisions['projection'], revisions['condition_document'])
    with collector._connection() as conn:
        source = conn.execute("""SELECT id FROM jobwatch.sources
            WHERE id = %s AND provider = %s AND status = 'monitored'""", (source_id, provider)).fetchone()
        if not source:
            raise ValueError('Expected a monitored source for the chosen processing mode')
        pending = conn.execute(_PENDING + ' LIMIT %s', (*params, limit)).fetchall()

    result = {'source_id': source_id, 'basis': 'retained_record_only' if retained_workday else 'qualified_capture_member',
              'selected': len(pending), 'processed': 0, 'failed': 0}
    for row in pending:
        try:
            report = analyse(collector, row['version_id'], outputs=('conditions',))
        except Exception:
            # Keep provider text and driver details out of the operational report.
            result['failed'] += 1
            continue
        result['failed' if report['failures'] else 'processed'] += 1
    with collector._connection() as conn:
        result['remaining'] = conn.execute(
            'SELECT count(*) AS n FROM (' + _PENDING + ') pending', params).fetchone()['n']
    return result
