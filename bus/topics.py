"""
Topic names and message types (interfaces/README.md, "토픽과 QoS").
"""

from bus._contract import v1

SESSION = "atc_v1_session"
TIME = "atc_v1_time"
HEARTBEAT = "atc_v1_heartbeat"
SENSOR_STATUS = "atc_v1_sensor_status"
PLOTS = "atc_v1_plots"
ADSB = "atc_v1_adsb"
DAY_PLAN = "atc_v1_day_plan"
COORDINATION = "atc_v1_coordination"
# a flight plan filed during the session (phase 0-6c3c3b): simulator -> core, with its place in the tick;
# the plan also stands on DAY_PLAN for the consoles
FLIGHT_PLAN_FILED = "atc_v1_flight_plan_filed"
SYSTEM_TRACKS = "atc_v1_system_tracks"
FLIGHT_STRIPS = "atc_v1_flight_strips"
FLIGHT_ENDED = "atc_v1_flight_ended"
MOA_BOARD = "atc_v1_moa_board"
AERODROMES = "atc_v1_aerodromes"
STCA = "atc_v1_stca"
EVENTS = "atc_v1_events"
# the simulator's events, not numbered yet (phase 0-6c3b2): the core numbers them and publishes them on EVENTS
SIM_EVENTS = "atc_v1_sim_events"
COMMAND_STATE = "atc_v1_command_state"
CONTROL_INPUT = "atc_v1_control_input"
CONTROL_RESULT = "atc_v1_control_result"
CLEARANCE = "atc_v1_clearance"
# how the aircraft follow the clearances (phase 0-6c3c1): simulator -> core, with its place in the tick
COMMAND_PROGRESS = "atc_v1_command_progress"
# the core's state as the simulator reads it (phase 0-6c3c2): core -> simulator, at each hand-off of the tick
CORE_STATE = "atc_v1_core_state"
# the instructor's AI on/off for the agents inside the core (phase 0-6c5y): simulator -> core, between ticks
AI_SETTING = "atc_v1_ai_setting"
# the last reason of the agents inside the core per flight (phase 0-6c5z): core -> simulator, for the instructor
AI_NOTES = "atc_v1_ai_notes"
# the simulator side (phase 0-4d2): training control and the instructor's screen, not in operation
SIM_CONTROL = "atc_v1_sim_control"
SIM_STATUS = "atc_v1_sim_status"
SIM_SETUP = "atc_v1_sim_setup"
INSTRUCTOR = "atc_v1_instructor"

TYPES: dict[str, type] = {
    SESSION: v1.SessionInfo,
    TIME: v1.TimeSync,
    HEARTBEAT: v1.Heartbeat,
    SENSOR_STATUS: v1.SensorStatus,
    PLOTS: v1.PlotBatch,
    ADSB: v1.AdsbBatch,
    DAY_PLAN: v1.PlannedFlight,
    FLIGHT_PLAN_FILED: v1.PlannedFlight,
    COORDINATION: v1.Coordination,
    SYSTEM_TRACKS: v1.SystemTrackBatch,
    FLIGHT_STRIPS: v1.FlightStrip,
    FLIGHT_ENDED: v1.FlightEnded,
    MOA_BOARD: v1.MoaState,
    AERODROMES: v1.AerodromeState,
    STCA: v1.StcaAlert,
    EVENTS: v1.Event,
    SIM_EVENTS: v1.Event,
    COMMAND_STATE: v1.CommandState,
    CONTROL_INPUT: v1.ControlInput,
    CONTROL_RESULT: v1.ControlResult,
    CLEARANCE: v1.ClearanceIssued,
    COMMAND_PROGRESS: v1.CommandProgress,
    CORE_STATE: v1.CoreSnapshot,
    AI_SETTING: v1.AiSetting,
    AI_NOTES: v1.AiNotes,
    SIM_CONTROL: v1.SimControl,
    SIM_STATUS: v1.SimStatus,
    SIM_SETUP: v1.SimSetup,
    INSTRUCTOR: v1.InstructorPicture,
}

# Topics with a key (DDS KEEP_LAST per instance, bus.dds.QOS_TABLE): a reader keeps
# the last sample of each key, so their messages cannot be counted for the lockstep
# (bus.counting, bus.lockstep), except `ANNOUNCED` (below).
KEYED: frozenset[str] = frozenset({
    SESSION, HEARTBEAT, SENSOR_STATUS, DAY_PLAN, FLIGHT_STRIPS, FLIGHT_ENDED, MOA_BOARD, AERODROMES, STCA,
    COMMAND_STATE, SIM_STATUS, SIM_SETUP,
})

# Session-scoped topics a reader created later still gets (DDS
# TRANSIENT_LOCAL, KEEP_LAST 1 per key; bus.dds.QOS_TABLE): the key of an
# instance. The in-process bus keeps the last sample of each instance of
# these, so a console started after the session sees it (phase 0-4).
LATCHED: dict = {
    SESSION: lambda message: message.session_id,
    SENSOR_STATUS: lambda message: (message.sac, message.sic),
    DAY_PLAN: lambda message: message.callsign,
    AERODROMES: lambda message: message.base_id,
    FLIGHT_ENDED: lambda message: message.callsign,
    # the flight strips, MOA board and STCA alerts too (0-5a): a writer sends an instance only when it
    # changes, so a reader that joins later (an agent beside a console) gets the rest so
    FLIGHT_STRIPS: lambda message: message.callsign,
    MOA_BOARD: lambda message: message.moa_id,
    STCA: lambda message: message.pair_id,
    SIM_STATUS: lambda message: message.host,
    SIM_SETUP: lambda message: message.host,
    INSTRUCTOR: lambda message: "",       # the last one, as DDS TRANSIENT_LOCAL KEEP_LAST 1
}

# the simulator control channel (0-4d2) outlives the sessions on a bus: a session's end
# (bus.clear) does not drop its undelivered requests and outcomes
SIM_CHANNEL = frozenset({SIM_CONTROL, SIM_STATUS, SIM_SETUP, INSTRUCTOR})

# what a simulator in a process of its own (python -m sim, 0-4d3) publishes also while no console
# reads it, so that DDS TRANSIENT_LOCAL keeps the last for a console that joins later, even one
# that joins a paused simulator (bus.dds.DdsBus.retain; otherwise writers skip what nobody reads)
RETAINED = frozenset({SYSTEM_TRACKS, FLIGHT_STRIPS, MOA_BOARD, EVENTS})

# the counted topics the simulator sends the core (its operations steps' messages, radar plots, live
# ADS-B, flight progress, the instructor's AI setting): a core that takes the simulator's markers reads
# them through a gate that hands out only what the markers counted (bus.gate, phase 0-6c5s; 0-6c5y)
FROM_SIMULATOR = frozenset({PLOTS, ADSB, COORDINATION, FLIGHT_PLAN_FILED, SIM_EVENTS, COMMAND_PROGRESS,
                            AI_SETTING})

# the counted topics the core sends the simulator (clearances, its state, its numbered events, its agents'
# notes): a simulator that takes the core's markers reads them through a gate the same way (runtime.sim_side,
# phase 0-6c5v; 0-6c5z)
FROM_CORE = frozenset({CLEARANCE, CORE_STATE, EVENTS, AI_NOTES})

# keyed topics whose writes the writer's next marker announces all the same (phase 0-6c5w; bus.counting): the
# receiver waits until a new sample came. KEEP_LAST 1 per key may merge two writes into one, so a count says
# "at least one". The session (SessionInfo) a core opens on the marker that closes it, which on DDS between
# two processes may come before the session (DDS keeps the order within one topic only)
ANNOUNCED = frozenset({SESSION})
