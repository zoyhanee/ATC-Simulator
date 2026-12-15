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

They still read the core's hand-off / MOA board / sortie state and the
true aircraft positions directly (truth bridge T11, docs/architecture/21
section 5).
"""

from __future__ import annotations

from bus import v1
from knowledge.aircraft import Aircraft
from knowledge.geodesy import distance_nm, initial_bearing_deg
from knowledge.nav_mode import NavMode
from navigation.holding import HoldingPattern
from operations.sortie import SortieStatus

K = v1.CoordinationKind


class SimulatedPositions:
    def __init__(self, operations):
        self.ops = operations
        # last vector reported per transit flight: (position, altitude)
        self._vectors: dict[str, tuple] = {}
        # scripted reports already sent: delays (index in operations.delays), overruns (callsign)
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
        ops = self.ops
        sortie = ops.sortie_for(aircraft.id)
        if sortie is None:
            return (False, "unknown sortie")
        if sortie.assigned_moa != moa.identifier:
            return (False, "not assigned to this MOA")
        if not ops.board.can_enter(moa.identifier, sortie.callsign):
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
        sortie = ops.sortie_for(aircraft.id)
        if position.startswith("APP-"):
            base = ops.airspace.bases.get(position[4:])
            if base is None:
                return False
            return distance_nm(aircraft.state.location, base.location) <= ops.config.approach_accept_radius_nm
        if position in ops.airspace.wao_positions:
            return sector_margin_nm(ops.airspace, aircraft.state.location, position) <= margin_nm
        return sortie is not None

    # ------------------------------------------------------------------
    # Weapons controllers / area positions
    # ------------------------------------------------------------------

    def weapons_controllers(self, world) -> None:
        """A weapons controller takes a sortie offered to it at the MOA entry and starts the mission."""
        ops = self.ops
        for aircraft in list(world.aircraft()):
            target = ops.handoff.offered_to(aircraft.id)
            if target is None:
                continue
            moa = ops.moa_for_controller(target)
            if moa is None:
                continue
            offered_at = ops.handoff.offered_at(aircraft.id) or ops.now
            if ops.now - offered_at < ops.config.weapons_controller_accept_delay_s:
                continue
            ok, _reason = self.weapons_controller_can_accept(aircraft, moa)
            if not ok:
                continue

            sortie = ops.sortie_for(aircraft.id)
            release = ops.now + sortie.mission_duration_s
            ops.coordination.send(world, K.CO_HANDOFF_ACCEPT, from_position=target, callsign=sortie.callsign)
            ops.coordination.send(world, K.CO_MISSION_STARTED, from_position=target, callsign=sortie.callsign,
                                  moa_id=moa.identifier, value=release)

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
        for index, delay in enumerate(ops.delays):
            if index in self.delays_reported or ops.now < delay.report_time:
                continue
            self.delays_reported.add(index)
            status = ops.board.status(delay.moa_id)
            if status.occupant is None:
                continue
            moa = ops.airspace.moas[delay.moa_id]
            ops.coordination.send(world, K.CO_MOA_DELAY, from_position=moa.controller_position,
                                  moa_id=delay.moa_id, callsign=status.occupant,
                                  value=delay.new_release_time, value2=status.expected_release_time)

    def report_overruns(self, world) -> None:
        """Mission extensions of the day plan, reported overrun_notice_s before the planned release."""
        ops = self.ops
        for sortie in ops.sorties.values():
            if sortie.overrun_s <= 0.0 or sortie.callsign in self.overruns_reported:
                continue
            if sortie.status is not SortieStatus.WEAPONS_CONTROL:
                continue
            release = sortie.occupant_release_time
            if release is None or ops.now < release - sortie.overrun_notice_s:
                continue
            status = ops.board.status(sortie.assigned_moa)
            if status.occupant != sortie.callsign:
                continue
            self.overruns_reported.add(sortie.callsign)
            moa = ops.airspace.moas[sortie.assigned_moa]
            ops.coordination.send(world, K.CO_MOA_DELAY, from_position=moa.controller_position,
                                  moa_id=moa.identifier, callsign=sortie.callsign,
                                  value=release + sortie.overrun_s, value2=release)

    def complete_missions(self, world) -> None:
        """At the expected release time the weapons controller ends the mission (the sortie leaves)."""
        ops = self.ops
        for moa_id in ops.board.moa_ids():
            status = ops.board.status(moa_id)
            if status.occupant is None:
                continue
            if status.expected_release_time is None:
                continue
            if ops.now < status.expected_release_time:
                continue

            moa = ops.airspace.moas[moa_id]
            sortie = ops.sorties.get(status.occupant)
            ops.coordination.send(world, K.CO_MISSION_COMPLETED, from_position=moa.controller_position,
                                  moa_id=moa_id, callsign=status.occupant)
            if sortie is not None and sortie.aircraft_id is not None:
                world.remove_entity(sortie.aircraft_id)

    # ------------------------------------------------------------------
    # Other WAOs: CDCM of their own sorties
    # ------------------------------------------------------------------

    def cdcm(self, world, sortie, responsible: str, elapsed: float) -> None:
        """A simulated WAO reports the CDCM of its sortie SIM_CDCM_DELAY_S after take-off."""
        from operations.cdcm import SIM_CDCM_DELAY_S

        if elapsed < SIM_CDCM_DELAY_S:
            return
        self.ops.coordination.send(world, K.CO_IDENTITY_SET, from_position=responsible,
                                   callsign=sortie.callsign, text=sortie.cdcm_expected or "A")

    # ------------------------------------------------------------------
    # Transit flights (KT-1 VFR returns): other WAOs and approach
    # ------------------------------------------------------------------

    def transit_traffic(self, world) -> None:
        from operations.data.korea_mcrc import vfr_altitude

        ops = self.ops
        for sortie in ops.sorties.values():
            if sortie.kind != "TRANSIT" or sortie.aircraft_id is None:
                continue
            if sortie.status in (SortieStatus.SCHEDULED, SortieStatus.COMPLETE):
                continue
            aircraft = world.get_entity(sortie.aircraft_id)
            if not isinstance(aircraft, Aircraft):
                continue
            destination = ops.airspace.bases[sortie.destination_base]
            owner = ops.handoff.owner(aircraft.id)
            offered = ops.handoff.offered_to(aircraft.id)

            # simulated positions (other WAOs, approach) take their offers
            if offered is not None and offered != ops.trainee_position:
                offered_at = ops.handoff.offered_at(aircraft.id) or ops.now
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
            next_position = ops.next_position(aircraft.id)
            if offered is None and next_position is not None and self.transit_ready_for(aircraft, next_position):
                ops.coordination.send(world, K.CO_HANDOFF_OFFER, from_position=owner, to_position=next_position,
                                      callsign=sortie.callsign)
