"""Owned-file uninstallation and optional project cleanup; never purge shared packages."""
import json
from pathlib import Path
import subprocess

from . import SERVICE, LEGACY_SERVICE
from . import desktop_setup as desktop, display_setup as display
from .managed_files import FileTransaction, digest, restore, snapshot


def extra_locations(installer, state):
    allowed = {installer.display_target.backup,
               installer.user_config / "kanshi/config.lb020-before"}
    # Recognize only bytecode caches corresponding to manifest-owned sources.
    for name, record in state.get("files", {}).items():
        path = Path(name)
        if path.is_relative_to(installer.deployed) and path.suffix == '.py' and record['before'] is None:
            cache = path.parent / '__pycache__'
            if cache.is_symlink():
                raise ValueError(f"Unexpected cache directory symlink: {cache}")
            allowed.update(cache.glob(path.stem + '.cpython-*.pyc'))
    return allowed


def cleanup_plan(installer, state, panel_state):
    extras, retained = [], []
    backup = installer.display_target.backup
    desktop_backup = installer.user_config / 'kanshi/config.lb020-before'
    path = installer.user_config / 'kanshi/config'
    desktop_data = path.read_bytes() if path.exists() else b''
    prefix = desktop.managed_prefix(desktop_data)
    remainder = desktop_data[len(prefix):] if prefix else desktop_data
    for path in sorted(extra_locations(installer, state)):
        saved = snapshot(path)
        if saved is None:
            continue
        current = digest(path.read_bytes())
        if path == backup:
            owned = panel_state is not None and current == panel_state['before_sha256']
        elif path == desktop_backup:
            recorded = state.get('desktop_backup_sha256')
            owned = bool(state.get('desktop_rotation')) and (current == recorded or path.read_bytes() == remainder)
        else:
            owned = True
        if owned:
            extras.append({'path': str(path), 'sha256': current})
        else:
            retained.append(str(path) + ' (backup ownership/content not verified)')
    return extras, retained


def validate_extras(installer, state, extras):
    allowed = extra_locations(installer, state)
    for item in extras:
        path = Path(item['path'])
        if path not in allowed:
            # A cache might already have been removed on an earlier attempt.
            source = next((Path(name) for name in state['files']
                           if Path(name).suffix == '.py' and path.parent == Path(name).parent / '__pycache__'
                           and path.match(Path(name).stem + '.cpython-*.pyc')
                           and Path(name).is_relative_to(installer.deployed)), None)
            if source is None or path.exists():
                raise ValueError(f"Unexpected purge recovery path: {path}")
        current = snapshot(path)
        if current is not None and digest(path.read_bytes()) != item['sha256']:
            raise ValueError(f"Cleanup file changed; preserve and review {path}")


def cleanup_report(installer, retained):
    path = installer.at('/var/lib/lb020/last-run.json')
    if snapshot(path) is None:
        return
    try:
        report = json.loads(path.read_text(encoding='utf-8'))
        owned = (isinstance(report, dict) and report.get('schema_version') == 1
                 and isinstance(report.get('config_sha256'), str)
                 and len(report['config_sha256']) == 64 and 'started_at_utc' in report)
    except (ValueError, UnicodeError):
        owned = False
    if owned:
        path.unlink()
    else:
        retained.append(str(path) + ' (unrecognized runtime report)')


def cleanup_identity(state, retained, run):
    created = state.get('identity_created', {})
    if not created:
        retained.append('lb020 service account/group (older installation has no creation record)')
        return
    import grp
    import pwd
    user_record, group_record = created.get('user'), created.get('group')
    if user_record:
        try:
            account = pwd.getpwnam('lb020')
        except KeyError:
            account = None
        if account is not None:
            if (account.pw_uid != user_record['uid'] or account.pw_uid == 0
                    or account.pw_dir != '/nonexistent'
                    or account.pw_shell not in {'/usr/sbin/nologin', '/sbin/nologin'}):
                retained.append('lb020 account (identity changed)')
            else:
                try:
                    processes = subprocess.run(['pgrep', '-u', str(account.pw_uid)], check=False,
                                               capture_output=True, text=True)
                    unused = processes.returncode == 1
                except OSError:
                    unused = False
                if unused:
                    run(['userdel', 'lb020'])
                else:
                    retained.append('lb020 account (remaining processes or process check unavailable)')
    else:
        retained.append('lb020 account (predates this installation)')
    if group_record:
        try:
            group = grp.getgrnam('lb020')
        except KeyError:
            group = None
        if group is not None:
            if (group.gr_gid == group_record['gid'] and group.gr_gid != 0 and not group.gr_mem
                    and not any(user.pw_gid == group.gr_gid for user in pwd.getpwall())):
                run(['groupdel', 'lb020'])
            else:
                retained.append('lb020 group (identity changed or still in use)')
    else:
        retained.append('lb020 group (predates this installation)')


def prune_directories(installer, state, retained):
    allowed = {installer.deployed, installer.state_path.parent, installer.at('/etc/lb020'),
               installer.at('/var/lib/lb020'), installer.at('/run/lb020')}
    for name in state.get('files', {}):
        path = Path(name)
        if path.is_relative_to(installer.deployed):
            allowed.update(parent for parent in path.parents if parent.is_relative_to(installer.deployed))
            allowed.add(path.parent / '__pycache__')
    for path in sorted(allowed, key=lambda item: len(item.parts), reverse=True):
        if path.is_symlink():
            retained.append(str(path) + ' (symlink)')
        elif path.exists():
            try:
                path.rmdir()  # Never recursively remove a directory containing unknown files.
            except OSError:
                retained.append(str(path) + ' (nonempty directory retained)')


def uninstall(installer, purge=False, check=False):
    from . import modes
    from .installation import run
    state = installer.read_state()
    if state is None:
        print('No managed installation found; no files changed.')
        return {'installed': False}
    if check and (state.get('pending') or state.get('pending_mode')):
        raise ValueError('An interrupted install/mode switch needs recovery before uninstall preview')
    if state.get('pending_mode'):
        state = modes.recover(installer, state)
    if state.get('pending'):
        state = installer.recover(state)
        if state is None:
            return {'installed': False}
    game = installer.at('/run/lb020-game-state.json')
    if game.exists() or game.is_symlink():
        raise ValueError('Exit the LCD game or run games/snake.py --recover before uninstalling')
    pending = state.get('pending_uninstall')
    if pending and pending['purge'] != purge:
        raise ValueError('Continue the interrupted uninstall using the same --purge option')
    transaction = FileTransaction(installer.state_path, state, installer.save, installer.allowed_file)
    planned, preserved = transaction.removal_plan(purge_editable=purge)
    panel = installer.display_target
    panel_state = None
    if panel.state.exists():
        panel_state = display.read_state(panel)
        if digest(panel.config.read_bytes()) not in display.managed_config_hashes(panel_state) | {panel_state['before_sha256']}:
            raise ValueError('Boot config changed after LCD setup; preserve and review it before uninstall')
        for path, key in ((panel.firmware, 'firmware_sha256'), (panel.hook, 'hook_sha256')):
            if path.exists() and digest(path.read_bytes()) != panel_state[key]:
                raise ValueError(f'Managed display asset changed: {path}')
    desktop_path = installer.user_config / 'kanshi/config'
    desktop.regular_file(desktop_path)
    if state.get('desktop_rotation') and desktop_path.exists():
        desktop.managed_prefix(desktop_path.read_bytes())
    if pending:
        extras, retained = pending['extras'], list(pending['retained'])
    else:
        extras, retained = cleanup_plan(installer, state, panel_state) if purge else ([], [])
    validate_extras(installer, state, extras)
    if purge:
        snapshot(installer.at('/var/lib/lb020/last-run.json'))
    result = {'installed': True, 'purge': purge, 'check_only': check,
              'managed_files': [str(path) for path, _ in planned],
              'cleanup_files': [item['path'] for item in extras],
              'runtime_report': str(installer.at('/var/lib/lb020/last-run.json')) if purge else None,
              'recorded_identity_candidates': list(state.get('identity_created', {})) if purge else [],
              'preserved': preserved + retained, 'reboot_required': True,
              'shared_packages_removed': False, 'source_repository_removed': False}
    if check:
        print(json.dumps(result, indent=2))
        print('CHECK ONLY passed. No files, services, accounts or packages changed.')
        return result
    if not pending:
        pending = {'purge': purge, 'extras': extras, 'retained': retained, 'refresh_needed': False}
        state['pending_uninstall'] = pending
        installer.save(state)
    for unit in (SERVICE, LEGACY_SERVICE):
        if installer.service_path(unit).exists() and str(installer.service_path(unit)) in state.get('files', {}):
            run(['systemctl', 'disable', '--now', unit])
    if state.get('desktop_rotation'):
        desktop.configure(desktop_path, desktop.read_profile(), 'rollback')
        installer.chown_desktop(desktop_path)
    if panel.state.exists():
        pending['refresh_needed'] = True
        installer.save(state)
        display.rollback(panel)
    if pending['refresh_needed']:
        installer.refresh(expect=False)
        pending['refresh_needed'] = False
        installer.save(state)
    for path, original in reversed(planned):
        restore(path, original)
    if purge:
        validate_extras(installer, state, extras)
        for item in extras:
            Path(item['path']).unlink(missing_ok=True)
        cleanup_report(installer, retained)
        if ('desktop_before' in state and state['desktop_before'] is None
                and desktop_path.exists() and desktop_path.read_bytes() == b''):
            desktop_path.unlink()
        elif 'desktop_before' not in state and desktop_path.exists() and desktop_path.read_bytes() == b'':
            retained.append(str(desktop_path) + ' (empty config; original existence not recorded)')
        cleanup_identity(state, retained, run)
    run(['systemctl', 'daemon-reload'])
    run(['udevadm', 'control', '--reload-rules'])
    installer.state_path.unlink()
    if purge:
        prune_directories(installer, state, retained)
    print('Project uninstalled. Reboot to release the LCD driver and restore normal display outputs.')
    print('Shared OS packages and the source repository were retained.')
    for name in preserved + retained:
        print('Retained: ' + name)
    result['preserved'] = preserved + retained
    return result
