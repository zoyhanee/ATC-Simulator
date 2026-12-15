"""
The AI WAO as a client of the core's bus (phase 0-5,
docs/architecture/21_phase0_engine_split.md section 15).

Like the console, the agent sees only the contract: the system tracks,
flight strips, MOA board and STCA alerts (`console.picture`), and the
static data both sides build from the data files (`console.statics`).
It answers with ControlInput messages that name flights by callsign.
"""
