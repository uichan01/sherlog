import { useEffect, useState, type RefObject } from 'react'
import type { BackendApi } from '../../../../shared/backend.ts'
import type { ApiBaseline, ApiJobListItem } from '../../../../shared/api-types.ts'
import { BackendBaselineModel } from './model.ts'
import { BaselineCreationDialog } from './BaselineCreationDialog'

/** The same editor as the analysis wizard, scoped to a completed analysis. */
export function StandaloneBaselineCreator({api,job,open,onOpenChange,onSaved,returnFocus}:{
  api:BackendApi;job:ApiJobListItem;open:boolean;onOpenChange:(open:boolean)=>void;
  onSaved:(baseline:ApiBaseline)=>void;returnFocus:RefObject<HTMLButtonElement|null>
}) {
  const [model]=useState(()=>new BackendBaselineModel(api,job.module_id,job.profile_version))
  useEffect(()=>{void model.initialize(job.job_id);return model.dispose},[model,job.job_id])
  return <BaselineCreationDialog model={model} editing={open} setEditing={onOpenChange}
    onSaved={onSaved} returnFocus={returnFocus}
    context={`기준 비교 / ${job.equipment_id} / ${job.pm} / ${job.target_date}`}/>
}
