"""Strict JSON/HTTP boundary. Sync handlers run in FastAPI's worker pool."""

import asyncio
import json
from typing import Annotated

from counterspec_contracts import ContractValidationError, ErrorCode, strict_json_loads
from counterspec_contracts.errors import issue_from_pydantic
from fastapi import APIRouter, Depends, FastAPI, Header, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import Response
from fastapi.routing import APIRoute
from starlette.requests import ClientDisconnect

from .. import engine, impact
from ..analysis import service
from ..analysis.adapters import Adapters, AnalysisFailure, Deadline
from ..export.archive import acceptance_zip
from . import models as m


class StrictRequest(Request):
    async def body(self) -> bytes:
        if not hasattr(self, "bounded_body"):
            data = bytearray()
            deadline = self.state.deadline
            try:
                async with asyncio.timeout(deadline.require_time() / 1000):
                    async for chunk in self.stream():
                        if len(data) + len(chunk) > service.MAX_PAYLOAD_BYTES:
                            raise AnalysisFailure("payload_too_large", "JSON body exceeds 512 KiB")
                        data.extend(chunk)
            except TimeoutError as exc:
                raise AnalysisFailure("timeout", "Request body deadline exhausted") from exc
            except ClientDisconnect as exc:
                raise AnalysisFailure("invalid_request", "Incomplete request body") from exc
            self.bounded_body = bytes(data)
        return self.bounded_body

    async def json(self):
        if not hasattr(self, "decoded"):
            try:
                self.decoded = strict_json_loads(await self.body())
            except ContractValidationError as exc:
                raise AnalysisFailure("invalid_request", "Strict JSON decoding failed", issues=exc.issues) from exc
        return self.decoded


class StrictJSONRoute(APIRoute):
    def get_route_handler(self):
        handle = super().get_route_handler()

        async def bounded(request: Request):
            gate = request.app.state.concurrency_gate
            if not gate.try_acquire():
                raise AnalysisFailure("unavailable_dependency", "Server request concurrency limit reached")
            try:
                timeout_ms = request.app.state.analyze_timeout_ms if self.endpoint is analyze else service.DEFAULT_TIMEOUT_MS
                request.state.deadline = Deadline.start(timeout_ms)
                media_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
                if not (media_type == "application/json" or (media_type.startswith("application/") and media_type.endswith("+json"))):
                    raise AnalysisFailure("unsupported_media_type", "Send an application/json request body")
                wrapped = StrictRequest(request.scope, request.receive)
                # Check framing before FastAPI translates body parse exceptions to generic HTTP 400.
                await wrapped.json()
                return await handle(wrapped)
            finally:
                gate.release()

        return bounded


def get_adapters(request: Request) -> Adapters:
    return request.app.state.adapters


async def get_analysis(request: Request, adapters: Annotated[Adapters, Depends(get_adapters)]) -> service.Analysis:
    request.state.mode = adapters.mode
    return service.Analysis(adapters, request.state.deadline)


UseAnalysis = Annotated[service.Analysis, Depends(get_analysis)]
_STATUS = {
    "invalid_request": 422, "invalid_specification": 422, "invalid_input": 422, "invalid_interpretation": 422,
    "missing_facts": 422, "unsupported_specification": 422, "unavailable_dependency": 503, "dependency_failure": 502,
    "timeout": 504, "unresolved_specification": 409, "unsafe_evaluation": 422, "inconsistent_comparisons": 500,
    "payload_too_large": 413, "unsupported_media_type": 415,
}
router = APIRouter(
    route_class=StrictJSONRoute, tags=["analysis"],
    responses={code: {"model": m.ErrorResponse} for code in sorted(set(_STATUS.values()))},
)


def _error(request: Request, exc: AnalysisFailure) -> Response:
    response = m.ErrorResponse(
        error=exc.code, message=str(exc), mode=getattr(request.state, "mode", None),
        dependency=exc.dependency, issues=exc.issues, missing_facts=exc.missing_facts,
    )
    # Rejected JSON keys/paths may themselves contain escaped lone surrogates.
    content = json.dumps(response.model_dump(exclude_none=True), ensure_ascii=True, allow_nan=False)
    return Response(content=content, status_code=_STATUS[exc.code], media_type="application/json")


def install_analysis(app: FastAPI) -> None:
    @app.exception_handler(AnalysisFailure)
    async def on_failure(request: Request, exc: AnalysisFailure):
        return _error(request, exc)

    @app.exception_handler(ContractValidationError)
    async def on_contract_failure(request: Request, exc: ContractValidationError):
        return _error(request, AnalysisFailure("invalid_specification", "CSL contract validation failed", issues=exc.issues))

    @app.exception_handler(RequestValidationError)
    async def on_bad_request(request: Request, exc: RequestValidationError):
        errors = exc.errors()
        code = "invalid_specification" if any(tuple(error["loc"][:2]) == ("body", "specification") for error in errors) else "invalid_request"
        issues = tuple(issue_from_pydantic({**error, "loc": tuple(error["loc"])[1:]}) for error in errors[:32])
        return _error(request, AnalysisFailure(code, "Request validation failed", issues=issues))

    app.include_router(router)


@router.post("/analyze", response_model_exclude_none=True)
def analyze(body: m.AnalyzeRequest, analysis: UseAnalysis) -> m.AnalyzeResponse:
    validated, provenance = analysis.extract(body.text, language=body.language)
    comparisons = analysis.compare(validated.specification, minimize=body.minimize)
    return m.AnalyzeResponse(
        mode=analysis.adapters.mode, specification=validated.specification, provenance=provenance,
        limitations=validated.limitations, comparison=m.ComparisonReport.from_comparisons(comparisons),
    )


@router.post("/interpretations/inspect", response_model_exclude_none=True)
def inspect_interpretation(body: m.InspectRequest, analysis: UseAnalysis) -> m.InspectResponse:
    validated = analysis.validate(body.specification)
    spec = validated.specification
    return m.InspectResponse(
        mode=analysis.adapters.mode, limitations=validated.limitations,
        interpretation=service.candidate(spec, body.interpretation_id),
        source=spec.source, source_evidence=spec.source_evidence, ambiguities=spec.ambiguities,
        definitions=spec.definitions, inputs=dict(spec.inputs), domains=dict(spec.domains),
        outputs=dict(spec.outputs), observables=spec.observables,
    )


@router.post("/compare", response_model_exclude_none=True)
def compare(body: m.CompareRequest, analysis: UseAnalysis) -> m.CompareResponse:
    validated = analysis.validate(body.specification)
    ids = body.interpretation_ids
    comparisons = analysis.compare(validated.specification, (ids[0], ids[1]) if ids is not None else None, minimize=body.minimize)
    return m.CompareResponse(mode=analysis.adapters.mode, limitations=validated.limitations,
                             comparison=m.ComparisonReport.from_comparisons(comparisons))


@router.post("/evaluate", response_model_exclude_none=True)
def evaluate(body: m.EvaluateRequest, analysis: UseAnalysis) -> m.EvaluateResponse:
    validated = analysis.validate(body.specification)
    spec = validated.specification
    return m.EvaluateResponse(
        mode=analysis.adapters.mode, limitations=validated.limitations, domains=dict(spec.domains),
        evaluation=m.Evaluation.from_run(analysis.evaluate(spec, body.interpretation_id, body.inputs)),
    )


@router.post("/simulate", response_model_exclude_none=True)
def simulate(body: m.SimulateRequest, analysis: UseAnalysis) -> m.SimulateResponse:
    # CS-04 checks the full submission. Keep caller IDs rather than the normalized
    # graph's IDs so hand-authored specs and structurally identical candidates work.
    validated = analysis.validate(body.specification)
    spec = body.specification
    ids = (body.interpretation_ids[0], body.interpretation_ids[1])
    for item in ids:
        service.candidate(spec, item)
    try:
        report = impact.simulate(spec, ids, seed=body.seed, sample_count=body.sample_count,
                                 check_budget=analysis.deadline.require_time)
    except engine.EvaluationError as exc:
        code = "unsafe_evaluation" if exc.issue.code is ErrorCode.OUT_OF_SAFE_INTEGER_RANGE else "invalid_specification"
        raise AnalysisFailure(code, "Sampled evaluation failed; no summary was produced", issues=(exc.issue,)) from exc
    return m.SimulateResponse(
        mode=analysis.adapters.mode, simulation=report,
        limitations=(*validated.limitations, "Synthetic sample only; not a Z3 proof or a business forecast."),
    )


@router.post("/clarify", response_model_exclude_none=True)
def clarify(body: m.ClarifyRequest, analysis: UseAnalysis) -> m.ClarifyResponse:
    if analysis.adapters.clarifier is None:
        raise service.unavailable("clarification")
    validated = analysis.validate(body.specification)
    comparisons = analysis.compare(validated.specification, reserve_ms=service.CLARIFICATION_RESERVE_MS)
    state = analysis.clarify(comparisons, tuple(body.answers))
    return m.ClarifyResponse(
        mode=analysis.adapters.mode, limitations=validated.limitations, clarification=state,
        comparison=m.ComparisonReport.from_comparisons(comparisons),
    )


@router.post(
    "/export", response_model=m.ExportResponse, response_model_exclude_none=True,
    responses={200: {"content": {"application/zip": {"schema": {"type": "string", "format": "binary"}}}}},
)
def export(
    body: m.ExportRequest, analysis: UseAnalysis, response: Response, accept: Annotated[str | None, Header()] = None,
) -> m.ExportResponse | Response:
    if analysis.adapters.exporter is None:
        raise service.unavailable("export")
    validated = analysis.validate(body.specification)
    resolved, bundle = analysis.export(validated.specification, body.interpretation_id, tuple(body.answers))
    if accept is not None and accept.strip().lower() == "application/zip":
        content = acceptance_zip(resolved, bundle)
        analysis.deadline.require_time()
        return Response(content, media_type="application/zip", headers={
            "Content-Disposition": 'attachment; filename="counterspec-acceptance.zip"',
            "Vary": "Accept",
        })
    response.headers["Vary"] = "Accept"
    return m.ExportResponse(mode=analysis.adapters.mode, limitations=validated.limitations,
                            specification=resolved, interpretation_id=body.interpretation_id, bundle=bundle)
