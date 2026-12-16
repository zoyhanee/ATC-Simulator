"""
Simulated counterpart positions - simulator side of the operations
boundary (phase 0-2 slice C1, docs/architecture/21_phase0_engine_split.md).

The trainee works with simulated positions: base departure control
(DEP-), weapons controllers / area positions (WC-, AREA-), and the other
WAOs and approach (APP-) on a transit flight's hand-off chain. Here they

* decide when to act (accept a hand-off, report a MOA delay, end a
  mission, offer a transit flight onward) and tell the operational core
  by Coordination messages (operations.coordination) - they never change
  the hand-off, MOA board or sortie status themselves;
* fly their own aircraft (ground truth): holding in the MOA, a transit
  flight direct to its destination, removal after landing / the mission.

They fly the simulator's own copy of the plan (sim.exercise_script,
T12, phase 0-6b3c: missions, overruns, scripted delays, transit routes),
read the core's hand-off / MOA board / sortie state through
sim.core_view.CoreView (T20, phase 0-6b3b; since 0-6c2 a copy taken at
the start of the tick, what they did themselves since then they keep on
their side) and the true aircraft positions directly (truth bridge T11,
docs/architecture/21 section 5).
"""

from __future__ import annotations

from bus import v1
from knowledge.aircraft import Aircraft
from knowledge.geodesy import distance_nm, initial_bearing_deg
from knowledge.nav_mode import NavMode
from navigation.holding import HoldingPattern
from operations.sortie import SortieStatus

K = v1.CoordinationKind


def next_in_chain(chain, owner: str | None) -> str | None:
    """The position a transit flight's owner hands it to next (its plan's chain; the first before it starts)."""
    if owner in chain:
        index = chain.index(owner)
        return chain[index + 1] if index + 1 < len(chain) else None
    return chain[0] if chain else None


class SimulatedPositions:
    def __init__(self, operations, script):
        # the simulator's operations (sim.operations.SimulatedOperations)
        self.ops = operations
        # the simulator's own copy of the plan (T12)
        self.script = script
        # the core's state, as the simulator may read it (T20)
        self.core = operations.core
        # last vector reported per transit flight: (position, altitude)
        self._vectors: dict[str, tuple] = {}
        # scripted reports already sent: delays (index in script.delays), overruns (callsign)
        self.delays_reported: set[int] = set()
        self.overruns_reported: set[str] = set()

    def _report_vector(self, world, owner: str, callsign: str, heading: float, altitude: float | None) -> None:
        """
        A simulated WAO / approach vectors a transit flight to its base:
        reported to the core when the controlling position or the level
        changes (the heading follows the bearing every tick; not reported).
        """

        key = (owner, altitude)
        if self._vectors.get(callsign) == key:
            return
        self._vectors[callsign] = key
        self.ops.traffic.report_clearance(world, owner, callsign, heading=heading, altitude=altitude,
                                          cruise_speed=True)

    # ------------------------------------------------------------------
    # When a simulated position takes an aircraft
    # ------------------------------------------------------------------

    def weapons_controller_can_accept(self, aircraft: Aircraft, moa) -> tuple[bool, str]:
        ops, core = self.ops, self.core
        callsign = core.sortie_callsign(aircraft.id)
        if callsign is None:
            return (False, "unknown sortie")
        if core.assigned_moa(callsign) != moa.identifier:
            return (False, "not assigned to this MOA")
        if not core.can_enter(moa.identifier, callsign):
            return (False, "MOA occupied")
        distance = distance_nm(aircraft.state.location, moa.entry.location)
        inside = moa.contains(aircraft.state.location)
        if distance > ops.config.weapons_controller_accept_radius_nm and not inside:
            return (False, "too far from entry point")
        if not moa.altitude_in_block(
            aircraft.state.location.altitude,
            ops.config.weapons_controller_altitude_margin_ft,
        ):
            return (False, "altitude outside MOA block")
        return (True, "")

    def transit_ready_for(self, aircraft: Aircraft, position: str, margin_nm: float = 0.0) -> bool:
        """
        Can `position` take the transit aircraft: an approach within
        30 NM of the destination, a WAO when the aircraft is in (or
        within `margin_nm` of) its sector (sector = nearest fighter
        base, see korea_mcrc.sector_of).
        """

        from operations.data.korea_mcrc import sector_margin_nm

        ops = self.ops
        if position.startswith("APP-"):
            base = ops.airspace.bases.get(position[4:])
            if base is None:
                return False
            return distance_nm(aircraft.state.location, base.location) <= ops.config.approach_accept_radius_nm
        if position in ops.airspace.wao_positions:
            return sector_margin_nm(ops.airspace, aircraft.state.location, position) <= margin_nm
        return self.core.sortie_callsign(aircraft.id) is not None

    # ------------------------------------------------------------------
    # Weapons controllers / area positions
    # ------------------------------------------------------------------

    def weapons_controllers(self, world) -> None:
        """A weapons controller takes a sortie offered to it at the MOA entry and starts the mission."""
        ops, core = self.ops, self.core
        for aircraft in list(world.aircraft()):
            target = core.offered_to(aircraft.id)
            if target is None:
                continue
            moa = ops.moa_for_controller(target)
            if moa is None:
                continue
            offered_at = core.offered_at(aircraft.id) or ops.now
            if ops.now - offered_at < ops.config.weapons_controller_accept_delay_s:
                continue
            ok, _reason = self.weapons_controller_can_accept(aircraft, moa)
            if not ok:
                continue

            sortie = self.script.sorties[core.sortie_callsign(aircraft.id)]
            release = ops.now + sortie.mission_duration_s
            ops.coordination.send(world, K.CO_HANDOFF_ACCEPT, from_position=target, callsign=sortie.callsign)
            ops.coordination.send(world, K.CO_MISSION_STARTED, from_position=target, callsign=sortie.callsign,
                                  moa_id=moa.identifier, value=release)
            core.note_moa_filled(moa.identifier, sortie.callsign, release)

            # the sortie works in the MOA
            aircraft.holding = HoldingPattern(
                fix_id=f"{moa.identifier}-C",
                fix=moa.center,
                inbound_course=initial_bearing_deg(
                    aircraft.state.location, moa.center
                ),
                leg_seconds=120.0,
            )
            aircraft.nav_mode = NavMode.HOLD
            aircraft.state.target_altitude = moa.mid_altitude_ft
            ops.traffic.report_clearance(world, target, sortie.callsign, holding_fix=aircraft.holding.fix_id,
                                         altitude=moa.mid_altitude_ft)

    def report_delays(self, world) -> None:
        """Scripted delays: the weapons controller reports the occupant will release the MOA later."""
        ops = self.ops
        for index, delay in enumerate(self.script.delays):
            if index in self.delays_reported or ops.now < delay.report_time:
                continue
            self.delays_reported.add(index)
            status = self.core.moa_status(delay.moa_id)
            if status.occupant is None:
                continue
            moa = ops.airspace.moas[delay.moa_id]
            ops.coordination.send(world, K.CO_MOA_DELAY, from_position=moa.controller_position,
                                  moa_id=delay.moa_id, callsign=status.occupant,
                                  value=delay.new_release_time, value2=status.expected_release_time)
            self.core.note_release(delay.moa_id, status.occupant, delay.new_release_time)

    def report_overruns(self, world) -> None:
        """Mission extensions of the day plan, reported overrun_notice_s before the planned release."""
        ops, core = self.ops, self.core
        for sortie in self.script.sorties.values():
            if sortie.overrun_s <= 0.0 or sortie.callsign in self.overruns_reported:
                continue
            if core.sortie_status(sortie.callsign) is not SortieStatus.WEAPONS_CONTROL:
                continue
            release = core.release_time(sortie.callsign)
            if release is None or ops.now < release - sortie.overrun_notice_s:
                continue
            moa_id = core.assigned_moa(sortie.callsign)
            status = core.moa_status(moa_id)
            if status.occupant != sortie.callsign:
                continue
            self.overruns_reported.add(sortie.callsign)
            moa = ops.airspace.moas[moa_id]
            ops.coordination.send(world, K.CO_MOA_DELAY, from_position=moa.controller_position,
                                  moa_id=moa.identifier, callsign=sortie.callsign,
                                  value=release + sortie.overrun_s, value2=release)
            core.note_release(moa_id, sortie.callsign, release + sortie.overrun_s)

    def complete_missions(self, world) -> None:
        """At the expected release time the weapons controller ends the mission (the sortie leaves)."""
        ops, core = self.ops, self.core
        for moa_id in core.moa_ids():
            status = core.moa_status(moa_id)
            if status.occupant is None:
                continue
            if status.expected_release_time is None:
                continue
            if ops.now < status.expected_release_time:
                continue

            moa = ops.airspace.moas[moa_id]
            aircraft_id = core.flight_id(status.occupant)
            ops.coordination.send(world, K.CO_MISSION_COMPLETED, from_position=moa.controller_position,
                                  moa_id=moa_id, callsign=status.occupant)
            if aircraft_id is not None:
                world.remove_entity(aircraft_id)

    # ------------------------------------------------------------------
    # Other WAOs: CDCM of their own sorties
    # ------------------------------------------------------------------

    def cdcm_of_other_waos(self, world) -> None:
        """
        The other WAOs (simulated) report the CDCM of their own sorties
        SIM_CDCM_DELAY_S after the core took them as airborne (phase 0-6c2:
        decided on the sorties in the copy of the core's state, no longer
        inside the core's step).
        """
        from operations.cdcm import SIM_CDCM_DELAY_S

        ops, core = self.ops, self.core
        for sortie in self.script.sorties.values():
            callsign = sortie.callsign
            responsible = ops.airspace.position_for_base(sortie.base_id)
            if responsible == ops.trainee_position:
                continue
            airborne, aircraft_id = core.airborne_time(callsign), core.flight_id(callsign)
            if core.cdcm_reported(callsign) is not None or airborne is None or aircraft_id is None:
                continue
            if core.sortie_status(callsign) is SortieStatus.COMPLETE or not core.flight_known(aircraft_id):
                continue
            if ops.now - airborne < SIM_CDCM_DELAY_S:
                continue
            ops.coordination.send(world, K.CO_IDENTITY_SET, from_position=responsible,
                                  callsign=callsign, text=core.cdcm_expected(callsign) or "A")

    # ------------------------------------------------------------------
    # Transit flights (KT-1 VFR returns): other WAOs and approach
    # ------------------------------------------------------------------

    def transit_traffic(self, world) -> None:
        from operations.data.korea_mcrc import vfr_altitude

        ops, core = self.ops, self.core
        for sortie in self.script.sorties.values():
            if sortie.kind != "TRANSIT":
                continue
            aircraft_id = core.flight_id(sortie.callsign)
            if aircraft_id is None:
                continue
            if core.sortie_status(sortie.callsign) in (SortieStatus.SCHEDULED, SortieStatus.COMPLETE):
                continue
            aircraft = world.get_entity(aircraft_id)
            if not isinstance(aircraft, Aircraft):
                continue
            destination = ops.airspace.bases[sortie.destination_base]
            owner = core.owner(aircraft.id)
            offered = core.offered_to(aircraft.id)

            # simulated positions (other WAOs, approach) take their offers
            if offered is not None and offered != ops.trainee_position:
                offered_at = core.offered_at(aircraft.id) or ops.now
                if (
                    ops.now - offered_at >= ops.config.weapons_controller_accept_delay_s
                    and self.transit_ready_for(aircraft, offered, margin_nm=15.0)
                ):
                    ops.coordination.send(world, K.CO_HANDOFF_ACCEPT, from_position=offered,
                                          callsign=sortie.callsign)
                    owner, offered = offered, None

            if owner is None or owner == ops.trainee_position or owner.startswith("DEP-"):
                continue
            # simulated controller: direct to the destination, VFR level
            bearing = initial_bearing_deg(aircraft.state.location, destination.location)
            distance = distance_nm(aircraft.state.location, destination.location)
            aircraft.nav_mode = NavMode.HEADING
            aircraft.navigation = None
            aircraft.holding = None
            aircraft.state.target_heading = bearing
            aircraft.state.turn_direction = None
            aircraft.state.target_mach = None
            aircraft.state.cruise_speed = True
            if owner.startswith("APP-"):
                aircraft.state.target_altitude = 3000.0
                self._report_vector(world, owner, sortie.callsign, bearing, 3000.0)
                if distance <= 5.0:
                    world.remove_entity(aircraft.id)
                    ops.coordination.send(world, K.CO_FLIGHT_TERMINATED, from_position=owner,
                                          callsign=sortie.callsign, text=f"landed {destination.icao}")
                continue
            if aircraft.state.target_altitude is None or aircraft.state.target_altitude > 10000.0:
                aircraft.state.target_altitude = vfr_altitude(bearing)
            self._report_vector(world, owner, sortie.callsign, bearing, aircraft.state.target_altitude)
            # the transit's chain (the plan's; the owner may be the one this step just accepted for)
            next_position = next_in_chain(sortie.handoff_chain, owner)
            if offered is None and next_position is not None and self.transit_ready_for(aircraft, next_position):
                ops.coordination.send(world, K.CO_HANDOFF_OFFER, from_position=owner, to_position=next_position,
                                      callsign=sortie.callsign)
