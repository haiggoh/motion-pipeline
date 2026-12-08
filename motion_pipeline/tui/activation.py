"""activation.py — the ONLY place a project becomes the active project (part 2 Task 3).

Every route (launch restoring the last project, picking/loading one in step 0, 'Continue')
calls activate_project(), so an older project is upgraded before anything reads or saves it.
tests/test_upgrade_activation.py fails if `app.project_dir` is assigned anywhere else.
"""
import threading

from textual.worker import get_current_worker

from .. import config, project, upgrades


class ActivationBusy(ValueError):
    """An 'activation'-group worker is already running: refuse, never queue (user decision
    2026-12-07). A ValueError so the step-0 error line shows it like any other load error."""


def _activation_busy(app):
    """True while any 'activation'-group worker is in the manager; finished workers are removed
    on completion (_remove_worker), so a failed upgrade frees the group again (Review Focus 3)."""
    return any(w.group == 'activation' for w in app.workers)


def _on_ui_thread(app):
    return getattr(app, '_thread_id', None) == threading.get_ident()


def _finish(app, project_dir, result, then, screen=None):
    app.project_dir = project_dir
    config.set_last_project(project_dir)
    scr = app.screen
    if hasattr(scr, '_sync_next_step'):   # 0.10.0 Task 2: the shortcut row un-dims once a project is active
        scr._sync_next_step()
    if screen is not None and hasattr(screen, 'stop_loading'):
        screen.stop_loading()
    if then is not None:
        then()
    if result is not None and (result.applied or result.error):   # after then(): on top
        from .upgrade_notice import UpgradeNoticeScreen
        app.push_screen(UpgradeNoticeScreen(project_dir, result))


def activate_project(app, project_dir, then=None):
    """Load (errors — ProjectTooNew, an invalid project — reach the caller), upgrade, assign,
    remember, show the notice; `then` runs on the UI thread once the project is active.
    Nothing pending (every open after the first): all of it happens now and the
    upgrades.Result (or None) is returned. Rows pending on the UI thread: the upgrade (seconds:
    measured 0.4-3.9 s on samples/globe) runs in a thread worker behind the screen's loader and
    this returns None at once."""
    project.load(project_dir)
    if _activation_busy(app):
        raise ActivationBusy('another project is being upgraded right now — try again in a moment')
    if not _on_ui_thread(app) or not upgrades.pending(project_dir):
        result = upgrades.run(project_dir)
        if _on_ui_thread(app):
            _finish(app, project_dir, result, then)
        else:
            app.call_from_thread(_finish, app, project_dir, result, then)
        return result
    screen = app.screen
    if hasattr(screen, 'start_loading'):
        screen.start_loading('upgrading this project to the current version…', immediate=True)

    def work():
        try:
            result = upgrades.run(project_dir)
        except Exception as e:   # deliberate: shown in the notice, never a silently dead worker
            result = upgrades.Result('?', project.package_version(), None, [], error=f'{type(e).__name__}: {e}')
            if not get_current_worker().is_cancelled:   # 0.9.6: a cancelled worker reports nothing
                app.call_from_thread(_failed, app, project_dir, result, screen)
            return
        if get_current_worker().is_cancelled:           # 0.9.6: a cancelled worker must not activate
            return
        app.call_from_thread(_finish, app, project_dir, result, then, screen)
    app.run_worker(work, thread=True, group='activation', exclusive=True)
    return None


def _failed(app, project_dir, result, screen):
    """The project could not even be loaded by the upgrade: not activated, the reason is shown."""
    if hasattr(screen, 'stop_loading'):
        screen.stop_loading()
    from .upgrade_notice import UpgradeNoticeScreen
    app.push_screen(UpgradeNoticeScreen(project_dir, result))
