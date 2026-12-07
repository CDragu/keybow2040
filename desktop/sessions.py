"""Per-conversation runtimes and read-only working-tree discovery for W3."""
from dataclasses import dataclass
import os
from pathlib import Path
import subprocess
from uuid import uuid4

from desktop.codex_backend import CodexBackend
from desktop.core import Phase, SessionController
from desktop.history import canonical_directory
from desktop.simulator import SimulatedCodex


@dataclass(frozen=True)
class WorkspaceScope:
    root: str
    git_dir: str | None = None
    common_dir: str | None = None

    def overlaps(self, other):
        a, b = Path(self.root), Path(other.root)
        return (a == b or a in b.parents or b in a.parents or
                bool(self.git_dir and self.git_dir == other.git_dir))


def workspace_scope(directory):
    """Resolve nested project folders to a verified Git working-tree root.

    Distinct linked worktrees may share common_dir, but must have distinct roots
    and git_dir. Never create a worktree, change a branch, or run a shell.
    """
    path = Path(canonical_directory(directory))
    has_git = any((parent / '.git').exists() for parent in (path, *path.parents))
    env = {key: value for key, value in os.environ.items()
           if key not in ('GIT_DIR', 'GIT_WORK_TREE', 'GIT_COMMON_DIR', 'GIT_INDEX_FILE',
                          'GIT_CEILING_DIRECTORIES', 'GIT_DISCOVERY_ACROSS_FILESYSTEM')}
    try:
        result = subprocess.run(
            ['git', '--no-optional-locks', '-C', str(path), 'rev-parse',
             '--path-format=absolute', '--show-toplevel', '--absolute-git-dir', '--git-common-dir'],
            capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=3,
            env=env, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    except (OSError, subprocess.TimeoutExpired) as exc:
        if has_git:
            raise ValueError('Cannot verify the Git working tree. Stop conflicting work or check Git availability.') from exc
        return WorkspaceScope(str(path))
    if result.returncode:
        if has_git:
            raise ValueError('Cannot verify the Git working tree. Check its .git metadata before starting.')
        return WorkspaceScope(str(path))
    lines = result.stdout.strip().splitlines()
    if len(lines) != 3:
        raise ValueError('Git returned an unsupported working-tree description.')
    roots = [os.path.normcase(str(Path(line).resolve())) for line in lines]
    if not all(Path(root).is_dir() for root in roots):
        raise ValueError('Git working-tree metadata is unavailable.')
    return WorkspaceScope(*roots)


class SessionRuntime:
    def __init__(self, chat_id, project, mode, *, audit=None, command=None, process_factory=None):
        self.chat_id = chat_id
        self.session = SessionController(project, identity=f'{chat_id or "debug"}:{uuid4().hex}')
        self.mode = mode
        self.simulator = SimulatedCodex(self.session)
        kwargs = {'process_factory': process_factory} if process_factory else {}
        self.real = CodexBackend(self.session, command=command, audit=audit, **kwargs)
        self.active_turn = None
        self.saved_thread_id = None
        self.dirty = False
        self.sandbox = 'read-only'
        self.scope = None

    @property
    def busy(self):
        return (self.session.phase in (Phase.WORKING, Phase.APPROVAL)
                or self.real.inflight or bool(self.real.callbacks))


@dataclass(frozen=True)
class TurnTarget:
    runtime: SessionRuntime
    run_id: int
    generation: int
    turn_id: str | None
