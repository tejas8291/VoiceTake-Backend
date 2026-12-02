"""Immutable line restore integration tests with recognizable PCM fixtures."""
from contextlib import ExitStack
from copy import deepcopy
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4
import wave

from fastapi.testclient import TestClient
from voice_take.api import application as main
from voice_take.generation.checkpoints import save_line_checkpoint
from voice_take.services.speech import export_take
from voice_take.repositories.take_repository import Store


class LineHistoryTest(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        root = Path(self.stack.enter_context(tempfile.TemporaryDirectory()))
        self.store = Store(root)
        self.stack.enter_context(patch.object(main, 'store', self.store))
        self.client = self.stack.enter_context(TestClient(main.app, base_url='http://127.0.0.1:8000', headers={'Origin': 'http://127.0.0.1:5173'}))
        self.synthesize = self.stack.enter_context(patch.object(main.provider, 'generate', side_effect=AssertionError('Restore must not synthesize speech')))
        self.project_id = uuid4().hex
        self.base = self.saved_take(['पहला।', 'दूसरा।', 'तीसरा।'], [100, 200, 300])
        self.second = self.saved_take(['पहला नया।', 'दूसरा।', 'तीसरा।'], [300, 200, 300], parent=self.base)
        self.third = self.saved_take(['पहला नया।', 'दूसरा नया।', 'तीसरा।'], [300, 400, 300], parent=self.second)

    def saved_take(self, texts, lengths, parent=None, project_id=None):
        take = dict(id=uuid4().hex, status='ready', project_id=project_id or self.project_id,
                    provider='demo', voice_id='hindi-natural-male', language='hi', sample_rate=1000,
                    segment_gap_ms=0, scenes=[], recovery=dict(version=1, lines={}, aliases={}, engine='fixture',
                    signature=uuid4().hex, request_id=None, earlier_id=parent['id'] if parent else None))
        folder = self.store.root / take['id']
        folder.mkdir()
        clips = []
        for index, (text, frames) in enumerate(zip(texts, lengths)):
            scene = main.Scene(text=text).model_dump()
            scene.update(leading_frames=0, spoken_frames=frames, trailing_frames=0)
            take['scenes'].append(scene)
            marker = 1000 + sum(text.encode()) % 1000
            clips.append(struct.pack('<h', marker) * frames)
        for index, clip in enumerate(clips):
            save_line_checkpoint(folder, take, index, clip)
        take['duration'] = export_take(folder, take['scenes'], clips, 1000)
        self.store.save(take)
        return take

    def restore(self, take=None, source=None, index=0, keep_timing=False, request_id=None):
        return self.client.post(f"/api/takes/{(take or self.third)['id']}/segments/{index}/restore", json={
            'source_take_id': (source or self.base)['id'], 'keep_timing': keep_timing,
            'request_id': request_id or uuid4().hex})

    def clip(self, take, index):
        return (self.store.root / take['id'] / f'{index}.pcm').read_bytes()

    def test_history_deduplicates_unchanged_lines_and_scopes_ancestry(self):
        versions = self.client.get(f"/api/takes/{self.third['id']}/segments/0/history").json()['versions']
        self.assertEqual([v['take_id'] for v in versions], [self.third['id'], self.base['id']])
        self.assertTrue(versions[0]['current'])
        self.assertEqual(versions[1]['scene']['text'], 'पहला।')
        self.assertEqual(versions[1]['duration'], .1)
        original = self.client.get(f"/api/takes/{self.base['id']}/segments/0/history").json()['versions']
        self.assertEqual(len(original), 1)

    def test_restore_copies_one_line_exports_in_order_and_preserves_originals(self):
        original_files = {str(p): p.read_bytes() for p in self.store.root.glob('*/*') if p.is_file()}
        response = self.restore()
        self.assertEqual(response.status_code, 201, response.text)
        restored = response.json()
        self.assertNotEqual(restored['id'], self.third['id'])
        self.assertEqual([s['text'] for s in restored['scenes']], ['पहला।', 'दूसरा नया।', 'तीसरा।'])
        self.assertEqual(self.clip(restored, 0), self.clip(self.base, 0))
        for index in [1, 2]:
            self.assertEqual(self.clip(restored, index), self.clip(self.third, index))
        self.assertEqual(original_files, {path: Path(path).read_bytes() for path in original_files})
        with wave.open(str(self.store.root / restored['id'] / 'narration.wav')) as audio:
            self.assertEqual(audio.readframes(audio.getnframes()), b''.join(self.clip(restored, i) for i in range(3)))
        captions = self.client.get(f"/api/takes/{restored['id']}/files/captions.srt").text
        self.assertEqual(captions.count(' --> '), 3)
        self.assertIn('00:00:00,100 --> 00:00:00,500\nदूसरा नया।', captions)
        self.assertEqual(self.client.get(f"/api/projects/{self.project_id}/job").json()['id'], restored['id'])
        self.assertEqual(self.client.get(f"/api/takes/{restored['id']}/quality").json()['warnings'], [])
        mp3 = self.client.get(f"/api/takes/{restored['id']}/files/narration.mp3?download=true")
        self.assertEqual(mp3.status_code, 200)
        self.assertTrue(mp3.content)
        self.synthesize.assert_not_called()

    def test_fixed_timing_padding_and_longer_version_rejection(self):
        restored = self.restore(keep_timing=True).json()
        self.assertEqual(len(self.clip(restored, 0)), len(self.clip(self.third, 0)))
        self.assertEqual(self.clip(restored, 0), self.clip(self.base, 0) + bytes(400))
        captions = (self.store.root / restored['id'] / 'captions.srt').read_text()
        self.assertIn('00:00:00,300 --> 00:00:00,700\nदूसरा नया।', captions)
        short = self.saved_take(['छोटा।', 'दूसरा।', 'तीसरा।'], [50, 200, 300], parent=self.base)
        response = self.restore(take=short, keep_timing=True)
        self.assertEqual(response.status_code, 409)
        self.assertIn('longer', response.text)
        self.assertEqual(self.restore(take=short).status_code, 201)

    def test_a_restored_take_can_be_retaken_normally(self):
        restored = self.restore().json()

        def generated_line(take, index, *_):
            take['scenes'][index].update(leading_frames=0, spoken_frames=150, trailing_frames=0)
            return struct.pack('<h', 2200) * 150

        with patch.object(main, 'neural_voice_supported', return_value=True), patch.object(main, 'render_segment', side_effect=generated_line):
            response = self.client.post(f"/api/takes/{restored['id']}/retakes", json={
                'index': 1, 'scene': {'text': 'नया संवाद।'}, 'keep_timing': False})
        self.assertEqual(response.status_code, 202, response.text)
        retaken = self.client.get('/api/takes/' + response.json()['id']).json()
        self.assertEqual(retaken['status'], 'ready', retaken)
        self.assertEqual(self.clip(retaken, 0), self.clip(self.base, 0))
        self.assertEqual(self.clip(retaken, 2), self.clip(self.third, 2))
        self.synthesize.assert_not_called()

    def test_duplicate_requests_reuse_one_immutable_result(self):
        request_id = uuid4().hex
        first = self.restore(request_id=request_id).json()
        self.assertEqual(self.restore(request_id=request_id).json()['id'], first['id'])
        self.assertEqual(self.restore().json()['id'], first['id'])
        self.assertEqual(self.restore(index=1, request_id=request_id).status_code, 409)
        self.synthesize.assert_not_called()

    def test_concurrent_restore_is_locked_then_retry_reuses_result(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Event
        entered, release = Event(), Event()
        real_export = export_take

        def delayed_export(*args):
            entered.set()
            if not release.wait(5):
                raise OSError('Test export timed out')
            return real_export(*args)

        request_id = uuid4().hex
        with patch('voice_take.generation.line_history.export_take', side_effect=delayed_export), ThreadPoolExecutor(max_workers=1) as pool:
            pending = pool.submit(self.restore, request_id=request_id)
            try:
                self.assertTrue(entered.wait(3))
                self.assertEqual(self.restore(request_id=request_id).status_code, 409)
            finally:
                release.set()
            first = pending.result(timeout=3)
        self.assertEqual(first.status_code, 201)
        self.assertEqual(self.restore(request_id=request_id).json()['id'], first.json()['id'])

    def test_unrelated_take_and_project_rejected(self):
        for project_id in [self.project_id, uuid4().hex]:
            other = self.saved_take(['पहला।', 'दूसरा।', 'तीसरा।'], [100, 200, 300], project_id=project_id)
            self.assertEqual(self.restore(source=other).status_code, 409)
        for index in [-1, 3]:
            self.assertEqual(self.restore(index=index).status_code, 422)
        self.assertEqual(self.restore(take=self.base, source=self.base).status_code, 409)

    def test_missing_and_same_length_corrupt_source_are_unavailable(self):
        path = self.store.root / self.base['id'] / '0.pcm'
        for changed in [b'\x01\x00' * 100, None]:
            if changed is None:
                path.unlink()
            else:
                path.write_bytes(changed)
            history = self.client.get(f"/api/takes/{self.third['id']}/segments/0/history").json()['versions']
            self.assertFalse(history[-1]['available'])
            self.assertIn(self.restore().status_code, [409, 422])

    def test_missing_unaffected_line_blocks_restore(self):
        (self.store.root / self.third['id'] / '2.pcm').unlink()
        self.assertEqual(self.restore().status_code, 409)

    def test_restore_can_replace_a_missing_target_when_timing_is_unlocked(self):
        (self.store.root / self.third['id'] / '0.pcm').unlink()
        restored = self.restore().json()
        self.assertEqual(self.clip(restored, 0), self.clip(self.base, 0))

    def test_worker_lock_and_failed_export_preserve_takes(self):
        main.generation_lock.acquire()
        try:
            self.assertEqual(self.restore().status_code, 409)
        finally:
            main.generation_lock.release()
        previous = self.store.latest_job(self.project_id)['id']
        with patch('voice_take.generation.line_history.export_take', side_effect=OSError('disk full')):
            self.assertEqual(self.restore().status_code, 422)
        self.assertEqual(self.store.latest_job(self.project_id)['id'], previous)
        self.assertEqual(self.store.get(self.third['id']), self.third)

    def test_legacy_timing_and_cycle_fail_clearly(self):
        legacy = deepcopy(self.base)
        legacy['scenes'][0].pop('spoken_frames')
        self.store.save(legacy)
        self.assertEqual(self.restore().status_code, 409)
        cyclic = deepcopy(self.third)
        cyclic['recovery']['earlier_id'] = cyclic['id']
        self.store.save(cyclic)
        self.assertEqual(self.client.get(f"/api/takes/{cyclic['id']}/segments/0/history").status_code, 409)

    def test_restore_respects_total_text_limit(self):
        original = self.saved_take(['अ' * 500, 'ब'] + ['क' * 499] * 39, [10] * 41)
        changed = self.saved_take(['अ', 'ब' * 500] + ['क' * 499] * 39, [10] * 41, parent=original)
        response = self.restore(take=changed, source=original)
        self.assertEqual(response.status_code, 409)
        self.assertIn('20000', response.text)
