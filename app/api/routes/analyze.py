from fastapi import APIRouter, Depends, Response, status

from app.api.deps import AnalyzerDep, require_api_key
from app.api.schemas import UNAUTHORIZED, AnalysisOut, BatchIn, BatchOut, JobIn

router = APIRouter(
    prefix="/api/analyze", tags=["analyze"], dependencies=[Depends(require_api_key)], responses=UNAUTHORIZED
)


@router.post(
    "",
    summary="Analyze one job",
    status_code=status.HTTP_201_CREATED,
    responses={
        201: {"description": "New job: scored, analyzed by AI when it qualifies, and stored"},
        200: {"model": AnalysisOut, "description": "Already stored: the saved result is returned, `duplicate: true`"},
    },
)
async def analyze_one(job: JobIn, response: Response, analyze: AnalyzerDep) -> AnalysisOut:
    """Score a job, run the AI analysis if it qualifies, and store the result."""
    outcome = (await analyze([job.to_posting()])).outcomes[0]
    if outcome.duplicate:
        response.status_code = status.HTTP_200_OK
    return AnalysisOut.build(outcome.job, outcome.duplicate)


@router.post("/batch", summary="Analyze a batch of jobs")
async def analyze_many(batch: BatchIn, analyze: AnalyzerDep) -> BatchOut:
    """Score up to 100 jobs and store them. AI analysis runs only on the 5 best new jobs.

    This is the endpoint the scraper uses after each run.
    """
    result = await analyze([job.to_posting() for job in batch.jobs])
    return BatchOut(results=[AnalysisOut.build(o.job, o.duplicate) for o in result.outcomes], summary=result.summary)
