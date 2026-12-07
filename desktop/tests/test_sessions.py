"""Working-tree discovery never changes the user's repository or branches."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from desktop.sessions import WorkspaceScope, workspace_scope


class WorkspaceScopeTests(unittest.TestCase):
    def test_overlapping_folders_and_shared_gitdir_conflict(self):
        self.assertTrue(WorkspaceScope('/tmp/project').overlaps(WorkspaceScope('/tmp/project/sub')))
        self.assertFalse(WorkspaceScope('/tmp/one').overlaps(WorkspaceScope('/tmp/two')))
        self.assertTrue(WorkspaceScope('/tmp/one', 'same').overlaps(WorkspaceScope('/tmp/two', 'same')))

    def test_canonical_alias_and_unverifiable_git_fail_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            self.assertEqual(workspace_scope(path).root, os.path.normcase(str(path.resolve())))
            (path / '.git').mkdir()
            with patch('desktop.sessions.subprocess.run', side_effect=FileNotFoundError):
                with self.assertRaises(ValueError):
                    workspace_scope(path)

    @unittest.skipUnless(shutil.which('git'), 'Git is unavailable')
    def test_nested_folders_share_root_and_existing_worktrees_are_distinct(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            repo, worktree = root/'repo', root/'worktree'
            repo.mkdir()
            def git(*args):
                subprocess.run(['git', '-C', str(repo), *args], check=True, capture_output=True)
            git('init')
            git('-c','user.name=Test','-c','user.email=test@example.invalid','commit','--allow-empty','-m','test')
            git('worktree','add','-b','isolated-test',str(worktree))
            (repo/'a').mkdir()
            (repo/'b').mkdir()
            a, b, isolated = workspace_scope(repo/'a'), workspace_scope(repo/'b'), workspace_scope(worktree)
            self.assertEqual(a.root, b.root)
            self.assertTrue(a.overlaps(b))
            self.assertEqual(a.common_dir, isolated.common_dir)
            self.assertNotEqual(a.git_dir, isolated.git_dir)
            self.assertFalse(a.overlaps(isolated))
            alias = root/'alias'
            try:
                alias.symlink_to(repo, target_is_directory=True)
            except OSError:
                return
            self.assertEqual(workspace_scope(alias), workspace_scope(repo))
