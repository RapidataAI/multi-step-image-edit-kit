"""The Rapidata calls: fork the benchmark, read its photos, add your model with its crops, start
its votes, top it up. All through the `rapidata` SDK."""

from __future__ import annotations

import time
from pathlib import Path

from msie_kit.photos import Photo, from_prompt

# Multi-step Image Edit on benchmark.ai.
PUBLIC_BENCHMARK = "bmk_1ZqZJsP7VXHeeH"


def client():
    """Logs in with RAPIDATA_CLIENT_ID / RAPIDATA_CLIENT_SECRET, or in the browser the first time."""
    from rapidata import RapidataClient

    return RapidataClient()


def _api(rapidata):
    # The SDK has no method for fork, prompt segments or top-ups yet; its generated
    # API client has them all.
    return rapidata._openapi_service.leaderboard


def fork(rapidata, source: str = PUBLIC_BENCHMARK, wait_seconds: int = 1800) -> str:
    """A copy of the benchmark in your organization, with its photos, the public models and their
    votes; returns its id once the copy is ready."""
    api = _api(rapidata).benchmark_api
    benchmark_id = api.benchmark_benchmark_id_fork_post(benchmark_id=source).id
    deadline = time.monotonic() + wait_seconds
    while True:
        status = str(api.benchmark_benchmark_id_get(benchmark_id=benchmark_id).fork_status.value)
        if status == "Ready":
            return benchmark_id
        if status == "Failed":
            raise SystemExit(f"fork {benchmark_id} failed on the platform; fork again")
        if time.monotonic() > deadline:
            raise SystemExit(f"fork {benchmark_id} is still copying; check it later with `msie status`")
        time.sleep(10)


def photos(rapidata, benchmark_id: str) -> list[Photo]:
    api = _api(rapidata).benchmark_api
    found, page = [], 1
    while True:
        result = api.benchmark_benchmark_id_prompts_get(benchmark_id=benchmark_id, page=page, page_size=100)
        found += [from_prompt(item.to_dict()) for item in result.items]
        if page >= (result.total_pages or 1):
            return found
        page += 1


def add_model(
    rapidata, benchmark_id: str, name: str, crops: list[tuple[str, Path]], candidate: bool = False
) -> str:
    """The participant with one face crop per photo; not submitted yet."""
    benchmark = rapidata.mri.get_benchmark_by_id(benchmark_id)
    participant = benchmark.add_model(
        name=name,
        media=[str(path) for _, path in crops],
        identifiers=[photo_id for photo_id, _ in crops],
        is_candidate=candidate,
    )
    return participant.id


def set_starting_responses(rapidata, benchmark_id: str, responses: int) -> None:
    """The size of the starting run of every model submitted from now on, on each leaderboard."""
    from rapidata.api_client.models.update_leaderboard_endpoint_input import UpdateLeaderboardEndpointInput

    api = _api(rapidata)
    boards = api.benchmark_api.benchmark_benchmark_id_leaderboards_get(benchmark_id=benchmark_id).items
    for board in boards:
        api.leaderboard_api.leaderboard_leaderboard_id_patch(
            leaderboard_id=board.id,
            update_leaderboard_endpoint_input=UpdateLeaderboardEndpointInput(responseBudget=responses),
        )


def submit(rapidata, participant_id: str) -> None:
    """Starts the starting run: your model's first votes against the field."""
    from rapidata.api_client.models.submit_participants_endpoint_input import SubmitParticipantsEndpointInput

    _api(rapidata).participant_api.participants_submit_post(
        submit_participants_endpoint_input=SubmitParticipantsEndpointInput(participantIds=[participant_id])
    )


def promote(rapidata, participant_id: str) -> None:
    """A candidate joins the field: models submitted from now on play it too."""
    _api(rapidata).participant_api.participant_participant_id_promote_post(participant_id=participant_id)


def response_rate(rapidata, benchmark_id: str) -> float | None:
    """Your organization's price per response, from the platform's estimate for your latest run on
    this fork; None before your first run."""
    api = _api(rapidata)
    jobs = rapidata._openapi_service.order.job_api
    for board in api.benchmark_api.benchmark_benchmark_id_leaderboards_get(benchmark_id=benchmark_id).items:
        runs = api.leaderboard_api.leaderboard_leaderboard_id_runs_get(
            leaderboard_id=board.id, sort=["-created_at"], page_size=50
        ).items
        for run in runs:
            if run.job_id:
                return float(jobs.job_job_id_cost_estimate_get(job_id=run.job_id).cost_per_response)
    return None


def top_up(rapidata, benchmark_id: str, participant_id: str, responses: int) -> str:
    from rapidata.api_client.models.top_up_participants_endpoint_input import TopUpParticipantsEndpointInput

    result = _api(rapidata).benchmark_api.benchmark_benchmark_id_runs_top_up_post(
        benchmark_id=benchmark_id,
        top_up_participants_endpoint_input=TopUpParticipantsEndpointInput(
            participantIds=[participant_id], responsesPerParticipant=responses
        ),
    )
    return ", ".join(run.run_id for run in result.runs)

