"""
The operational core as a process of its own (phase 0-6c6e): python -m corehost.

The launcher only: it wires the core (runtime.core_process) with what a core
in one process gets from its coordinator (the session plan's rebuild, the live
flights' route lookup). The core's modules (core/, runtime.core_*) stay free
of the simulator side; this package is not ported to C++.
"""
