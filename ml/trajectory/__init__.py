"""
Trajectory prediction (roadmap stage 2): training samples from real
ADS-B reports, baseline predictors and their evaluation.

    reports = load_reports(["data/dataset/adsb_reports"])
    tracks, stats = build_tracks(reports)          # cleaned, 10 s grid
    rows = make_samples(tracks)                    # past 2 min -> future 10 min
    report = evaluate(load_samples("data/tp/tp_samples.parquet"))

Needs numpy (requirements-ml.txt).
"""

try:
    import numpy  # noqa: F401
except ImportError as exc:  # pragma: no cover - depends on the environment
    raise ImportError("ml.trajectory needs numpy: pip install -r requirements-ml.txt") from exc
