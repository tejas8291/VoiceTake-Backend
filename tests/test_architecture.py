"""Regression checks for module moves that affect startup and checkpoint safety."""
import ast
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from voice_take.api.application import app
from voice_take.generation import checkpoints
from voice_take.main import app as entrypoint_app


class ArchitectureTest(unittest.TestCase):
    def test_documented_entrypoint_exports_the_existing_application(self):
        self.assertIs(entrypoint_app, app)

    def test_engine_identity_tracks_all_relocated_sources(self):
        paths = []

        def record_source(path, size, modified):
            source = Path(path)
            self.assertTrue(source.is_file())
            paths.append(source)
            return 'source-digest'

        with tempfile.TemporaryDirectory() as folder:
            with patch.object(checkpoints, 'file_digest', side_effect=record_source):
                checkpoints.generation_engine_identity(Path(folder))
        self.assertEqual(len(paths), 8)
        self.assertIn('services/kokoro.py', {p.relative_to(p.parents[1]).as_posix() for p in paths})

    def test_synthesis_source_change_invalidates_engine_identity(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for relative in ('generation/checkpoints.py', 'api/application.py', 'schemas/requests.py',
                             'services/speech.py', 'services/kokoro.py', 'services/english.py', 'audio/processing.py', 'domain/voices.py'):
                source = root / relative
                source.parent.mkdir(parents=True, exist_ok=True)
                source.write_text('original source')
            with patch.object(checkpoints, '__file__', str(root / 'generation/checkpoints.py')):
                original = checkpoints.generation_engine_identity(root / 'models')
                self.assertEqual(original, checkpoints.generation_engine_identity(root / 'models'))
                (root / 'services/english.py').write_text('changed synthesis source')
                self.assertNotEqual(original, checkpoints.generation_engine_identity(root / 'models'))

    def test_lower_layers_do_not_import_api_handlers(self):
        package = Path(checkpoints.__file__).resolve().parents[1]
        for layer in ('schemas', 'domain', 'services', 'audio', 'generation', 'repositories'):
            for source in (package / layer).rglob('*.py'):
                tree = ast.parse(source.read_text())
                for node in ast.walk(tree):
                    if isinstance(node, ast.ImportFrom):
                        self.assertFalse((node.module or '').startswith(('voice_take.api', 'voice_take.main')),
                                         f'{source}: lower layer imports API state')
                    elif isinstance(node, ast.Import):
                        self.assertFalse(any(alias.name.startswith(('voice_take.api', 'voice_take.main'))
                                             for alias in node.names),
                                         f'{source}: lower layer imports API state')
