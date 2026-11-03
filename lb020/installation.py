"""Configure detected Pi OS, desktop rotation and a least-privilege HAT service."""
import argparse
import copy
import importlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys

from . import __version__, COMMAND, SERVICE, LEGACY_SERVICE
from . import desktop_setup as desktop
from . import display_setup as display
from .board import load_board, load_specs
from .gpio import GPIOBackend
from .managed_files import FileTransaction, digest, matches, restore, snapshot
from .platform_info import command, detect
from .runtime import Settings

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SPI_HZ = 24000000


def run(argv, **kwargs):
    print("+ " + " ".join(map(str, argv)), flush=True)
    return subprocess.run(list(map(str, argv)), check=True, **kwargs)


class Installer:
    def __init__(self, host, user, user_config, root=Path("/"), source=ROOT):
        self.host, self.user, self.user_config = host, user, Path(user_config)
        self.root, self.source = Path(root), Path(source)
        self.state_path = self.at("/var/lib/lb020-install/state.json")
        self.deployed = self.at("/opt/lb020")
        boot = Path(host.boot_dir)
        self.display_target = display.Target(boot / "config.txt", self.at("/lib/firmware/lb020-st7789p3.bin"),
            boot / "config.txt.lb020-before", boot / "lb020-drm-state.json",
            self.at("/etc/initramfs-tools/hooks/lb020-panel"))
        self.boot_image = boot / host.initramfs_name

    def at(self, absolute):
        return self.root / absolute.lstrip("/")

    def allowed_file(self, path):
        # Only the deployment tree and this explicit system-file list may be
        # restored/deleted from an install manifest.
        ancestor = path.parent
        while ancestor != self.root and ancestor != ancestor.parent:
            if ancestor.is_symlink():
                return False
            ancestor = ancestor.parent
        if path.is_relative_to(self.deployed) and path != self.deployed:
            return not any(part == ".." for part in path.parts)
        return path in {self.at(name) for name in (
            "/etc/lb020/board.json", "/etc/lb020/runtime.json", "/etc/systemd/system/lb020.service",
            "/etc/systemd/system/lafvin-lcd-hat.service", "/usr/local/bin/lafvin-lcd-hat",
            "/etc/udev/rules.d/99-lb020.rules", "/etc/modules-load.d/lb020-uinput.conf",
            "/usr/local/bin/lb020")}

    def save(self, state):
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        display.atomic_write(self.state_path, (json.dumps(state, indent=2) + "\n").encode(), mode=0o600)

    def read_state(self):
        snapshot(self.state_path)
        if not self.state_path.exists():
            return None
        state = json.loads(self.state_path.read_text(encoding="utf-8"))
        if state.get("schema_version") != 1 or state.get("project") != "LB020":
            raise ValueError("Unrecognized installer state")
        if state.get("desktop_user") != self.user.pw_name or state.get("user_config") != str(self.user_config):
            raise ValueError("Installer state belongs to another desktop user/configuration")
        return state

    def validate_display(self):
        target = self.display_target
        display.regular_targets(target)
        fragment, firmware, hook = display.read_assets()
        if target.state.exists():
            state = display.read_state(target)
            if (not display.installation_matches(target, state) or state["firmware_sha256"] != digest(firmware)
                    or state["hook_sha256"] != digest(hook)):
                raise ValueError("Existing LCD trial differs or is incomplete; restore/review it first")
        else:
            display.append_config(target.config.read_bytes(), fragment)
            for path in (target.firmware, target.hook):
                if path.exists():
                    raise ValueError(f"Existing unowned display asset: {path}")
        active = [line.split("#", 1)[0].strip() for line in target.config.read_text().splitlines()]
        common = []
        unfiltered = True
        for line in active:
            if line.startswith("["):
                unfiltered = line == "[all]"
            elif unfiltered:
                common.append(line)
        if ("auto_initramfs=1" not in common or
                not any(line == "dtoverlay=vc4-kms-v3d" or line.startswith("dtoverlay=vc4-kms-v3d,") for line in common) or
                any(line.startswith(("kernel=", "initramfs ", "os_prefix=")) for line in active)):
            raise ValueError("Expected unconditional KMS and auto_initramfs=1, without custom kernel/initramfs/prefix")
        if not (Path(self.host.boot_dir) / "overlays/mipi-dbi-spi.dtbo").is_file():
            raise ValueError("The running Pi kernel does not provide mipi-dbi-spi; update the target OS/kernel first")
        module = command(["modinfo", "-F", "filename", "panel_mipi_dbi"])
        if module.get("returncode") != 0 and not self.at("/sys/module/panel_mipi_dbi").is_dir():
            raise ValueError("panel_mipi_dbi is unavailable in the target kernel")
        if not self.boot_image.is_file() or not self.at(f"/boot/initrd.img-{self.host.kernel}").is_file():
            raise ValueError(f"Expected distro initramfs layout: {self.boot_image}")
        return fragment, firmware, hook

    def validate_desktop(self, enabled, scale=None):
        if not enabled:
            if scale is not None:
                raise ValueError("Desktop scaling requires the labwc desktop; do not combine it with --no-desktop")
            return
        if not self.user_config.is_absolute() or not self.user_config.resolve().is_relative_to(Path(self.user.pw_dir).resolve()):
            raise ValueError("Desktop config must be inside the selected user's home")
        desktop.has_kanshi_startup([self.user_config / "labwc/autostart", self.at("/etc/xdg/labwc/autostart")])
        path = self.user_config / "kanshi/config"
        profile = desktop.select_profile(path, scale)
        desktop.configure(path, profile, "check")
        width, height = desktop.logical_size(profile)
        print(f"Desktop after login: {width}x{height}, scale={desktop.profile_scale(profile):g}, CCW 90 degrees")

    def refresh(self, expect=True):
        display.refresh_initramfs(expect_firmware=expect, boot_image=self.boot_image)

    def service_path(self, unit):
        if unit not in {SERVICE, LEGACY_SERVICE}:
            raise ValueError("Unexpected managed service name")
        return self.at(f"/etc/systemd/system/{unit}")

    def validate_service_ownership(self, state):
        records = (state or {}).get("files", {})
        for unit in (SERVICE, LEGACY_SERVICE):
            path = self.service_path(unit)
            current = snapshot(path)
            record = records.get(str(path))
            if current is not None and (not record or digest(path.read_bytes()) != record["after_sha256"]):
                raise ValueError(f"Unowned or changed service will not be replaced: {path}")
            if record and (digest(path.read_bytes()) if current else None) != record["after_sha256"]:
                raise ValueError(f"Managed service changed outside installer: {path}")
        # A retired command must also match before any service is stopped.
        path = self.at("/usr/local/bin/lb020")
        record = records.get(str(path))
        if record:
            current = snapshot(path)
            if (digest(path.read_bytes()) if current else None) != record["after_sha256"]:
                raise ValueError(f"Legacy command changed outside installer: {path}")

    def service_flags(self, unit=SERVICE):
        self.service_path(unit)
        def flag(operation):
            result = subprocess.run(["systemctl", operation, "--quiet", unit], check=False)
            return result.returncode == 0
        return {"active": flag("is-active"), "enabled": flag("is-enabled")}

    def restore_services(self, flags, unit=SERVICE):
        self.service_path(unit)
        run(["systemctl", "daemon-reload"])
        run(["systemctl", "enable" if flags["enabled"] else "disable", unit])
        run(["systemctl", "start" if flags["active"] else "stop", unit])

    def recover(self, state):
        pending = state.get("pending")
        if not pending:
            return state
        print("Recovering interrupted install/update before continuing.", flush=True)
        unit = pending.get("service_name", state.get("service_name", LEGACY_SERVICE))
        self.service_path(unit)
        units = {unit}
        if "legacy_service_before" in pending:
            units.add(LEGACY_SERVICE)
        for current_unit in sorted(units):
            if self.service_path(current_unit).exists():
                run(["systemctl", "disable", "--now", current_unit])
        transaction = FileTransaction(self.state_path, state, self.save, self.allowed_file)
        transaction.recover_files()
        if pending.get("rotation_change"):
            change = pending["rotation_change"]
            path = self.user_config / "kanshi/config"
            desktop.regular_file(path)
            if path.exists() and digest(path.read_bytes()) == change["after_sha256"]:
                restore(path, change["before"])
            elif not matches(path, change["before"]):
                raise ValueError("Desktop config changed during interrupted install; preserve and review it")
        elif pending.get("rotation_added"):
            path = self.user_config / "kanshi/config"
            desktop.configure(path, desktop.read_profile(), "rollback")
            self.chown_desktop(path)
        if pending.get("display_added") and self.display_target.state.exists():
            display.rollback(self.display_target)
            self.refresh(expect=False)
        elif pending.get("previous_spi_hz") is not None:
            display.set_spi_hz(self.display_target, pending["previous_spi_hz"], write=True)
        previous = pending["previous"]
        if previous is None:
            self.state_path.unlink(missing_ok=True)
        else:
            self.save(previous)
        # A first failed install has no service unit left to start/disable.
        run(["systemctl", "daemon-reload"])
        if self.service_path(unit).exists():
            self.restore_services(pending["service_before"], unit)
        if "legacy_service_before" in pending and unit != LEGACY_SERVICE and self.service_path(LEGACY_SERVICE).exists():
            self.restore_services(pending["legacy_service_before"], LEGACY_SERVICE)
        run(["udevadm", "control", "--reload-rules"])
        return previous

    def chown_desktop(self, path):
        if path.exists() and hasattr(os, "chown"):
            os.chown(path, self.user.pw_uid, self.user.pw_gid)

    def prepare_desktop_directory(self, path):
        missing = []
        cursor = path.parent
        while not cursor.exists():
            missing.append(cursor)
            cursor = cursor.parent
        for directory in reversed(missing):
            directory.mkdir(mode=0o755)
            self.chown_desktop(directory)

    def ensure_identity(self):
        import grp
        import pwd
        created = {}
        for name in ("gpio", "lb020"):
            try:
                grp.getgrnam(name)
            except KeyError:
                run(["groupadd", "--system", name])
                if name == 'lb020':
                    created['group'] = {'gid': grp.getgrnam(name).gr_gid}
        try:
            account = pwd.getpwnam("lb020")
            if account.pw_uid == 0 or account.pw_dir != "/nonexistent" or account.pw_shell not in {"/usr/sbin/nologin", "/sbin/nologin"}:
                raise ValueError("Existing lb020 account does not match the service identity")
        except KeyError:
            run(["useradd", "--system", "--no-create-home", "--home-dir", "/nonexistent",
                 "--shell", "/usr/sbin/nologin", "--gid", "lb020", "lb020"])
            created['user'] = {'uid': pwd.getpwnam('lb020').pw_uid}
        return created

    def deployment(self, transaction):
        for path in sorted((self.source / "lb020").glob("*.py")):
            transaction.put(self.deployed / "lb020" / path.name, path.read_bytes())
        for name in ("hatctl.py", "install.py", "uninstall.py"):
            transaction.put(self.deployed / name, (self.source / name).read_bytes())
        for directory in ("drm", "desktop", "system"):
            for path in sorted((self.source / "config" / directory).iterdir()):
                if path.is_file():
                    transaction.put(self.deployed / "config" / directory / path.name, path.read_bytes())
        transaction.put(self.deployed / "config/board.json", (self.source / "config/board.json").read_bytes())
        transaction.put(self.deployed / "config/runtime.json", (self.source / "config/runtime.json").read_bytes())
        for name in ("board", "runtime"):
            transaction.put(self.at(f"/etc/lb020/{name}.json"), (self.source / f"config/{name}.json").read_bytes(), editable=True)
        for asset, destination in (
            (SERVICE, f"/etc/systemd/system/{SERVICE}"),
            ("99-lb020.rules", "/etc/udev/rules.d/99-lb020.rules"),
            ("lb020-uinput.conf", "/etc/modules-load.d/lb020-uinput.conf")):
            transaction.put(self.at(destination), (self.source / "config/system" / asset).read_bytes())
        transaction.put(self.at(f"/usr/local/bin/{COMMAND}"),
            b'#!/bin/sh\nexec /usr/bin/python3 /opt/lb020/hatctl.py "$@"\n', mode=0o755)
        for path in (self.service_path(LEGACY_SERVICE), self.at("/usr/local/bin/lb020")):
            if str(path) in transaction.state["files"]:
                transaction.remove(path)

    def install(self, desktop_enabled, skip_packages=False, spi_hz=None, desktop_scale=None):
        from . import modes
        if desktop_scale is not None:
            desktop.read_profile(desktop_scale)
            if not desktop_enabled:
                raise ValueError("Desktop scaling requires the labwc desktop")
        previous = self.read_state()
        if previous and previous.get('pending_uninstall'):
            raise ValueError('An uninstall is incomplete; rerun the same uninstall command first')
        if previous and previous.get("pending_mode"):
            previous = modes.recover(self, previous)
        if previous and previous.get("pending"):
            previous = self.recover(previous)
        game_state = self.at("/run/lb020-game-state.json")
        if game_state.exists() or game_state.is_symlink():
            raise ValueError("Exit the LCD game or run games/snake.py --recover before installing")
        self.validate_service_ownership(previous)
        self.validate_display()
        normal_mode = bool(previous and previous.get("mode") == "normal")
        if not normal_mode:
            self.validate_desktop(desktop_enabled, desktop_scale)
        if not skip_packages:
            packages = ["python3-libgpiod", "python3-evdev", "python3-spidev", "initramfs-tools"]
            if desktop_enabled:
                packages += ["kanshi", "wlr-randr"]
            run(["apt-get", "update"])
            run(["apt-get", "install", "-y", "--no-install-recommends", *packages])
        importlib.invalidate_caches()
        importlib.import_module("evdev")
        backend = None if normal_mode else GPIOBackend()
        for tool in ("update-initramfs", "lsinitramfs", "udevadm", "systemctl"):
            if not shutil.which(tool):
                raise ValueError(f"Missing required tool: {tool}")
        created_identity = self.ensure_identity()
        flags = self.service_flags()
        legacy_flags = self.service_flags(LEGACY_SERVICE) if self.service_path(LEGACY_SERVICE).exists() else None
        state = copy.deepcopy(previous) if previous else {"schema_version": 1, "project": "LB020", "files": {}}
        state.update({"desktop_user": self.user.pw_name, "user_config": str(self.user_config),
                      "host": self.host.as_dict(), "version": __version__, "phase": "preparing", "service_name": SERVICE})
        if isinstance(created_identity, dict) and created_identity:
            state.setdefault('identity_created', {}).update(created_identity)
        state["pending"] = {"previous": previous, "changes": [], "display_added": False,
                             "rotation_added": False, "service_before": flags, "service_name": SERVICE}
        if legacy_flags is not None:
            state["pending"]["legacy_service_before"] = legacy_flags
        self.save(state)
        try:
            if legacy_flags is not None:
                run(["systemctl", "disable", "--now", LEGACY_SERVICE])
            if flags["active"]:
                run(["systemctl", "stop", SERVICE])
            inputs, rgb, _ = load_specs(self.source / "config/board.json")
            if backend is not None:
                backend.discover([item["bcm"] for item in inputs] + list(rgb.values()))
            if not self.display_target.state.exists():
                # Only inspect display GPIOs on a fresh install; the existing
                # kernel driver legitimately owns them on an adopted install.
                backend.discover([25, 27, 24])
                state["pending"]["display_added"] = True
                self.save(state)
                display.apply(self.display_target, *display.read_assets(), refresh=self.refresh)
                # Keep the reviewed 8 MHz template for legacy hash validation
                # and rollback, then persist the selected next-boot frequency.
                if spi_hz is None:
                    spi_hz = DEFAULT_SPI_HZ
            transaction = FileTransaction(self.state_path, state, self.save, self.allowed_file)
            self.deployment(transaction)
            if desktop_enabled and not normal_mode:
                path = self.user_config / "kanshi/config"
                profile = desktop.select_profile(path, desktop_scale)
                if 'desktop_before' not in state and (not path.exists() or desktop.managed_prefix(path.read_bytes()) is None):
                    state['desktop_before'] = snapshot(path)
                backup = path.with_name('config.lb020-before')
                backup_existed = backup.exists()
                if desktop.configure(path, profile, "check"):
                    original = snapshot(path)
                    data = path.read_bytes() if path.exists() else b""
                    remainder = desktop.split_managed(data, profile)
                    after = profile + (data if remainder is None else remainder)
                    state["pending"]["rotation_change"] = {"before": original, "after_sha256": digest(after)}
                    self.save(state)
                self.prepare_desktop_directory(path)
                desktop.configure(path, profile, "apply")
                self.chown_desktop(path)
                self.chown_desktop(path.with_name("config.lb020-before"))
                if not backup_existed and backup.exists():
                    state['desktop_backup_sha256'] = digest(backup.read_bytes())
            if spi_hz is not None:
                # Frequency remains journaled by display_setup's own transaction.
                preview = display.set_spi_hz(self.display_target, spi_hz)
                state["pending"]["previous_spi_hz"] = preview["previous_requested_spi_hz"]
                self.save(state)
                display.set_spi_hz(self.display_target, spi_hz, write=True)
            run(["modprobe", "uinput"])
            run(["udevadm", "control", "--reload-rules"])
            run(["udevadm", "trigger", "--subsystem-match=misc", "--sysname-match=uinput", "--action=change"])
            run(["udevadm", "trigger", "--subsystem-match=gpio", "--action=change"])
            run(["udevadm", "settle", "--timeout=10"])
            run(["systemctl", "daemon-reload"])
            run(["systemctl", "disable" if normal_mode else "enable", SERVICE])
            # Type=notify waits until GPIO/uinput initialization has completed.
            # The kernel display and saved rotation take effect after reboot.
            if not normal_mode:
                run(["systemctl", "start", SERVICE])
                check = subprocess.run(["systemctl", "is-active", "--quiet", SERVICE], check=False)
                if check.returncode:
                    raise RuntimeError(f"Runtime service did not start; inspect journalctl -u {COMMAND}")
            state.pop("pending")
            state.update({"phase": "configured", "desktop_rotation": desktop_enabled or bool(previous and previous.get("desktop_rotation")),
                          "desktop_scale": (desktop.profile_scale(profile) if desktop_enabled and not normal_mode
                                            else desktop_scale if desktop_scale is not None
                                            else (previous or {}).get("desktop_scale")),
                          "reboot_required": True, "hardware_verification": "pending"})
            self.save(state)
        except BaseException:
            self.recover(state)
            raise
        if normal_mode:
            print(f"Updated in normal mode; LCD and runtime service remain disabled. Run {COMMAND} mode hat to re-enable.")
        else:
            print(f"Configured. Run sudo reboot, then {COMMAND} status. Physical display/inputs/RGB still require verification.")

    def uninstall(self, purge=False, check=False):
        from .uninstallation import uninstall
        return uninstall(self, purge, check)


def desktop_identity(args):
    import pwd
    name = args.user or os.environ.get("SUDO_USER")
    if not name and os.geteuid() != 0:
        name = pwd.getpwuid(os.getuid()).pw_name
    if not name or name == "root":
        raise ValueError("Run from the desktop user's account, or specify --user explicitly")
    user = pwd.getpwnam(name)
    if user.pw_uid == 0:
        raise ValueError("The selected desktop account must not be root")
    directory = Path(args.user_config or Path(user.pw_dir) / ".config")
    if not directory.is_absolute() or not directory.resolve().is_relative_to(Path(user.pw_dir).resolve()):
        raise ValueError("User config must be an absolute path inside the desktop user's home")
    return user, directory


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="read-only environment and configuration preview")
    mode.add_argument("--uninstall", action="store_true", help="remove managed configuration and service")
    parser.add_argument('--purge', action='store_true', help='with --uninstall/--check: remove owned project settings, backups and reports')
    parser.add_argument("--user", help="desktop account; normally detected from the invoking user")
    parser.add_argument("--user-config", help="desktop user's XDG config directory")
    parser.add_argument("--no-desktop", action="store_true", help="skip Wayland rotation configuration")
    parser.add_argument("--desktop-scale", type=float, choices=desktop.SCALES,
                        help="1=320x240, 0.8=400x300, 0.5=640x480, 0.4=800x600; preserves saved scale, fresh uses 0.8")
    parser.add_argument("--skip-packages", action="store_true", help="use preinstalled dependencies")
    parser.add_argument("--spi-hz", type=int, choices=display.SPI_TRIAL_HZ,
                        help="explicit SPI rate; default preserves installed rate, fresh install uses 24 MHz")
    args = parser.parse_args(argv)
    if args.desktop_scale is not None and (args.no_desktop or args.uninstall):
        parser.error("--desktop-scale cannot be combined with --no-desktop or --uninstall")
    if args.purge and not (args.uninstall or args.check):
        parser.error('--purge requires --uninstall or --check')
    if args.purge and (args.no_desktop or args.spi_hz is not None or args.desktop_scale is not None or args.skip_packages):
        parser.error('--purge cannot be combined with installation options')
    try:
        if platform.system() != "Linux":
            raise ValueError("Run this installer on the target Raspberry Pi Linux system")
        user, config = desktop_identity(args)
        if not args.user_config and os.geteuid() != 0 and os.environ.get("XDG_CONFIG_HOME"):
            config = Path(os.environ["XDG_CONFIG_HOME"])
        host = detect()
        if not args.check and os.geteuid() != 0:
            forwarded = list(sys.argv[1:] if argv is None else argv)
            run(["sudo", "/usr/bin/python3", str(ROOT / "install.py"), *forwarded,
                 "--user", user.pw_name, "--user-config", str(config)])
            return 0
        installer = Installer(host, user, config)
        print(json.dumps(host.as_dict(), ensure_ascii=False, indent=2))
        if args.uninstall:
            from .modes import locked
            with locked(installer):
                installer.uninstall(purge=args.purge)
        elif args.check and args.purge:
            installer.uninstall(purge=True, check=True)
        elif args.check:
            saved = installer.read_state()
            if saved and saved.get('pending_uninstall'):
                raise ValueError('An uninstall is incomplete; rerun the same uninstall command first')
            if saved and saved.get("pending_mode"):
                raise ValueError("An interrupted mode switch needs recovery; rerun the mode command without --check")
            installer.validate_service_ownership(saved)
            installer.validate_display()
            if not saved or saved.get("mode") != "normal":
                installer.validate_desktop(host.desktop_available and not args.no_desktop, args.desktop_scale)
            frequency = args.spi_hz
            if frequency is None and not installer.display_target.state.exists():
                frequency = DEFAULT_SPI_HZ
            print(f"LCD SPI after reboot: {frequency} Hz" if frequency is not None
                  else "LCD SPI after reboot: preserve the installed frequency")
            print("CHECK ONLY passed. No packages, GPIO requests, service or files changed.")
        else:
            from .modes import locked
            with locked(installer):
                installer.install(host.desktop_available and not args.no_desktop, args.skip_packages, args.spi_hz,
                                  args.desktop_scale)
        return 0
    except (OSError, ValueError, RuntimeError, ImportError, KeyError, subprocess.CalledProcessError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
