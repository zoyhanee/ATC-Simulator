"""
The Mac App Store build script (tools.macos.appstore), checked without a Mac: what it signs and in
which order, the entitlements it signs the app with, and the commands of a whole build.
"""

import plistlib
import tomllib
from pathlib import Path

from tools.macos import appstore

MACHO_64 = bytes.fromhex("cffaedfe") + b"\0" * 12
FAT = bytes.fromhex("cafebabe") + b"\0" * 12


def write(path: Path, data: bytes) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def test_the_project_is_read_from_pyproject() -> None:
    proj = appstore.project()
    assert proj.bundle_id == "io.github.zoyhanee.atcsimulator"
    assert proj.formal_name == "ATC Simulator"
    assert proj.app_path.name == "ATC Simulator.app"
    from atcsimulator import __version__

    assert proj.version == __version__          # the app shows the version it is built as


def test_code_is_signed_inside_out(tmp_path) -> None:
    app = tmp_path / "ATC Simulator.app"
    main = write(app / "Contents" / "MacOS" / "ATC Simulator", MACHO_64)
    framework = app / "Contents" / "Frameworks" / "Python.framework"
    python = write(framework / "Versions" / "3.12" / "Python", FAT)
    module = write(app / "Contents" / "Resources" / "app_packages" / "pygame" / "base.cpython-312-darwin.so", FAT)
    lib = write(app / "Contents" / "Resources" / "app_packages" / "cyclonedds" / ".dylibs" / "libddsc.dylib", MACHO_64)
    write(app / "Contents" / "Resources" / "app" / "ui" / "app.py", b"import pygame\n")
    order = appstore.signing_order(app)
    assert main not in order                                # signed with the app
    assert order[-1] == app and order[-2] == framework
    assert set(order[:-2]) == {python, module, lib}
    assert order.index(lib) < order.index(module)           # deeper first
    assert all(appstore.is_macho(p) for p in order[:-2])


def test_store_entitlements_name_the_team_and_the_app(tmp_path) -> None:
    path = appstore.entitlements_for("ABCDE12345", "io.github.zoyhanee.atcsimulator", tmp_path / "e.plist")
    entitlements = plistlib.loads(path.read_bytes())
    assert entitlements["com.apple.security.app-sandbox"] is True
    assert entitlements["com.apple.application-identifier"] == "ABCDE12345.io.github.zoyhanee.atcsimulator"
    assert entitlements["com.apple.developer.team-identifier"] == "ABCDE12345"
    assert set(appstore.REQUIRED_ENTITLEMENTS) <= set(entitlements)
    local = plistlib.loads((appstore.HERE / "Sandbox-local.entitlements").read_bytes())
    assert {k: v for k, v in entitlements.items() if k in local} == local
    plistlib.loads((appstore.HERE / "PrivacyInfo.xcprivacy").read_bytes())       # a valid plist


def test_a_whole_build_stops_at_the_package(capsys) -> None:
    code = appstore.main(["--dry-run", "build", "--team-id", "T1", "--app-identity", "Apple Distribution: X (T1)",
                          "--installer-identity", "3rd Party Mac Developer Installer: X (T1)",
                          "--profile", "/profiles/store.provisionprofile"])
    assert code == 0
    commands = [line[2:].split()[0] for line in capsys.readouterr().out.splitlines() if line.startswith("$ ")]
    assert commands[0] == "briefcase"
    assert commands[-1] == "productbuild"
    assert "codesign" in commands
    assert not {"xcrun", "altool", "notarytool"} & set(commands)      # nothing is uploaded


def appstore_config() -> dict:
    with open(appstore.ROOT / "pyproject.toml", "rb") as handle:
        return tomllib.load(handle)["tool"]["briefcase"]["app"]["atcsimulator"]


def test_local_data_is_cleaned_out(tmp_path) -> None:
    """Real radar sites and the raw eAIP bundle in a developer's tree do not go into the app."""

    code = tmp_path / "ATC Simulator.app" / "Contents" / "Resources" / "app"
    (code / "operations" / "data" / "source").mkdir(parents=True)
    (code / "operations" / "data" / "radar_sites.local.json").write_text("{}")
    (code / "operations" / "data" / "radar_sites.json").write_text("{}")
    (code / "ui" / "test").mkdir(parents=True)
    found = {p.relative_to(code).as_posix() for p in appstore.unshipped(tmp_path / "ATC Simulator.app")}
    assert found == {"operations/data/source", "operations/data/radar_sites.local.json", "ui/test"}
    globs = appstore_config()["cleanup_paths"]
    assert any(g.endswith("**/*.local.json") for g in globs)
    assert any(g.endswith("operations/data/source") for g in globs)


def test_nested_executables_are_found_and_signed_with_inherit(tmp_path) -> None:
    app = tmp_path / "ATC Simulator.app"
    write(app / "Contents" / "MacOS" / "ATC Simulator", MACHO_64[:12] + (2).to_bytes(4, "little"))
    tool = write(app / "Contents" / "Frameworks" / "Python.framework" / "Versions" / "3.12" / "bin" / "python3.12",
                 bytes.fromhex("cffaedfe") + b"\0" * 8 + (2).to_bytes(4, "little"))
    # a universal executable: fat header, one arch whose slice (at 64) is an executable
    fat = bytearray(bytes.fromhex("cafebabe") + (1).to_bytes(4, "big") + b"\0" * 8 + (64).to_bytes(4, "big"))
    fat += b"\0" * (64 - len(fat)) + bytes.fromhex("cffaedfe") + b"\0" * 8 + (2).to_bytes(4, "little")
    helper = write(app / "Contents" / "Resources" / "app_packages" / "x" / "helper", bytes(fat))
    write(app / "Contents" / "Resources" / "app_packages" / "x" / "mod.so",
          bytes.fromhex("cffaedfe") + b"\0" * 8 + (8).to_bytes(4, "little"))           # MH_BUNDLE
    assert set(appstore.nested_executables(app)) == {tool, helper}

    proj = appstore.Project(bundle_id="b.c", version="1", formal_name="ATC Simulator")
    run = appstore.Runner(dry_run=True)
    from unittest import mock

    with mock.patch.object(appstore.Project, "app_path", new=app):
        appstore.sign(run, proj, "ID", tmp_path / "app.entitlements")
    by_target = {Path(c[-1]): c for c in run.commands}
    inherit = str(appstore.HERE / "Inherit.entitlements")
    assert inherit in by_target[tool] and inherit in by_target[helper]
    assert inherit not in by_target[app / "Contents" / "Resources" / "app_packages" / "x" / "mod.so"]
    assert str(tmp_path / "app.entitlements") in by_target[app]
    inherited = plistlib.loads(Path(inherit).read_bytes())
    assert inherited == {"com.apple.security.app-sandbox": True, "com.apple.security.inherit": True}


def test_a_single_architecture_library_is_a_problem_only_where_a_slice_links_it(tmp_path) -> None:
    """pygame 2.6.1: libmodplug is arm64-only, and only the arm64 SDL2_mixer links it (Mac check, 2026-12-24)."""

    app = tmp_path / "ATC Simulator.app"
    main = write(app / "Contents" / "MacOS" / "ATC Simulator", FAT)
    dylibs = app / "Contents" / "Resources" / "app_packages" / "pygame" / ".dylibs"
    mixer = write(dylibs / "libSDL2_mixer-2.0.0.dylib", FAT)
    modplug = write(dylibs / "libmodplug.1.dylib", MACHO_64)
    sdl = write(dylibs / "libSDL2-2.0.0.dylib", FAT)
    archs = {main: {"arm64", "x86_64"}, mixer: {"arm64", "x86_64"}, modplug: {"arm64"}, sdl: {"arm64", "x86_64"}}
    links = {(mixer, "arm64"): {"libSDL2-2.0.0.dylib", "libmodplug.1.dylib"}, (mixer, "x86_64"): {"libSDL2-2.0.0.dylib"}}
    def linked(path, arch):
        return links.get((path, arch), set())

    assert appstore.architecture_problems(app, archs.get, linked) == []

    links[(mixer, "x86_64")] = {"libSDL2-2.0.0.dylib", "libmodplug.1.dylib"}       # an Intel slice that needs it
    problems = appstore.architecture_problems(app, archs.get, linked)
    assert problems == [("no x86_64 slice in Contents/Resources/app_packages/pygame/.dylibs/libmodplug.1.dylib, "
                         "which Contents/Resources/app_packages/pygame/.dylibs/libSDL2_mixer-2.0.0.dylib links for x86_64")]

    archs[main] = {"arm64"}                                             # the app itself must be universal
    assert any("Contents/MacOS/ATC Simulator" in p for p in appstore.architecture_problems(app, archs.get, linked))


def test_otool_output_is_read_as_library_names(tmp_path) -> None:
    class Shown:
        returncode = 0
        stdout = ("/x/libSDL2_mixer-2.0.0.dylib (architecture arm64):\n"
                  "\t@rpath/libSDL2_mixer-2.0.0.dylib (compatibility version 1.0.0, current version 1.0.0)\n"
                  "\t@loader_path/libmodplug.1.dylib (compatibility version 2.0.0, current version 2.0.0)\n"
                  "\t/usr/lib/libSystem.B.dylib (compatibility version 1.0.0, current version 1336.0.0)\n")

    def run(*command, check=True, capture=False):
        return Shown()

    names = appstore.linked_names(run, Path("/x/libSDL2_mixer-2.0.0.dylib"), "arm64")
    assert names == {"libmodplug.1.dylib", "libSystem.B.dylib"}
