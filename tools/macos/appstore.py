"""
Mac App Store build of the desktop app (docs/distribution/macos_app_store.md). Runs on a Mac.

    python -m tools.macos.appstore check-sandbox          # no Apple account: ad-hoc signed, sandboxed, launched once
    python -m tools.macos.appstore build \\
        --team-id ABCDE12345 \\
        --app-identity "Apple Distribution: NAME (ABCDE12345)" \\
        --installer-identity "3rd Party Mac Developer Installer: NAME (ABCDE12345)" \\
        --profile ~/Downloads/ATC_Simulator_App_Store.provisionprofile
                                                           # dist/ATC-Simulator-<version>.pkg, ready to upload
    python -m tools.macos.appstore verify                  # what App Store Connect checks first, on the built app
    ... --dry-run                                          # print the commands instead of running them

The app bundle itself is Briefcase's (pyproject.toml: briefcase create / update / build macOS app). This
script adds what the App Store needs and Briefcase does not do: the privacy manifest, the provisioning
profile, the App Store entitlements (application and team identifiers), signing every piece of code
inside out with the distribution identity, and the installer package (productbuild --component).

Uploading the package (Transporter or App Store Connect) and everything in App Store Connect is the
account holder's to do; this script stops at the package.
"""

from __future__ import annotations

import argparse
import plistlib
import shlex
import subprocess
import sys
import tempfile
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
APP_KEY = "atcsimulator"

MACHO_MAGICS = {
    bytes.fromhex("feedface"), bytes.fromhex("cefaedfe"),       # 32-bit
    bytes.fromhex("feedfacf"), bytes.fromhex("cffaedfe"),       # 64-bit
    bytes.fromhex("cafebabe"), bytes.fromhex("bebafeca"),       # universal (fat)
}

# Info.plist keys App Store Connect or the review looks for
REQUIRED_INFO = ("CFBundleIdentifier", "CFBundleShortVersionString", "CFBundleVersion", "LSMinimumSystemVersion",
                 "LSApplicationCategoryType", "ITSAppUsesNonExemptEncryption", "CFBundleIconFile")
REQUIRED_ENTITLEMENTS = ("com.apple.security.app-sandbox", "com.apple.application-identifier",
                         "com.apple.developer.team-identifier")


@dataclass
class Project:
    bundle_id: str
    version: str
    formal_name: str

    @property
    def app_path(self) -> Path:
        return ROOT / "build" / APP_KEY / "macos" / "app" / f"{self.formal_name}.app"

    @property
    def pkg_path(self) -> Path:
        return ROOT / "dist" / f"{self.formal_name.replace(' ', '-')}-{self.version}.pkg"


def project() -> Project:
    with open(ROOT / "pyproject.toml", "rb") as handle:
        data = tomllib.load(handle)
    briefcase = data["tool"]["briefcase"]
    app = briefcase["app"][APP_KEY]
    version = app.get("version") or briefcase.get("version") or data["project"]["version"]
    return Project(bundle_id=f"{briefcase['bundle']}.{APP_KEY}", version=version, formal_name=app["formal_name"])


@dataclass
class Runner:
    dry_run: bool = False
    commands: list[list[str]] = field(default_factory=list)

    def __call__(self, *command, check: bool = True, capture: bool = False) -> subprocess.CompletedProcess | None:
        command = [str(c) for c in command]
        self.commands.append(command)
        print("$ " + shlex.join(command), flush=True)
        if self.dry_run:
            return None
        return subprocess.run(command, check=check, cwd=ROOT, text=True, capture_output=capture)


MH_EXECUTE = 2
FAT_MAGICS = {bytes.fromhex("cafebabe"), bytes.fromhex("bebafeca")}


def is_macho(path: Path) -> bool:
    try:
        with open(path, "rb") as handle:
            return handle.read(4) in MACHO_MAGICS
    except OSError:
        return False


def macho_filetype(path: Path) -> int | None:
    """The Mach-O file type (MH_EXECUTE, MH_DYLIB, MH_BUNDLE ...); a universal file's first slice's."""
    try:
        with open(path, "rb") as handle:
            head = handle.read(32)
            if head[:4] in FAT_MAGICS:
                order = "big" if head[:4] == bytes.fromhex("cafebabe") else "little"
                handle.seek(int.from_bytes(head[16:20], order))        # the first fat_arch's offset
                head = handle.read(32)
    except OSError:
        return None
    if head[:4] in (bytes.fromhex("feedface"), bytes.fromhex("feedfacf")):
        return int.from_bytes(head[12:16], "big")
    if head[:4] in (bytes.fromhex("cefaedfe"), bytes.fromhex("cffaedfe")):
        return int.from_bytes(head[12:16], "little")
    return None


def nested_executables(app: Path) -> list[Path]:
    """Executables inside the app besides its main one: each has to be sandboxed (inheriting the app's)."""
    return [p for p in signing_order(app) if p.is_file() and macho_filetype(p) == MH_EXECUTE]


def signing_order(app: Path) -> list[Path]:
    """
    What to sign, inside out: every Mach-O file (deepest first), then every framework, then the app.
    The app's main executable is signed with the app.
    """

    main = app / "Contents" / "MacOS"
    files = [p for p in app.rglob("*") if p.is_file() and not p.is_symlink() and is_macho(p) and p.parent != main]
    frameworks = [p for p in app.rglob("*.framework") if p.is_dir() and not p.is_symlink()]
    by_depth = lambda p: (-len(p.relative_to(app).parts), str(p))
    return sorted(files, key=by_depth) + sorted(frameworks, key=by_depth) + [app]


def unshipped(app: Path) -> list[Path]:
    """What the bundle must not hold: tests, and data kept out of the public sources (real radar sites, raw eAIP)."""
    code = app / "Contents" / "Resources" / "app"
    return sorted([*code.glob("*/test"), *code.glob("*/*/test"), *code.rglob("*.local.json"),
                   *code.glob("operations/data/source")])


def entitlements_for(team_id: str, bundle_id: str, out: Path) -> Path:
    text = (HERE / "AppStore.entitlements.in").read_text(encoding="utf-8")
    out.write_text(text.replace("@TEAM_ID@", team_id).replace("@BUNDLE_ID@", bundle_id), encoding="utf-8")
    return out


def bundle(run: Runner, proj: Project) -> None:
    """The app bundle, Briefcase's: made the first time, its code and requirements renewed after that."""
    if proj.app_path.exists():
        run("briefcase", "update", "macOS", "app", "--update-requirements", "--update-resources", "--no-input")
    else:
        run("briefcase", "create", "macOS", "app", "--no-input")
    run("briefcase", "build", "macOS", "app", "--no-input")


def add_store_files(run: Runner, proj: Project, profile: Path | None) -> None:
    resources = proj.app_path / "Contents" / "Resources"
    run("cp", HERE / "PrivacyInfo.xcprivacy", resources / "PrivacyInfo.xcprivacy")
    if profile is not None:
        run("cp", profile, proj.app_path / "Contents" / "embedded.provisionprofile")
    run("xattr", "-cr", proj.app_path)      # Finder information and resource forks break a signature


def sign(run: Runner, proj: Project, identity: str, entitlements: Path) -> None:
    targets = signing_order(proj.app_path) if proj.app_path.exists() else [proj.app_path]
    executables = set(nested_executables(proj.app_path)) if proj.app_path.exists() else set()
    for target in targets:
        command = ["codesign", "--force", "--sign", identity, "--options", "runtime"]
        if target == proj.app_path:
            command += ["--entitlements", entitlements]
        elif target in executables:
            command += ["--entitlements", HERE / "Inherit.entitlements"]
        run(*command, target)


def package(run: Runner, proj: Project, installer_identity: str) -> Path:
    if not run.dry_run:
        proj.pkg_path.parent.mkdir(parents=True, exist_ok=True)
    run("productbuild", "--component", proj.app_path, "/Applications", "--sign", installer_identity, proj.pkg_path)
    return proj.pkg_path


def verify(run: Runner, proj: Project, store: bool = True) -> list[str]:
    """Problems App Store Connect would refuse the build for (empty: none found)."""

    problems: list[str] = []
    checked = run("codesign", "--verify", "--deep", "--strict", "--verbose=2", proj.app_path, check=False)
    if run.dry_run:
        return problems
    if not (proj.app_path / "Contents" / "Info.plist").exists():
        return [f"no app at {proj.app_path}"]
    if checked.returncode != 0:
        problems.append("codesign --verify failed (its output is above)")
    info = plistlib.loads((proj.app_path / "Contents" / "Info.plist").read_bytes())
    problems += [f"Info.plist has no {key}" for key in REQUIRED_INFO if key not in info]
    if info.get("CFBundleIdentifier") != proj.bundle_id:
        problems.append(f"bundle id {info.get('CFBundleIdentifier')} is not {proj.bundle_id}")
    shown = run("codesign", "-d", "--entitlements", "-", "--xml", proj.app_path, check=False, capture=True)
    entitlements = plistlib.loads(shown.stdout.encode()) if shown.stdout.strip() else {}
    wanted = REQUIRED_ENTITLEMENTS if store else REQUIRED_ENTITLEMENTS[:1]
    problems += [f"not signed with {key}" for key in wanted if key not in entitlements]
    if not (proj.app_path / "Contents" / "Resources" / "PrivacyInfo.xcprivacy").exists():
        problems.append("no privacy manifest (Contents/Resources/PrivacyInfo.xcprivacy)")
    if store and not (proj.app_path / "Contents" / "embedded.provisionprofile").exists():
        problems.append("no provisioning profile (Contents/embedded.provisionprofile)")
    problems += [f"not to be shipped: {p.relative_to(proj.app_path)}" for p in unshipped(proj.app_path)]
    for path in nested_executables(proj.app_path):
        shown = run("codesign", "-d", "--entitlements", "-", "--xml", path, check=False, capture=True)
        found = plistlib.loads(shown.stdout.encode()) if shown.stdout.strip() else {}
        if not (found.get("com.apple.security.app-sandbox") and found.get("com.apple.security.inherit")):
            problems.append(f"executable not sandboxed (inherit): {path.relative_to(proj.app_path)}")
    problems += architecture_problems(proj.app_path, lambda path: lipo_archs(run, path),
                                      lambda path, arch: linked_names(run, path, arch))
    return problems


def lipo_archs(run: Runner, path: Path) -> set[str]:
    shown = run("lipo", "-archs", path, check=False, capture=True)
    return set(shown.stdout.split()) if shown.returncode == 0 else set()


def linked_names(run: Runner, path: Path, arch: str) -> set[str]:
    """File names of the libraries `path`'s `arch` slice links (otool -L), its own install name left out."""
    shown = run("otool", "-arch", arch, "-L", path, check=False, capture=True)
    names = [line.strip().split(" (")[0] for line in shown.stdout.splitlines()[1:] if line.startswith(("\t", " "))]
    return {Path(name).name for name in names if Path(name).name != path.name}


def architecture_problems(app: Path, archs_of, linked_by) -> list[str]:
    """
    Code that a slice of the app would load but cannot. Every Mach-O should hold both slices; one that
    holds only some is a problem only if a slice of a missing architecture links it. Some wheels ship
    a library for one architecture alone: pygame 2.6.1's arm64 SDL2_mixer links libmodplug, its
    x86_64 SDL2_mixer does not (it only tries to open it at run time, and plays no MOD files without
    it), so its wheel for Intel has no libmodplug and Briefcase's universal merge keeps the arm64 file.
    """

    wanted = {"arm64", "x86_64"}
    main = app / "Contents" / "MacOS"
    code = [p for p in signing_order(app)[:-1] if p.is_file()] + [p for p in main.glob("*") if is_macho(p)]
    archs = {path: archs_of(path) for path in code}
    problems = []
    for path, found in archs.items():
        if not found:
            problems.append(f"no architecture read (lipo -archs): {path.relative_to(app)}")
            continue
        for arch in sorted(wanted - found):
            users = [user for user, user_archs in archs.items()
                     if user != path and arch in user_archs and path.name in linked_by(user, arch)]
            if users or path.parent == main:
                by = ", ".join(str(u.relative_to(app)) for u in users) or "the app itself"
                problems.append(f"no {arch} slice in {path.relative_to(app)}, which {by} links for {arch}")
    return problems


def container_data(proj: Project) -> Path:
    return (Path.home() / "Library" / "Containers" / proj.bundle_id / "Data" / "Library" / "Application Support"
            / proj.formal_name)


def check_sandbox(run: Runner, proj: Project) -> list[str]:
    """
    Ad hoc signed with the App Sandbox (no Apple account needed), launched once with a headless
    screenshot: the app must start, run and write its session log inside its container.
    """

    bundle(run, proj)
    add_store_files(run, proj, profile=None)
    sign(run, proj, "-", HERE / "Sandbox-local.entitlements")
    problems = verify(run, proj, store=False)
    executable = proj.app_path / "Contents" / "MacOS" / proj.formal_name
    launched = run(executable, "--screenshot", "sandbox_check.png", "--sim-seconds", "10", "--scenario",
                   "DRILL-CONFLICT", check=False)
    if run.dry_run:
        return problems
    if launched.returncode != 0:
        problems.append(f"the sandboxed app exited with {launched.returncode} "
                        f"(crash reports: {container_data(proj) / 'crashes'})")
    data = container_data(proj)
    if not (data / "sandbox_check.png").exists():
        problems.append(f"no screenshot in the container ({data})")
    if not list((data / "sessions").glob("session_DRILL-CONFLICT_*.jsonl")):
        problems.append(f"no session log in the container ({data / 'sessions'})")
    return problems


def report(problems: list[str]) -> int:
    for problem in problems:
        print(f"PROBLEM: {problem}", file=sys.stderr)
    print("OK" if not problems else f"{len(problems)} problem(s)")
    return 1 if problems else 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m tools.macos.appstore", description=__doc__.split("\n\n")[0])
    parser.add_argument("--dry-run", action="store_true", help="print the commands instead of running them")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("check-sandbox", help="ad hoc signed sandboxed app, launched once (no Apple account)")
    build = sub.add_parser("build", help="the signed app and the installer package for App Store Connect")
    build.add_argument("--team-id", required=True)
    build.add_argument("--app-identity", required=True, help='"Apple Distribution: NAME (TEAM_ID)"')
    build.add_argument("--installer-identity", required=True, help='"3rd Party Mac Developer Installer: NAME (TEAM_ID)"')
    build.add_argument("--profile", required=True, type=Path, help="the Mac App Store provisioning profile")
    sub.add_parser("verify", help="check the signed app")
    args = parser.parse_args(argv)

    if sys.platform != "darwin" and not args.dry_run:
        parser.error("the app is built and signed on a Mac (or use --dry-run)")
    run = Runner(dry_run=args.dry_run)
    proj = project()
    if args.command == "check-sandbox":
        return report(check_sandbox(run, proj))
    if args.command == "verify":
        return report(verify(run, proj))
    if not args.dry_run and not args.profile.is_file():
        parser.error(f"{args.profile}: no such provisioning profile")
    bundle(run, proj)
    add_store_files(run, proj, args.profile)
    with tempfile.TemporaryDirectory() as folder:
        entitlements = entitlements_for(args.team_id, proj.bundle_id, Path(folder) / "AppStore.entitlements")
        sign(run, proj, args.app_identity, entitlements)
        problems = verify(run, proj)
        if problems:
            return report(problems)
        pkg = package(run, proj, args.installer_identity)
    print(f"\n{pkg}\nNext (the account holder's): upload it with Transporter, then finish the listing in App Store Connect.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
