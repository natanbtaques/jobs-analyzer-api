from fastapi import APIRouter, Depends, Response, status

from app.api.deps import AnalyzerDep, require_api_key
from app.api.schemas import AnalysisOut, BatchIn, BatchOut, JobIn

router = APIRouter(prefix="/api/analyze", tags=["analyze"], dependencies=[Depends(require_api_key)])


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    responses={200: {"model": AnalysisOut, "description": "Already analyzed: the stored result is returned"}},
)
async def analyze_one(job: JobIn, response: Response, analyze: AnalyzerDep) -> AnalysisOut:
    outcome = (await analyze([job.to_posting()])).outcomes[0]
    if outcome.duplicate:
        response.status_code = status.HTTP_200_OK
    return AnalysisOut.build(outcome.job, outcome.duplicate)


@router.post("/batch")
async def analyze_many(batch: BatchIn, analyze: AnalyzerDep) -> BatchOut:
    result = await analyze([job.to_posting() for job in batch.jobs])
    return BatchOut(results=[AnalysisOut.build(o.job, o.duplicate) for o in result.outcomes], summary=result.summary)
