"""Recovery contracts: checkpoints, stale jobs, changed drafts and duplicate requests."""
import io
import json
import struct
import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from uuid import UUID, uuid4
from unittest.mock import patch

from fastapi import BackgroundTasks
from fastapi.testclient import TestClient
from voice_take.api import application as main
from voice_take.repositories.take_repository import Store


class GenerationRecoveryTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.store = Store(Path(self.folder.name))
        self.project_id = uuid4().hex
        self.scenes = [{'text': f'Line {i + 1}.', 'style': 'conversational'} for i in range(5)]
        self.body = {'project_id': self.project_id, 'voice_id': 'clear-narrator', 'language': 'en', 'scenes': self.scenes}
        # Resolve to an installed demo catalog ID without a neural dependency.
        self.body['voice_id'] = main.DEFAULT_DEMO_VOICE
        self.calls = []
        self.failure_at = None
        self.context = []
        for context in (patch.object(main, 'store', self.store), patch.object(main, 'mode', 'demo'),
                        patch.object(main, 'generation_engine_identity', return_value='test-engine-v1'),
                        patch.object(main, 'render_segment', side_effect=self.segment)):
            context.start()
            self.addCleanup(context.stop)
        self.client_context = TestClient(main.app, base_url='http://127.0.0.1:8000', headers={'Origin': 'http://127.0.0.1:5173'})
        self.client = self.client_context.__enter__()
        self.addCleanup(self.client_context.__exit__, None, None, None)

    def segment(self, take, index, voice, aliases):
        if index == self.failure_at:
            raise ValueError('Test interruption')
        self.calls.append(index)
        take['scenes'][index].update(leading_frames=0, spoken_frames=1000, trailing_frames=0)
        return struct.pack('<h', 100 + index) * 1000

    def failed_job(self, at=3):
        self.failure_at = at
        response = self.client.post('/api/takes', json=self.body)
        self.assertEqual(response.status_code, 202, response.text)
        job_id = response.json()['id']
        result = self.client.get('/api/takes/' + job_id).json()
        self.assertEqual(result['status'], 'failed')
        self.assertEqual(result['progress']['completed'], at)
        self.failure_at = None
        self.calls.clear()
        return job_id

    def resume(self, job_id, body=None):
        response = self.client.post(f'/api/takes/{job_id}/resume', json=body or self.body)
        self.assertEqual(response.status_code, 202, response.text)
        take = self.client.get('/api/takes/' + job_id).json()
        self.assertEqual(take['status'], 'ready', take)
        return take

    def test_reuses_completed_audio_and_exports_every_line_in_order(self):
        job_id = self.failed_job()
        before = (self.store.root / job_id / '0.pcm').read_bytes()
        result = self.resume(job_id)
        self.assertEqual(self.calls, [3, 4])
        self.assertEqual(result['progress']['completed'], 5)
        self.assertEqual(before, (self.store.root / job_id / '0.pcm').read_bytes())
        self.assertNotIn('recovery', result)
        self.assertNotIn('voice_id', result)
        audio = self.client.get(f'/api/takes/{job_id}/files/narration.wav').content
        with wave.open(io.BytesIO(audio)) as reader:
            self.assertEqual(reader.getnframes(), 5000)
            for i in range(5):
                self.assertEqual(reader.readframes(1000), struct.pack('<h', 100 + i) * 1000)
        srt = self.client.get(f'/api/takes/{job_id}/files/captions.srt').text
        self.assertEqual(srt.count(' --> '), 5)
        self.assertEqual([line for line in srt.splitlines() if line.startswith('Line ')], [s['text'] for s in self.scenes])
        self.assertEqual(self.client.get(f'/api/takes/{job_id}/files/narration.mp3').status_code, 200)

    def test_missing_and_same_length_corrupt_files_are_regenerated(self):
        job_id = self.failed_job()
        (self.store.root / job_id / '0.pcm').unlink()
        (self.store.root / job_id / '1.pcm').write_bytes(b'\x00\x00' * 1000)
        self.resume(job_id)
        self.assertEqual(self.calls, [0, 1, 3, 4])

    def test_changed_text_invalidates_neighbour_context(self):
        job_id = self.failed_job(at=4)
        body = {**self.body, 'scenes': [dict(s) for s in self.scenes]}
        body['scenes'][1]['text'] = 'Changed second line.'
        self.resume(job_id, body)
        self.assertEqual(self.calls, [0, 1, 2, 4])

    def test_next_line_pause_change_invalidates_previous_trim_context(self):
        job_id = self.failed_job(at=4)
        body = {**self.body, 'scenes': [dict(s) for s in self.scenes]}
        body['scenes'][1]['pause_before_ms'] = 400
        self.resume(job_id, body)
        self.assertEqual(self.calls, [0, 1, 2, 4])

    def test_changed_settings_or_dictionary_invalidates_all_audio(self):
        for setting in ['segment_gap_ms', 'pronunciation', 'engine', 'voice']:
            with self.subTest(setting=setting):
                self.body['request_id'] = uuid4().hex
                job_id = self.failed_job(at=2)
                body = dict(self.body)
                if setting == 'segment_gap_ms':
                    body[setting] = 400
                elif setting == 'pronunciation':
                    self.store.update('pronunciations:shared', {'line': 'lyne'})
                elif setting == 'engine':
                    main.generation_engine_identity.return_value = 'test-engine-v2'
                else:
                    body['voice_id'] = next(v for v in main.DEMO_VOICES if v != main.DEFAULT_DEMO_VOICE)
                self.resume(job_id, body)
                self.assertEqual(self.calls, list(range(5)))
                self.store.update('pronunciations:shared', {})
                main.generation_engine_identity.return_value = 'test-engine-v1'

    def test_duplicate_resume_and_create_do_not_schedule_another_worker(self):
        job_id = self.failed_job()
        background = BackgroundTasks()
        body = main.Generation(**self.body)
        first = main.resume_take(UUID(job_id), body, background)
        try:
            duplicate_background = BackgroundTasks()
            duplicate = main.resume_take(UUID(job_id), body, duplicate_background)
            self.assertEqual(first['id'], duplicate['id'])
            self.assertEqual(duplicate_background.tasks, [])
        finally:
            task = background.tasks[0]
            task.func(*task.args, **task.kwargs)
        self.assertEqual(self.calls, [3, 4])
        # A repeated resume after completion is also a no-op.
        self.resume(job_id)
        self.assertEqual(self.calls, [3, 4])
        background = BackgroundTasks()
        initial = main.generate(main.Generation(**{**self.body, 'request_id': uuid4().hex}), background)
        try:
            other = BackgroundTasks()
            duplicate = main.generate(main.Generation(**self.body), other)
            self.assertEqual(initial['id'], duplicate['id'])
            self.assertEqual(other.tasks, [])
        finally:
            task = background.tasks[0]
            task.func(*task.args, **task.kwargs)

    def test_idempotency_key_and_project_reconnection(self):
        body = {**self.body, 'request_id': uuid4().hex}
        one = self.client.post('/api/takes', json=body).json()
        two = self.client.post('/api/takes', json=body).json()
        self.assertEqual(one['id'], two['id'])
        self.assertEqual(self.calls, list(range(5)))
        job = self.client.get(f'/api/projects/{self.project_id}/job').json()
        self.assertEqual(job['id'], one['id'])
        self.assertEqual(job['status'], 'ready')
        changed = {**body, 'segment_gap_ms': 200}
        self.assertEqual(self.client.post('/api/takes', json=changed).status_code, 409)

    def test_stale_running_job_recovers_only_on_user_action(self):
        job_id = self.failed_job(at=2)
        take = self.store.get(job_id)
        take['status'] = 'running'
        self.store.save(take)
        self.store.initialize()
        recovered = self.client.get('/api/takes/' + job_id).json()
        self.assertEqual(recovered['status'], 'interrupted')
        self.assertEqual(self.calls, [])
        self.resume(job_id)
        self.assertEqual(self.calls, [2, 3, 4])

    def test_process_exit_keeps_committed_lines_and_releases_owner_lock(self):
        # Actual child-process exit during the third line; no exception cleanup can run.
        folder = str(self.store.root / 'child-store')
        script = '''
import os, sys
from pathlib import Path
from fastapi import BackgroundTasks
from voice_take.api import application as main
from voice_take.repositories.take_repository import Store
main.store = Store(Path(sys.argv[1]))
main.generation_engine_identity = lambda _: 'test-engine-v1'
def segment(take, index, voice, aliases):
    if index == 2: os._exit(23)
    take['scenes'][index].update(leading_frames=0, spoken_frames=1000, trailing_frames=0)
    return b'\\x64\\x00' * 1000
main.render_segment = segment
with main.store.owner():
    main.store.initialize()
    bg = BackgroundTasks()
    main.queue([main.Scene(text=f'Line {i + 1}.', style='conversational').model_dump() for i in range(5)], bg,
               selected_voice=main.DEFAULT_DEMO_VOICE, language='en', project_id=sys.argv[2])
    task = bg.tasks[0]
    task.func(*task.args, **task.kwargs)
'''
        result = subprocess.run([sys.executable, '-c', script, folder, self.project_id], capture_output=True, timeout=20)
        self.assertEqual(result.returncode, 23, result.stderr.decode())
        child_store = Store(Path(folder))
        with child_store.owner():
            child_store.initialize()
            take = child_store.latest_job(self.project_id)
            self.assertEqual(take['status'], 'interrupted')
            self.assertEqual(take['progress']['completed'], 2)
        with patch.object(main, 'store', child_store):
            resumed = self.resume(take['id'])
            self.assertEqual(resumed['progress']['completed'], 5)
            self.assertEqual(self.calls, [2, 3, 4])

    def test_explicit_and_implicit_numeric_defaults_reuse_audio(self):
        self.body['scenes'] = [main.Scene(**scene).model_dump() for scene in self.scenes]
        self.body['scenes'] = [dict(scene, gain_db=0.0) for scene in self.body['scenes']]
        job_id = self.failed_job(at=2)
        body = {**self.body, 'scenes': self.scenes}
        self.resume(job_id, body)
        self.assertEqual(self.calls, [2, 3, 4])

    def test_interrupted_retake_preserves_source_audio_and_rejects_global_changes(self):
        initial = self.client.post('/api/takes', json=self.body).json()
        self.failure_at = 3
        changed_scene = {**self.scenes[3], 'text': 'Changed fourth line.'}
        retake = self.client.post(f"/api/takes/{initial['id']}/retakes", json={
            'index': 3, 'scene': changed_scene, 'keep_timing': False}).json()
        failed = self.client.get('/api/takes/' + retake['id']).json()
        self.assertEqual(failed['status'], 'failed')
        body = {**self.body, 'scenes': failed['scenes']}
        denied = self.client.post(f"/api/takes/{retake['id']}/resume", json={**body, 'segment_gap_ms': 400})
        self.assertEqual(denied.status_code, 409)
        self.failure_at = None
        self.calls.clear()
        result = self.resume(retake['id'], body)
        self.assertEqual(self.calls, [3])
        self.assertEqual(result['scenes'][3]['text'], changed_scene['text'])
        self.assertEqual((self.store.root / initial['id'] / '0.pcm').read_bytes(),
                         (self.store.root / retake['id'] / '0.pcm').read_bytes())

    def test_second_owner_is_rejected(self):
        result = subprocess.run([sys.executable, '-c',
            'from voice_take.repositories.take_repository import Store; from pathlib import Path; import sys\nwith Store(Path(sys.argv[1])).owner(): pass',
            str(self.store.root)], capture_output=True, timeout=10)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b'already owns', result.stderr)
