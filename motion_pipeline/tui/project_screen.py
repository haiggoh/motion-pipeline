"""ProjectScreen — step 0: project picker + create / create-from-sample / load / apply format /
projects folder. app.project_dir is always the CURRENT project folder.

The picker lists every folder in the projects root, newest first; a folder with an invalid
project.json is listed with its error (dimmed), never hidden (Task 3).
"""
import os
import shutil
from typing import ClassVar

from textual.containers import Horizontal
from textual.widgets import Input, Label, ListItem, ListView, Select, Static

from .. import config, projects_list
from .. import project as project_mod
from .base import ActionMenu, SubmenuScreen
from .paths import PathInput

# display order per the README's format list; values must exist in project.ASPECTS
# (Select options are (prompt, value) tuples in Textual 8)
ASPECT_OPTIONS = [(a, a) for a in ('16:9', '9:16', '1:1', '4:5')]
FPS_OPTIONS = [(str(f), f) for f in project_mod.FPS_CHOICES]


def resolution_options(aspect, keep=None):
    """Dropdown sizes for an aspect; `keep` (a loaded project's own size, e.g. hand-edited)
    is added when not in the list so loading never silently changes it."""
    sizes = list(project_mod.RESOLUTIONS[aspect])
    if keep is not None and tuple(keep) not in sizes:
        sizes.append(tuple(keep))
    return [(f'{w}×{h}', (w, h)) for w, h in sizes]
SAMPLE_DIR = os.path.join(config.PKG_ROOT, 'samples', 'globe')


class ProjectScreen(SubmenuScreen):
    TITLE = 'New / load project'
    ACTIONS: ClassVar[list] = [('create', 'Create new project'), ('sample', 'Create from sample'),
               ('load', 'Load from directory'), ('format', 'Apply format'),
               ('root', 'Save projects folder')]
    NEXT_STEP = ('colours', 'Continue to CI colours')   # 0.10.0 Task 2: row below Back/home
    BODY_FILL = True
    # reclaim two rows so the format row stays on screen at 80x24 with the picker (Task 3 layout)
    CSS = ('.title { padding: 0; } #actions { margin: 0 0 0 0; } '
           '#feedback-row { height: 1; margin: 1 0 0 0; } '
           '#feedback-row .feedback, #feedback-row .feedback-error { margin: 0; }')

    def compose_body(self):
        yield Label('Projects', id='projects-label')
        yield ListView(id='projects')
        with Horizontal(classes='path-row'):
            yield Label('Name')
            yield Input(id='name', placeholder='my-project')
        with Horizontal(classes='path-row'):
            yield Label('Directory (drop a folder from Finder)')
            yield PathInput(id='dir', placeholder='optional — <projects folder>/<name>',
                            accepts_dirs=True)
        with Horizontal(classes='path-row'):
            yield Label('Projects folder')
            yield PathInput(id='root', value=config.projects_root() or config.SUGGESTED_ROOT,
                            placeholder='where new projects are created', accepts_dirs=True)
        with Horizontal(classes='format-row'):
            yield Label('Aspect')
            yield Select(ASPECT_OPTIONS, value='16:9', allow_blank=False, id='aspect')
            yield Label('FPS')
            yield Select(FPS_OPTIONS, value=60, allow_blank=False, id='fps')
            yield Label('Size')
            yield Select(resolution_options('16:9'), value=project_mod.ASPECTS['16:9'],
                         allow_blank=False, id='resolution')

    def compose_after_actions(self):
        # below the action rows, ONE row for both (80x24 fit): feedback never pushes the fields around
        with Horizontal(id='feedback-row'):
            yield Static('', id='status', classes='feedback')
            yield Static('', id='error', classes='feedback-error')

    def trailing_action(self):
        # Launched as the app's root (0.5.2)? The last row then leads to Home and is NOT
        # called 'Back' — we did not come from Home. Entered from Home later: plain 'Back'.
        return ('home', 'Continue to main menu') if getattr(self, 'root_entry', False) else ('back', 'Back to main menu')

    def on_mount(self):
        menu = self.query_one('#actions', ActionMenu)
        self._nav_id = 'home' if getattr(self, 'root_entry', False) else 'back'
        if self._nav_id == 'back':  # from Home: Back stays unavailable until a project is saved
            menu.set_enabled('back', bool(getattr(self.app, 'project_dir', None)))
        self._sync_next_step()   # launch activation may have landed before this mount
        # 'home' (launch screen) is never greyed out — test users did not see why it would not
        # advance (2026-11-30); its label says what it will do instead (_update_nav_label)
        menu.set_enabled('format', False)
        self.refresh_picker()
        self._prefill_from_current_project()
        self._update_nav_label()
        self._update_format_enabled()

    def refresh_picker(self):
        root = config.projects_root()
        entries = projects_list.list_projects(root) if root else []
        if not root:
            label = 'Projects (no projects folder chosen yet)'
        elif entries:
            label = f'Projects in {root}'
        else:
            label = '(no projects yet — create one below)'
        self.query_one('#projects-label', Label).update(label)
        lv = self.query_one('#projects', ListView)
        self._entries = {i: e for i, e in enumerate(entries)}
        lv.display = bool(entries)  # empty picker takes no row (format row must fit 80x24)
        # Rebuild after the current refresh, awaiting clear(): clear() is an AwaitRemove and
        # appending before it lands raises DuplicateIds (user crash 2026-12-01 on re-refresh).
        self.call_after_refresh(self._start_refill, entries)

    def _start_refill(self, entries):
        import asyncio
        lv = self.query_one('#projects', ListView)

        async def _refill():
            await lv.clear()   # wait for the old rows to be really gone
            for i, e in enumerate(entries):
                text = e['name'] if not e['error'] else f"{e['name']} — {e['error']}"
                lv.append(ListItem(Label(text, classes='' if not e['error'] else 'muted'), id=f'proj-{i}'))

        asyncio.get_running_loop().create_task(_refill())

    def on_list_view_selected(self, event: ListView.Selected) -> None:
        i = int(event.item.id.removeprefix('proj-'))
        e = self._entries[i]
        self.query_one('#error', Static).update('')
        if e['error']:
            self.query_one('#error', Static).update(f"error: {e['name']}: {e['error']}")
            return
        self._load_project(e['dir'])

    def _nav_create_name(self):
        """The project name Continue would create/load from the fields, or '' if none."""
        name = self.query_one('#name', Input).value.strip()
        d = self.query_one('#dir', Input).value.strip()
        return name or (os.path.basename(os.path.normpath(os.path.expanduser(d))) if d else '')

    def _update_nav_label(self):
        if getattr(self, '_nav_id', None) != 'home':
            return
        label = 'Continue to main menu'
        if not getattr(self.app, 'project_dir', None):
            name = self._nav_create_name()
            label += f" (creates '{name}' first)" if name else ' (type a project name first)'
        self.query_one('#actions', ActionMenu).replace_option_prompt('home', label)

    def on_input_changed(self, event) -> None:
        if event.input.id in ('name', 'dir') and self.query('#actions'):
            self._update_nav_label()

    def on_select_changed(self, event) -> None:
        if event.select.id == 'aspect':
            self._relist_resolutions(event.value)
        if self.query('#actions'):
            self._update_format_enabled()

    def _relist_resolutions(self, aspect, value=None):
        """Offer only `aspect`'s sizes. Keeps the current size when still valid: on load the
        aspect Changed event lands AFTER _fill_format set the size, and must not reset it."""
        res = self.query_one('#resolution', Select)
        p = self._current_project()
        keep = p['resolution'] if p and p['aspect'] == aspect else None
        options = resolution_options(aspect, keep)
        valid = [v for _, v in options]
        value = value if value is not None else res.value
        res.set_options(options)
        res.value = tuple(value) if value is not None and tuple(value) in valid \
            else project_mod.ASPECTS[aspect]

    def _prefill_from_current_project(self):
        p = self._current_project()
        if not p:
            return
        self.query_one('#name', Input).value = p['name']
        self.query_one('#dir', Input).value = getattr(self.app, 'project_dir', '') or ''
        self._fill_format(p)

    def _fill_format(self, p):
        self.query_one('#aspect', Select).value = p['aspect']
        self.query_one('#fps', Select).value = p['fps']
        self._relist_resolutions(p['aspect'], p['resolution'])

    def _current_project(self):
        pd = getattr(self.app, 'project_dir', None)
        if not pd:
            return None
        try:
            return project_mod.load(pd)
        except Exception:
            return None

    def _update_format_enabled(self):
        p = self._current_project()
        if not p:
            self.query_one('#actions', ActionMenu).set_enabled('format', False)
            return
        changed = (self.query_one('#aspect', Select).value != p['aspect']
                   or self.query_one('#fps', Select).value != p['fps']
                   or tuple(self.query_one('#resolution', Select).value) != tuple(p['resolution']))
        self.query_one('#actions', ActionMenu).set_enabled('format', changed)

    def _load_project(self, d, then=None):
        """Make d the active project via the ONE activation point (upgrades an older project
        first, possibly in a worker); `then` runs once it is active. Raises naming the problem."""
        from .activation import activate_project
        activate_project(self.app, d, then=lambda: self._after_load(d, then))

    def refresh_from_project(self):
        """Re-read the active project into the fields (launch activation lands after mount)."""
        if not self.is_mounted:
            return   # activated before step 0 mounted: its on_mount prefills from app.project_dir
        self._prefill_from_current_project()
        self._update_nav_label()
        self._update_format_enabled()

    def _after_load(self, d, then=None):
        p = project_mod.load(d)
        self.query_one('#name', Input).value = p['name']
        self.query_one('#dir', Input).value = d
        self._fill_format(p)
        self.query_one('#actions', ActionMenu).set_enabled(self._nav_id, True)
        self._update_nav_label()
        self._update_format_enabled()
        self.query_one('#status', Static).update(f'loaded {p["name"]} ({d})')
        if then is not None:
            then()

    def _target_dir(self, name):
        d = self.query_one('#dir', Input).value.strip()
        if d:
            return os.path.abspath(os.path.expanduser(d))
        root = config.projects_root()
        if not root:
            raise ValueError('no projects folder chosen yet — set one below and save it')
        if not name:
            raise ValueError('project name is empty')
        return os.path.join(root, name)

    def _format_values(self):
        """The three format fields (the dropdown only offers the aspect's own sizes)."""
        aspect = self.query_one('#aspect', Select).value
        fps = self.query_one('#fps', Select).value
        return aspect, fps, tuple(self.query_one('#resolution', Select).value)

    def _apply_format(self):
        pd = self.require_project()
        p = project_mod.load(pd)
        aspect, fps, res = self._format_values()
        # an unlisted size the project already had (hand-edited) is kept, never refused
        p['resolution'] = list(res) if (aspect == p['aspect'] and list(res) == p['resolution']) \
            else project_mod.resolution_for(aspect, res)
        p['aspect'] = aspect
        p['fps'] = fps
        inactive = sum(1 for z in p.get('zones', []) if 'aspect' in z and z['aspect'] != aspect)
        project_mod.save(pd, p)  # validate() frame-checks active zones against the new resolution
        note = f' — {inactive} zone(s) inactive in {aspect}' if inactive else ''
        w, h = p['resolution']
        self.query_one('#status', Static).update(f'format applied: {aspect} {w}x{h} {fps}fps{note}')
        self._update_format_enabled()

    def on_action(self, action_id):
        if action_id == 'home':  # launch screen (0.5.2): the nav row leads to the main menu
            from .app import MenuScreen
            if not getattr(self.app, 'project_dir', None):
                if not self._nav_create_name():
                    self.query_one('#error', Static).update(
                        'error: type a project name first — Continue then creates it for you')
                    self.query_one('#name', Input).focus()
                    return
                try:
                    d = self._target_dir(self.query_one('#name', Input).value.strip())
                except ValueError as e:
                    self.query_one('#error', Static).update(f'error: {e}')
                    return
                if os.path.isfile(os.path.join(d, 'project.json')):
                    # an existing project is opened, never refused as 'already exists'; Continue
                    # goes on once it is ACTIVE — an older project's upgrade may run in a worker
                    self.query_one('#error', Static).update('')
                    try:
                        self._load_project(d, then=lambda: self.app.push_screen(MenuScreen()))
                    except (ValueError, FileNotFoundError, OSError) as e:
                        self.query_one('#error', Static).update(f'error: {e}')
                    return
                self.on_action('create')
                if not getattr(self.app, 'project_dir', None):
                    return  # create failed and already showed why in #error
            self.app.push_screen(MenuScreen())
            return
        err = self.query_one('#error', Static)
        err.update('')
        status = self.query_one('#status', Static)
        try:
            if action_id == 'root':
                root = config.set_projects_root(self.query_one('#root', Input).value)
                status.update(f'projects folder: {root}')
                self.refresh_picker()
                return
            if action_id == 'format':
                self._apply_format()
                return
            name = self.query_one('#name', Input).value.strip()
            d = self._target_dir(name)
            aspect, fps, res = self._format_values()
            project_mod.resolution_for(aspect, res)  # refuse a bad combination BEFORE anything is written
            if not name:
                name = os.path.basename(d)
            if action_id in ('create', 'sample'):
                if os.path.isfile(os.path.join(d, 'project.json')):
                    raise ValueError(f"project '{name}' already exists — select it in the list to load it")
                if action_id == 'sample':
                    shutil.copytree(SAMPLE_DIR, d)  # FLAG F2
                else:
                    os.makedirs(d, exist_ok=True)
                project_mod.save(d, project_mod.default_project(name, aspect=aspect, fps=fps, resolution=res))
                self._load_project(d)
                status.update(f'created {name} ({d})')
                self.refresh_picker()
                return
            # load from a directory (possibly outside the root)
            self._load_project(d)
        except (ValueError, FileNotFoundError, OSError) as e:
            err.update(f'error: {e}')
