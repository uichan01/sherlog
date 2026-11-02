"""Attach explicitly selected normal references; never run a model or compare values.

BE duration-deviation incidents remain a separate calculation. Toby later builds
its own reference from the exact included samples, through applied_baseline.
"""
import json

from api.errors import ApiError
from api.evidence_repository import applied_baseline, invalid_baseline
from api.execution_repository import ExecutionResolver
from api.job_repository import job_row


async def attach_selected_baselines(ctx, *, page_size=50):
    cursor = ''
    while True:
        def save(unit, job_id):
            job = job_row(unit, job_id)
            config = json.loads(job['config_json'])
            choices = {(c['recipe'], c['process_type']): c['baseline_id']
                       for c in config['baselines'] if c.get('baseline_id')}
            if not choices:
                return None
            # Validate even if this day's processes do not match a choice.
            for (recipe, process_type), bid in choices.items():
                baseline = unit.fetchone('SELECT * FROM normal_baseline WHERE baseline_id=?', (bid,))
                if (baseline is None or
                        (baseline['module_id'], baseline['profile_version'], baseline['recipe'], baseline['process_type']) !=
                        (job['module_id'], job['profile_version'], recipe, process_type) or
                        json.loads(baseline['metrics_json']).get('rules_version') != config['policy']['rules_version']):
                    invalid_baseline()
            rows = unit.fetchall("SELECT * FROM execution WHERE job_id=? AND execution_type='process' "
                                 'AND execution_id>? ORDER BY execution_id LIMIT ?', (job_id, cursor, page_size))
            if not rows:
                return None
            resolver = ExecutionResolver(unit, job_id, rows)
            for row in rows:
                process = resolver.restore(row)
                recipe = process.attributes.recipe
                bid = choices.get((recipe.value, process.process_type)) if recipe.state == 'confirmed' else None
                if bid is None:
                    continue
                process = process.model_copy(update={'baseline_id': bid})
                # Same source, sample and scope checks used by the AI API. A bad
                # reference must fail here, not silently turn into no baseline.
                applied_baseline(unit, job, config, process)
                unit.execute('UPDATE execution SET baseline_id=? WHERE job_id=? AND execution_id=?',
                             (bid, job_id, process.execution_id))
            return rows[-1]['execution_id']
        try:
            next_cursor = await ctx.write_batch(save)
        except ApiError:
            await ctx.issue('BASELINE_ATTACHMENT_FAILED', '선택한 정상 기준의 범위·표본·근거 검증에 실패했습니다.')
            raise
        if next_cursor is None:
            break
        cursor = next_cursor
