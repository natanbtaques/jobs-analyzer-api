from fastapi import APIRouter, Depends, Response, status

from app.api.deps import AIDep, RepositoryDep, SessionDep, SettingsDep, require_api_key
from app.api.schemas import AnalysisOut, BatchIn, BatchOut, BatchSummaryOut, JobIn, analysis_out
from app.core.analyzer import analyze_batch

router = APIRouter(prefix="/api/analyze", tags=["analyze"], dependencies=[Depends(require_api_key)])


@router.post(
    "",
    response_model=AnalysisOut,
    status_code=status.HTTP_201_CREATED,
    responses={200: {"model": AnalysisOut, "description": "Already analyzed: the stored result is returned"}},
)
async def analyze_one(
    job: JobIn,
    response: Response,
    repository: RepositoryDep,
    session: SessionDep,
    ai: AIDep,
    settings: SettingsDep,
) -> AnalysisOut:
    result = await analyze_batch([job.to_input()], repository, ai, settings)
    await session.commit()
    outcome = result.outcomes[0]
    if outcome.duplicate:
        response.status_code = status.HTTP_200_OK
    return analysis_out(outcome.job, outcome.duplicate)


@router.post("/batch", response_model=BatchOut)
async def analyze_many(
    batch: BatchIn,
    repository: RepositoryDep,
    session: SessionDep,
    ai: AIDep,
    settings: SettingsDep,
) -> BatchOut:
    result = await analyze_batch([job.to_input() for job in batch.jobs], repository, ai, settings)
    await session.commit()
    return BatchOut(
        results=[analysis_out(o.job, o.duplicate) for o in result.outcomes],
        summary=BatchSummaryOut.model_validate(result.summary, from_attributes=True),
    )
