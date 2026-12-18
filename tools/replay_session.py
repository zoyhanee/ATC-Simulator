"""
Replay a recorded session log and verify it.

    python -m tools.replay_session logs/session_WAO1_....jsonl --verify
    python -m tools.replay_session logs/x.jsonl --until 1800 --out logs/x_replay.jsonl
"""

from __future__ import annotations

import argparse

from replay.replay_session import ReplaySession


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("log")
    parser.add_argument("--verify", action="store_true", help="compare with the recorded radar sweeps / checkpoints")
    parser.add_argument("--until", type=float, default=None, help="stop at this simulation time (s)")
    parser.add_argument("--out", default=None, help="record the replay to a new JSONL log")
    args = parser.parse_args()

    session = ReplaySession(args.log)
    print(f"{args.log}: scenario {session.scenario_name}, {len(session.events)} events, "
          f"{sum(len(v) for v in session.commands.values())} commands, {len(session.checkpoints)} checkpoints")
    if args.verify:
        report = session.verify()
        print(f"radar sweeps {report.radar_sweeps}, tracks {report.tracks_compared}, missing {report.missing_tracks}, "
              f"max position error {report.max_position_error_nm:.4f} NM, altitude {report.max_altitude_error_ft:.0f} ft, "
              f"observed tracks {report.seen_compared} (max error {report.max_seen_error_nm:.4f} NM), "
              f"checkpoints {report.checkpoints} (mismatches {len(report.checkpoint_mismatches)}), "
              f"commands {report.commands_replayed}, events {report.events_replayed}/{report.events_recorded}")
        print("REPLAY OK" if report.ok else "REPLAY DIFFERS")
        return
    engine = session.build_engine(recorded=bool(args.out))
    if args.out:
        from recording.session_recorder import SessionRecorder

        header = session.header
        engine.recorder = SessionRecorder(args.out, scenario=session.scenario_name, seed=header.get("seed"),
                                          position=header.get("position"), controller=f"REPLAY:{header.get('controller')}",
                                          metadata=header.get("metadata"))
    end = args.until if args.until is not None else float("inf")
    while not engine.is_finished() and engine.time < end:
        session.step()
    if engine.recorder is not None:
        engine.recorder.close(engine.result())
    print(f"replayed to t={engine.time:.0f}s, {session.commands_replayed} commands, result: {engine.result().reason}")


if __name__ == "__main__":
    main()
