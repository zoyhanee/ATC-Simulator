import json

from ml.dataset import adsb_reports
from tools import export_dataset
from tools.collect_adsb import SCHEMA, AdsbCollector
from traffic.reports import REPORT_FIELDS, TrafficSnapshot, parse_adsb_v2
from traffic.test.test_live_traffic import SAMPLE

DAY = 86400.0


class TimedProvider:
    """Returns SAMPLE fetched at the given epoch times; fails when told to."""

    name = "fake"
    circles = [(36.3, 127.8, 250.0)]

    def __init__(self, times):
        self.times = list(times)

    def fetch(self):
        t = self.times.pop(0)
        if t is None:
            raise OSError("network down")
        return TrafficSnapshot(source=self.name, fetched_at=t, reports=parse_adsb_v2(SAMPLE))


def lines(path):
    return [json.loads(line) for line in open(path, encoding="utf-8")]


def test_collector_appends_civil_snapshots_with_one_header_per_day(tmp_path) -> None:
    collector = AdsbCollector(TimedProvider([1000.0, 1010.0, DAY + 5.0]), str(tmp_path))
    assert collector.poll_once() == 2          # military / anonymous track dropped
    collector.poll_once()
    collector.poll_once()

    first = lines(collector.path_for(1000.0))
    assert first[0]["type"] == "header" and first[0]["schema"] == SCHEMA
    assert first[0]["fields"] == list(REPORT_FIELDS)
    assert [r["type"] for r in first] == ["header", "snapshot", "snapshot"]
    assert all(len(row) == len(REPORT_FIELDS) for row in first[1]["aircraft"])
    second = lines(collector.path_for(DAY + 5.0))
    assert [r["type"] for r in second] == ["header", "snapshot"]


def test_collector_keeps_running_after_a_failed_fetch(tmp_path) -> None:
    now = [0.0]
    provider = TimedProvider([1000.0, None, 1020.0, 1030.0])
    collector = AdsbCollector(provider, str(tmp_path), clock=lambda: now[0])
    messages = []

    def sleep(seconds):
        now[0] += seconds

    collector.run(interval_s=10.0, duration_s=35.0, sleep=sleep, log=messages.append)
    assert collector.snapshots == 3
    assert any("fetch failed" in m for m in messages)


def test_collector_files_export_as_adsb_reports(tmp_path) -> None:
    collector = AdsbCollector(TimedProvider([1000.0, 1010.0]), str(tmp_path / "adsb"))
    collector.poll_once()
    collector.poll_once()
    path = collector.path_for(1000.0)
    rows, info = adsb_reports(path)
    # two polls 10 s apart with the same report age = two reports per aircraft
    assert len(rows) == 4 and info["snapshots"] == 2
    assert all(r["sim_time"] is None and r["t_report_epoch"] is not None for r in rows)
    assert all(r["military"] is False for r in rows)

    out = tmp_path / "dataset"
    assert export_dataset.main([str(tmp_path / "adsb"), "--out-dir", str(out), "--format", "jsonl"]) == 0
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    entry = next(iter(manifest.values()))
    assert entry["kind"] == "adsb_collector"
    assert entry["tables"]["adsb_reports"]["rows"] == 4
