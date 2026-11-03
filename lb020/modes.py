"""Reversible next-boot HAT/normal modes; no display hotplug or GPIO probing."""
import base64
import copy
from contextlib import contextmanager
import json
import os
from pathlib import Path
import platform
import stat

from . import COMMAND, SERVICE, LEGACY_SERVICE
from . import desktop_setup as desktop
from . import display_setup as display
from .managed_files import digest, matches, restore, snapshot

NORMAL_FRAGMENT = b"# LCD output disabled in normal mode.\n"


@contextmanager
def locked(installer):
    """Share the game's lock so a switch/update cannot race a running game."""
    import fcntl
    path = installer.at("/run/lock/lb020-game.lock")
    fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != 0:
            raise ValueError("Unexpected LCD operation lock owner/type")
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError("Another LCD game, mode switch or installer is running") from exc
        yield
    finally:
        os.close(fd)


def mode_files(installer):
    return (installer.display_target.config, installer.display_target.state,
            installer.user_config / "kanshi/config")


def recover(installer, state):
    """Undo a failed/interrupted switch before any further install operation."""
    pending = state.get("pending_mode")
    if not pending:
        return state
    allowed = set(mode_files(installer))
    changes = pending["changes"]
    seen = set()
    # Check the complete journal before stopping a service or restoring a file.
    for change in changes:
        path = Path(change["path"])
        if path not in allowed or path in seen:
            raise ValueError("Unexpected path in mode recovery record")
        seen.add(path)
        snapshot(path)
        current = digest(path.read_bytes()) if path.exists() else None
        if current != change["after_sha256"] and not matches(path, change["before"]):
            raise ValueError(f"Mode recovery found external edits; preserve and review {path}")
    from .installation import run
    run(["systemctl", "disable", "--now", SERVICE])
    for change in reversed(changes):
        path = Path(change["path"])
        if not matches(path, change["before"]):
            restore(path, change["before"])
    installer.restore_services(pending["service_before"])
    previous = pending["previous"]
    installer.save(previous)
    return previous


def switch(installer, target_mode, check=False):
    if target_mode not in {"hat", "normal"}:
        raise ValueError("Mode must be hat or normal")
    state = installer.read_state()
    if state is None:
        raise ValueError("Install the HAT project with install.py before switching modes")
    if state.get('pending_uninstall'):
        raise ValueError('An uninstall is incomplete; rerun the same uninstall command before switching modes')
    if check and (state.get("pending_mode") or state.get("pending")):
        raise ValueError("An interrupted operation needs recovery; rerun the mode command without --check")
    if state.get("pending_mode"):
        state = recover(installer, state)
    if state.get("pending"):
        raise ValueError("An interrupted installation needs recovery; rerun install.py first")
    game = installer.at("/run/lb020-game-state.json")
    if game.exists() or game.is_symlink():
        raise ValueError("Exit the LCD game or run games/snake.py --recover before switching modes")
    installer.validate_service_ownership(state)
    if (state.get("service_name", LEGACY_SERVICE) != SERVICE
            or not installer.service_path(SERVICE).is_file()
            or installer.service_path(LEGACY_SERVICE).exists()):
        raise ValueError("Run the current install.py to migrate the legacy service before switching modes")

    panel = installer.display_target
    saved = display.read_state(panel)
    fragment, firmware, hook = display.read_assets()
    if (not display.installation_matches(panel, saved)
            or saved["firmware_sha256"] != digest(firmware) or saved["hook_sha256"] != digest(hook)):
        raise ValueError("LCD setup changed or is incomplete; no mode configuration overwritten")
    current_mode = saved.get("display_mode", "hat")
    if current_mode != state.get("mode", "hat"):
        raise ValueError("Installer and display modes disagree; preserve and review their state files")
    # This also verifies that the entire boot config is an exact owned version.
    # An unrelated external edit is rejected instead of restoring an old backup.
    frequency = display.set_spi_hz(panel, display.SPI_TRIAL_HZ[-1])["previous_requested_spi_hz"]
    original = panel.backup.read_bytes()
    if target_mode == "normal":
        boot_after = display.append_config(original, NORMAL_FRAGMENT)
    else:
        fragment = fragment.replace(b"speed=8000000", f"speed={frequency}".encode("ascii"))
        boot_after = display.append_config(original, fragment)
    panel_after = dict(saved, after_sha256=digest(boot_after), display_mode=target_mode,
                       requested_spi_hz=frequency)
    panel_after.pop("pending_after_sha256", None)

    path = installer.user_config / "kanshi/config"
    desktop.regular_file(path)
    data = path.read_bytes() if path.exists() else b""
    prefix = desktop.managed_prefix(data)
    scale = desktop.profile_scale(prefix) if prefix else state.get("desktop_scale")
    if scale is None and state.get("desktop_rotation"):
        scale = desktop.DEFAULT_SCALE
    desktop_after = data
    if target_mode == "normal" and prefix:
        desktop_after = data[len(prefix):]
    elif target_mode == "hat" and state.get("desktop_rotation"):
        desktop.has_kanshi_startup([installer.user_config / "labwc/autostart",
                                   installer.at("/etc/xdg/labwc/autostart")])
        profile = desktop.read_profile(scale)
        desktop_after = profile + (data[len(prefix):] if prefix else data)
    desired = [(panel.config, boot_after), (panel.state, (json.dumps(panel_after, indent=2) + "\n").encode())]
    if desktop_after != data:
        desired.append((path, desktop_after))
    changes = []
    for path, data_after in desired:
        before = snapshot(path)
        if before is not None and path.read_bytes() == data_after:
            continue
        changes.append({"path": str(path), "before": before, "after_sha256": digest(data_after)})
    flags = installer.service_flags()
    result = {"previous_mode": current_mode, "configured_mode": target_mode,
              "requested_spi_hz": frequency, "desktop_scale": scale,
              "files_would_change": bool(changes), "check_only": check,
              "effective_after_reboot": True}
    if check:
        return result
    previous = copy.deepcopy(state)
    state["pending_mode"] = {"previous": previous, "service_before": flags, "changes": changes}
    installer.save(state)  # Write the complete recovery journal before changing anything.
    from .installation import run
    try:
        if target_mode == "normal":
            run(["systemctl", "disable", "--now", SERVICE])
        for path, data_after in desired:
            change = next((item for item in changes if item["path"] == str(path)), None)
            if change is None:
                continue
            if not matches(path, change["before"]):
                raise ValueError(f"File changed during mode switch; preserve and review {path}")
            metadata = change["before"] or {"mode": 0o600, "uid": installer.user.pw_uid,
                                             "gid": installer.user.pw_gid}
            if path == installer.user_config / "kanshi/config":
                installer.prepare_desktop_directory(path)
            restore(path, dict(metadata, data=base64.b64encode(data_after).decode("ascii")))
        if target_mode == "hat":
            # Only enable the next boot. Do not claim GPIO on a possibly absent HAT.
            run(["systemctl", "enable", SERVICE])
        state.pop("pending_mode")
        state.update(mode=target_mode, desktop_scale=scale, reboot_required=True)
        installer.save(state)
    except BaseException:
        # Keep the journal in memory even if the final state write failed.
        state["pending_mode"] = {"previous": previous, "service_before": flags, "changes": changes}
        recover(installer, state)
        raise
    return result


def main(args):
    from .installation import Installer, desktop_identity
    from .platform_info import detect
    if platform.system() != "Linux":
        raise ValueError("Run mode switching on the target Raspberry Pi Linux system")
    if os.geteuid() != 0:
        raise ValueError(f"Use sudo {COMMAND} mode {args.target}")
    user, config = desktop_identity(args)
    installer = Installer(detect(), user, config)
    if args.check:
        result = switch(installer, args.target, check=True)
    else:
        with locked(installer):
            result = switch(installer, args.target)
    print(json.dumps(result, indent=2))
    if args.check:
        print("CHECK ONLY passed. No configuration or service changed.")
    else:
        print("Mode saved. Save desktop work, then run sudo reboot. No automatic reboot was performed.")
        if args.target == "normal":
            print("HDMI and VNC use the system's existing settings after reboot; no virtual display was created.")
    return 0
