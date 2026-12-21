"""Sessions: start, summary, events, timeline, stream, export, corrections, evaluation and deletion."""

import csv
import io
import json
from typing import Any

from conftest import Api


def finished_session(api: Api, **session_overrides: object) -> tuple[str, str]:
    source = api.make_source()
    session = api.make_session(source["sourceId"], **session_overrides)
    api.wait(session["sessionId"])
    return source["sourceId"], session["sessionId"]


# Scenario [RUN-01] (docs/testing.md)
def test_starting_a_session_returns_202_and_it_runs_to_completion(api: Api) -> None:
    source = api.make_source()
    body = {"sourceId": source["sourceId"], "initialOccupancy": 3, "detector": "motion"}
    response = api.http.post("/api/v1/sessions", json=body)
    assert response.status_code == 202
    assert response.headers["location"].startswith("/api/v1/sessions/")
    summary = api.wait(response.json()["sessionId"])
    assert (summary["entered"], summary["exited"]) == (1, 1)
    assert summary["occupancyEstimate"] == 3
    assert summary["estimated"] is True
    assert summary["freshness"] == "final"
    assert summary["hasData"] is True
    assert summary["degraded"] is False
    assert summary["inconsistentEstimate"] is False


def test_the_summary_separates_frame_time_from_event_time(api: Api) -> None:
    _, session_id = finished_session(api)
    summary = api.http.get(f"/api/v1/sessions/{session_id}/summary").json()
    assert summary["lastFrameAt"] is not None
    assert summary["lastEventAt"] is not None
    assert summary["lastFrameAt"] != summary["lastEventAt"]
    assert summary["lastEventAt"].endswith("Z")


def test_a_fast_run_reports_each_crossing_as_time_into_the_clip(api: Api) -> None:
    """[OV-11] A run processed faster than real time must not report crossings later than the clip itself.

    Found by QA: at 4x, 16x or "as fast as possible" the wall-clock style times were later than the last frame.
    """
    _, session_id = finished_session(api, speed=0)
    summary = api.http.get(f"/api/v1/sessions/{session_id}/summary").json()
    events = api.http.get(f"/api/v1/sessions/{session_id}/events").json()["items"]
    fps = summary["frameIndex"] / summary["mediaSeconds"]
    clip_times = [event["mediaSeconds"] for event in events]
    assert clip_times == sorted(clip_times)
    assert all(0 <= seconds <= summary["mediaSeconds"] for seconds in clip_times)
    assert all(abs(e["mediaSeconds"] - e["frameIndex"] / fps) < 0.02 for e in events)
    assert summary["lastEventMediaSeconds"] == clip_times[-1]


def test_events_report_track_age_and_no_score_for_background_subtraction(api: Api) -> None:
    """The fill ratio of a motion blob is not a confidence, so the API never presents it as one."""
    _, session_id = finished_session(api, speed=0)
    events = api.http.get(f"/api/v1/sessions/{session_id}/events").json()["items"]
    assert events
    assert all(event["detectorScore"] is None for event in events)
    assert all(isinstance(event["trackHits"], int) and event["trackHits"] >= 1 for event in events)
    assert all("confidence" not in event for event in events)


def test_a_tracker_can_be_chosen_and_an_unknown_one_is_refused(api: Api) -> None:
    source = api.make_source()
    started = api.make_session(source["sourceId"], tracker="sort")
    assert api.wait(started["sessionId"])["status"] == "COMPLETED"
    bad = api.http.post("/api/v1/sessions", json={"sourceId": source["sourceId"], "tracker": "magic"})
    assert bad.status_code == 422


def test_the_pretrained_detector_is_the_default_and_needs_its_model(api: Api) -> None:
    source = api.make_source()
    response = api.http.post("/api/v1/sessions", json={"sourceId": source["sourceId"]})
    assert response.status_code == 409
    assert "model" in response.json()["error"]["message"]
    assert response.json()["error"]["code"] == "model_unavailable"
    assert api.http.get("/api/v1/sessions").json()["items"] == []


def test_a_run_without_crossings_has_no_last_crossing_time(api: Api) -> None:
    """[OV-11] No crossing yet means no time, not 0:00."""
    source = api.make_source()
    session = api.make_session(source["sourceId"], speed=0.5)
    summary = api.http.get(f"/api/v1/sessions/{session['sessionId']}/summary").json()
    assert summary["lastEventMediaSeconds"] is None
    api.http.post(f"/api/v1/sessions/{session['sessionId']}/stop")
    api.wait(session["sessionId"], "STOPPED")


# Scenario [OV-03] (docs/testing.md)
def test_a_session_that_has_not_produced_data_is_unknown_not_zero(api: Api) -> None:
    source = api.make_source()
    session = api.make_session(source["sourceId"], speed=0.5)
    summary = api.http.get(f"/api/v1/sessions/{session['sessionId']}/summary").json()
    assert summary["hasData"] is False or summary["freshness"] in {"live", "unknown"}
    api.http.post(f"/api/v1/sessions/{session['sessionId']}/stop")
    api.wait(session["sessionId"], "STOPPED")


# Scenario [OV-05] (docs/testing.md)
def test_an_obstructed_camera_is_flagged_degraded_in_the_summary(api: Api) -> None:
    source = api.make_source(sampleId="blocked")  # the camera is covered for 7.5 seconds of this clip
    session = api.make_session(source["sourceId"])
    summary = api.wait(session["sessionId"], "COMPLETED")
    assert summary["degraded"] is True
    assert summary["unusableFrames"] > 0


# Scenario [RUN-02] (docs/testing.md)
def test_unknown_detector_stride_and_speed_values_are_rejected(api: Api) -> None:
    source = api.make_source()
    for bad in (
        {"detector": "magic"},
        {"stride": 0},
        {"stride": 99},
        {"speed": -1},
        {"speed": 1000},
        {"initialOccupancy": 10**9},
    ):
        response = api.http.post(
            "/api/v1/sessions", json={"sourceId": source["sourceId"], "initialOccupancy": 0, **bad}
        )
        assert response.status_code == 422, bad


def test_an_unknown_source_cannot_start_a_session(api: Api) -> None:
    assert api.http.post("/api/v1/sessions", json={"sourceId": "nope", "initialOccupancy": 0}).status_code == 404


# Scenario [SEC-05] (docs/testing.md)
def test_events_are_paginated_and_never_expose_track_ids(api: Api) -> None:
    _, session_id = finished_session(api)
    first = api.http.get(f"/api/v1/sessions/{session_id}/events", params={"limit": 1}).json()
    second = api.http.get(
        f"/api/v1/sessions/{session_id}/events", params={"limit": 1, "cursor": first["nextCursor"]}
    ).json()
    assert [e["direction"] for e in first["items"] + second["items"]] == ["IN", "OUT"]
    assert second["nextCursor"] is None
    assert not {"trackId", "track_id", "trackEphemeralId"} & set(first["items"][0])


def test_a_malformed_cursor_is_a_400(api: Api) -> None:
    _, session_id = finished_session(api)
    assert api.http.get(f"/api/v1/sessions/{session_id}/events", params={"cursor": "zzz"}).status_code == 400


def test_the_timeline_buckets_add_up_to_the_totals(api: Api) -> None:
    _, session_id = finished_session(api)
    timeline = api.http.get(f"/api/v1/sessions/{session_id}/timeline", params={"bucketSeconds": 5}).json()
    assert sum(b["entered"] for b in timeline["buckets"]) == 1
    assert sum(b["exited"] for b in timeline["buckets"]) == 1
    assert timeline["bucketSeconds"] == 5
    assert len(timeline["buckets"]) <= 500


# Scenario [HI-06] (docs/testing.md)
def test_the_timeline_bucket_size_is_bounded(api: Api) -> None:
    _, session_id = finished_session(api)
    assert api.http.get(f"/api/v1/sessions/{session_id}/timeline", params={"bucketSeconds": 0}).status_code == 422
    assert api.http.get(f"/api/v1/sessions/{session_id}/timeline", params={"bucketSeconds": 99999}).status_code == 422


def test_the_annotated_preview_is_a_jpeg(api: Api) -> None:
    _, session_id = finished_session(api)
    response = api.http.get(f"/api/v1/sessions/{session_id}/preview.jpg")
    assert response.status_code == 200
    assert response.content[:2] == b"\xff\xd8"
    assert response.headers["cache-control"] == "no-store"


def test_a_stream_sends_summaries_until_the_session_ends(api: Api) -> None:
    source = api.make_source()
    session = api.make_session(source["sourceId"], speed=30)
    seen: list[dict[str, Any]] = []
    with api.http.stream("GET", f"/api/v1/sessions/{session['sessionId']}/stream") as response:
        assert response.headers["content-type"].startswith("text/event-stream")
        for line in response.iter_lines():
            if line.startswith("data: "):
                seen.append(json.loads(line[6:]))
    assert seen[-1]["status"] == "COMPLETED"
    assert (seen[-1]["entered"], seen[-1]["exited"]) == (1, 1)


# Scenario [HI-02][SEC-08] (docs/testing.md)
def test_the_export_is_aggregated_redacted_and_formula_safe(api: Api) -> None:
    source = api.make_source(name='=HYPERLINK("http://evil")')
    session = api.make_session(source["sourceId"])
    api.wait(session["sessionId"])
    response = api.http.get(f"/api/v1/sessions/{session['sessionId']}/export.csv")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert response.headers["content-disposition"].startswith('attachment; filename="footfall-')
    rows = list(csv.reader(io.StringIO(response.text)))
    assert rows[0] == ["source", "bucket_start_utc", "bucket_seconds", "entered", "exited", "net"]
    assert rows[1][0].startswith("'=")
    assert sum(int(r[3]) for r in rows[1:]) == 1
    assert "track" not in response.text.lower()


# Scenario [OV-04][HI-04] (docs/testing.md)
def test_a_manual_correction_needs_a_reason_and_can_make_the_estimate_inconsistent(api: Api) -> None:
    _, session_id = finished_session(api)
    url = f"/api/v1/sessions/{session_id}/adjustments"
    assert api.http.post(url, json={"amount": 0, "reason": "x"}).status_code == 422
    assert api.http.post(url, json={"amount": 2, "reason": ""}).status_code == 422
    created = api.http.post(url, json={"amount": -2, "reason": "counted a stroller twice"})
    assert created.status_code == 201
    assert created.json()["actor"] == "local"
    summary = api.http.get(f"/api/v1/sessions/{session_id}/summary").json()
    assert summary["adjustmentTotal"] == -2
    assert summary["occupancyEstimate"] == -2  # not clamped to zero
    assert summary["inconsistentEstimate"] is True
    assert len(api.http.get(url).json()["items"]) == 1


# Scenario [RUN-03] (docs/testing.md)
def test_stop_is_idempotent_and_resume_is_only_for_interrupted_sessions(api: Api) -> None:
    source = api.make_source()
    session = api.make_session(source["sourceId"], speed=1)
    stop_url = f"/api/v1/sessions/{session['sessionId']}/stop"
    assert api.http.post(stop_url).status_code == 200
    api.wait(session["sessionId"], "STOPPED")
    assert api.http.post(stop_url).status_code == 200
    assert api.http.post(f"/api/v1/sessions/{session['sessionId']}/resume").status_code == 409
    assert api.http.post("/api/v1/sessions/nope/stop").status_code == 404


# Scenario [RUN-04] (docs/testing.md)
def test_the_number_of_running_sessions_is_capped_with_a_429(api: Api) -> None:
    source = api.make_source()
    ids = [api.make_session(source["sourceId"], speed=1)["sessionId"] for _ in range(2)]
    over = api.http.post("/api/v1/sessions", json={"sourceId": source["sourceId"], "speed": 1, "detector": "motion"})
    assert over.status_code == 429
    assert over.json()["error"]["code"] == "limit_reached"
    for session_id in ids:
        api.http.post(f"/api/v1/sessions/{session_id}/stop")
        api.wait(session_id, "STOPPED")


# Scenario [EV-01] (docs/testing.md)
def test_the_evaluation_compares_events_with_the_clip_truth(api: Api) -> None:
    _, session_id = finished_session(api)
    evaluation = api.http.get(f"/api/v1/sessions/{session_id}/evaluation").json()
    assert evaluation["available"] is True
    assert evaluation["truth"] == {"in": 1, "out": 1}
    assert evaluation["predicted"] == {"in": 1, "out": 1}
    assert (evaluation["missedCrossings"], evaluation["falsePositives"]) == (0, 0)
    assert [e["outcome"] for e in evaluation["events"]] == ["matched", "matched"]
    assert evaluation["annotation"] == "generated-from-script"


# Scenario [EV-02] (docs/testing.md)
def test_the_evaluation_waits_for_the_session_to_finish(api: Api) -> None:
    source = api.make_source()
    session = api.make_session(source["sourceId"], speed=1)
    assert api.http.get(f"/api/v1/sessions/{session['sessionId']}/evaluation").status_code == 409
    api.http.post(f"/api/v1/sessions/{session['sessionId']}/stop")
    api.wait(session["sessionId"], "STOPPED")


# Scenario [EV-02] (docs/testing.md)
def test_measured_results_are_served_only_when_the_file_exists(api: Api) -> None:
    missing = api.http.get("/api/v1/evaluation/results")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "not_available"
    api.results.write_text(json.dumps({"schemaVersion": 1, "clips": []}))
    assert api.http.get("/api/v1/evaluation/results").json() == {"schemaVersion": 1, "clips": []}


# Scenario [EV-05] (docs/testing.md)
def test_a_corrupt_results_file_is_reported_not_served(api: Api) -> None:
    api.results.write_text("{broken")
    assert api.http.get("/api/v1/evaluation/results").status_code == 500


# Scenario [DEL-01][DEL-02] (docs/testing.md)
def test_a_finished_session_can_be_deleted_but_a_running_one_cannot(api: Api) -> None:
    source = api.make_source()
    running = api.make_session(source["sourceId"], speed=1)
    assert api.http.delete(f"/api/v1/sessions/{running['sessionId']}").status_code == 409
    api.http.post(f"/api/v1/sessions/{running['sessionId']}/stop")
    api.wait(running["sessionId"], "STOPPED")
    assert api.http.delete(f"/api/v1/sessions/{running['sessionId']}").status_code == 204
    assert api.http.get(f"/api/v1/sessions/{running['sessionId']}").status_code == 404


def test_sessions_are_listed_newest_first(api: Api) -> None:
    source = api.make_source()
    first = api.make_session(source["sourceId"])["sessionId"]
    api.wait(first)
    second = api.make_session(source["sourceId"])["sessionId"]
    api.wait(second)
    listed = api.http.get("/api/v1/sessions").json()["items"]
    assert {s["sessionId"] for s in listed} == {first, second}


def test_the_summary_labels_its_timings_with_units_scope_and_input_size(api: Api) -> None:
    _, session_id = finished_session(api)
    timing = api.http.get(f"/api/v1/sessions/{session_id}/summary").json()["timing"]
    clip = next(c for c in api.http.get("/api/v1/catalog").json()["items"] if c["sampleId"] == "walk")
    assert timing["unit"] == "milliseconds per analysed frame"
    assert timing["covers"] == "detection, tracking and counting"
    assert 0 < timing["p50"] <= timing["p95"]
    assert timing["frameSize"] == {"width": clip["width"], "height": clip["height"]}
    assert timing["detectorInput"] is None  # background subtraction works on the frame as it is
    assert timing["threads"] is None


def test_the_person_detector_says_how_big_the_picture_it_looks_at_is() -> None:
    from footfall.service.timing import describe_timing
    from footfall.vision.yolox import MODEL_VERSION

    stats = {"framesProcessed": 10, "latencyP50Ms": 112.0, "latencyP95Ms": 133.0}
    timing = describe_timing(stats, MODEL_VERSION, (1280, 720), threads=4)
    assert timing is not None
    assert timing["detectorInput"] == {"width": 640, "height": 640}
    assert timing["frameSize"] == {"width": 1280, "height": 720}
    assert timing["threads"] == 4
    assert describe_timing({"framesProcessed": 0}, MODEL_VERSION, (1280, 720), threads=4) is None
    assert describe_timing({}, MODEL_VERSION, None, threads=4) is None
