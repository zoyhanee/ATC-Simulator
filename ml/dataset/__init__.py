"""
Dataset export from session logs (docs/runtime/20_dataset_generation_engine.md).

Tables, all keyed by session_id / t / track_id:

  track_points  one row per track per radar sweep: ground truth, what the
                controller saw, flight data (intent) and the truth source
  adsb_reports  real civil ADS-B reports (labels for trajectory prediction)
  decisions     DECISION_MADE with the commands it produced and their outcome
  events        every event with its ontology name and category

    from ml.dataset import SessionLog, track_points
    rows, info = track_points(SessionLog("logs/x.jsonl"))
"""

from ml.dataset.session_log import SessionLog
from ml.dataset.tables import adsb_reports, decisions, events, track_points
from ml.dataset.writer import write_table

__all__ = ["SessionLog", "track_points", "adsb_reports", "decisions", "events", "write_table"]
