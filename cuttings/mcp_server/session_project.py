"""The current project, its folder and its manifest."""

import datetime
import json
import os
import re

from mcp.server.mcpserver.exceptions import ToolError

from cuttings.mcp_server import app, config, dimensions, result_store, state, transcripts


class ProjectMixin:
    """The current project, its folder and its manifest."""

    @property
    def project(self):
        """The project of this call (project=... of a tool, or of the job or pool task), else the current one."""
        return getattr(state.current_call, 'project', None) or self._project

    @project.setter
    def project(self, value):
        self._project = value

    def starting_project(self):
        """(project, why): CUTTINGS_PROJECT when set, else the project used last (a reconnect starts where the
        last session stopped), else 'default'."""
        chosen = self.images.sanitize_filename(os.environ.get('CUTTINGS_PROJECT', '').strip())
        if chosen:
            return chosen, 'set by CUTTINGS_PROJECT'
        try:
            with open(os.path.join(self.projects, self.LAST_PROJECT), encoding='utf-8') as f:
                last = self.images.sanitize_filename(f.read().strip())
            if last and os.path.isdir(os.path.join(self.projects, last)):
                return last, 'the project used last'
        except (IOError, OSError):
            pass
        # no saved choice (e.g. the first start after an update): the project worked in most recently
        recent = self.most_recent_project()
        if recent:
            return recent, 'the project changed most recently (no saved choice)'
        return 'default', 'default'

    def most_recent_project(self):
        """The project whose manifest or notes changed last, or None."""
        newest = None
        try:
            names = os.listdir(self.projects)
        except OSError:
            return None
        for name in names:
            for file in ('manifest.json', 'notes.md'):
                path = os.path.join(self.projects, name, file)
                try:
                    changed = os.path.getmtime(path)
                except OSError:
                    continue
                if newest is None or changed > newest[0]:
                    newest = (changed, name)
        return newest[1] if newest else None

    def remember_project(self):
        self.remembered = self._project
        try:
            os.makedirs(self.projects, exist_ok=True)
            transcripts.write_text(os.path.join(self.projects, self.LAST_PROJECT), self._project + '\n')
        except (IOError, OSError):
            pass

    def project_dir(self, sub=None, project=None):
        base = os.path.join(self.projects, project or self.project)
        path = os.path.join(base, sub) if sub else base
        os.makedirs(path, exist_ok=True)
        return path

    def manifest_path(self, project=None):
        return os.path.join(self.project_dir(project=project), 'manifest.json')

    def manifest(self, project=None):
        try:
            with open(self.manifest_path(project), encoding='utf-8') as f:
                entries = json.load(f)
            return entries if isinstance(entries, list) else []
        except (IOError, OSError, ValueError):
            return []

    def add_to_manifest(self, entry, project=None):
        dimensions.stamp(entry)      # width, height, orientation of every file
        entry['added'] = datetime.datetime.now().isoformat(timespec='seconds')
        self.change_manifest(lambda entries: entries + [entry], project)
        if (project or self.project) == self._project and self.remembered != self._project:
            self.remember_project()  # the project being worked in is the one to come back to

    def change_manifest(self, change, project=None):
        """Apply change(entries) -> new entries to the manifest, under the files lock, written atomically."""
        with self.files_lock:
            path = self.manifest_path(project)
            entries = []
            if os.path.exists(path):
                try:
                    with open(path, encoding='utf-8') as f:
                        entries = json.load(f)
                    if not isinstance(entries, list):
                        raise ValueError('not a list')
                except (IOError, OSError, ValueError):
                    # never overwrite a damaged manifest: keep it next to the new one
                    backup = path[:-5] + '.damaged-%s.json' % datetime.datetime.now().strftime('%Y%m%d-%H%M%S')
                    os.replace(path, backup)
                    entries = []
            entries = change(entries)
            temp = path + '.part'
            text = json.dumps(entries, indent=2, ensure_ascii=False, default=app.json_default)  # fails before writing
            with open(temp, 'w', encoding='utf-8') as f:
                f.write(text)
            os.replace(temp, path)
            return entries

    def new_id(self, kind, record):
        with self.ids_lock:
            self.counters[kind] = self.counters.get(kind, 0) + 1
            record['id'] = '%s-%s%d' % (kind, self.tag, self.counters[kind])
            self.results[record['id']] = record
        return record['id']

    def result(self, id_or_url):
        if id_or_url in self.results:
            return self.results[id_or_url]
        kept = result_store.restore(id_or_url)   # a result of an earlier run, or named by its address
        if kept is not None:
            return kept
        if re.match(r'^(img|vid|news|post)-[a-z]*\d+$', id_or_url or ''):
            raise ToolError('Unknown id %s: it is not among the results kept in project %s (ids come from '
                            'search_*; results() lists the ones kept): search again, or pass the address.'
                            % (id_or_url, self.project))
        return None

    def next_number(self, folder):
        """A file number nobody else is using, also while a parallel download is still writing."""
        with self.files_lock:
            number = max(self.images.next_free_number(folder), self.reserved.get(folder, 0) + 1)
            self.reserved[folder] = number
            return number

    def release_number(self, folder, number):
        """A download or capture that failed gives its number back, so the files stay 1, 2, 3 (not 1, 3)."""
        with self.files_lock:
            if self.reserved.get(folder) == number:
                self.reserved[folder] = number - 1

    def remember(self, store, key, value):
        """Keep value in a bounded cache (the oldest entries go first)."""
        store[key] = value
        while len(store) > config.KEEP_CACHED:
            store.pop(next(iter(store)))
