"""Optional cloning contracts use deterministic audio, not claimed model-quality scores."""
from array import array
import hashlib
import io
import math
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4
import wave

from fastapi.testclient import TestClient
from voice_take.api import application as main
from voice_take.repositories.take_repository import Store
from voice_take.voice_cloning.reference_audio import analyze_pcm, write_wav
from voice_take.voice_cloning.service import voice_cloning_service


def sample_wav(seconds=31, clipped=False):
    pcm = array('h', (32767 if clipped else int(5000*math.sin(i*0.13)) for i in range(16000*seconds))).tobytes()
    output = io.BytesIO()
    with wave.open(output, 'wb') as audio:
        audio.setparams((1,2,16000,0,'NONE','not compressed'))
        audio.writeframes(pcm)
    return output.getvalue()


class LocalVoiceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reference = sample_wav()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = Store(Path(self.temp.name))
        context = patch.object(main, 'store', self.store)
        context.start()
        self.addCleanup(context.stop)
        self.service = voice_cloning_service(self.store.root)
        self.fake = Mock(enabled=True)
        self.fake.status.return_value = {'enabled':True,'configured':True,'engine':'VoxCPM2','message':'Test adapter'}
        self.fake.identity.return_value = 'test-model-v1'
        self.pcm = array('h', (int(4000*math.sin(i*0.12)) for i in range(12000))).tobytes()
        def generate(text, reference, output):
            write_wav(output, self.pcm, 48000)
            return self.pcm, 48000
        self.fake.generate.side_effect = generate
        self.service.engine = self.fake
        client = TestClient(main.app, base_url='http://127.0.0.1:8000', headers={'Origin':'http://127.0.0.1:5173'})
        self.client = client.__enter__()
        self.addCleanup(client.__exit__,None,None,None)

    def upload(self, data=None, consent='true'):
        return self.client.post('/api/local-voices', data={'name':'My narration','language':'hi','consent':consent},
                                files={'audio':('voice.wav',self.reference if data is None else data,'audio/wav')})

    def ready_voice(self):
        uploaded = self.upload()
        self.assertEqual(uploaded.status_code,201,uploaded.text)
        profile = uploaded.json()
        preview = self.client.post('/api/local-voices/'+profile['id']+'/preview',json={'text':'आरव कमरे की तरफ बढ़ा।','language':'hi'})
        self.assertEqual(preview.status_code,200,preview.text)
        saved = self.client.post('/api/local-voices/'+profile['id']+'/approve',json={'preview_id':preview.json()['preview']['id'],'similarity_confirmed':True})
        self.assertEqual(saved.status_code,200,saved.text)
        return saved.json(), 'local_'+profile['id']

    def test_upload_consent_decoding_and_quality_boundaries(self):
        self.assertEqual(self.upload(consent='false').status_code,422)
        self.assertEqual(self.upload(sample_wav(1)).status_code,422)
        self.assertEqual(self.upload(b'not audio').status_code,422)
        self.assertEqual(self.upload(sample_wav(31,clipped=True)).status_code,422)
        with self.assertRaisesRegex(ValueError,'Too little clear speech'):
            analyze_pcm(bytes(31*16000*2))
        self.assertEqual(len(self.service.repository.list()),0)

    def test_preview_approval_catalog_and_private_file_routes(self):
        profile, voice = self.ready_voice()
        self.assertEqual(profile['state'],'ready')
        self.assertEqual(profile['quality']['reference_seconds'],12)
        self.assertIn(voice,[v['id'] for v in self.client.get('/api/voices').json()['voices']])
        self.assertEqual(self.client.get('/api/local-voices/'+profile['id']+'/files/preview.wav').status_code,200)
        self.assertEqual(self.client.get('/api/local-voices/'+profile['id']+'/files/profile.json').status_code,422)
        reloaded = type(self.service.repository)(self.store.root).read(profile['id'])
        self.assertEqual(reloaded['state'],'ready')
        self.assertNotIn('reference_sha256',profile)

    def test_unreviewed_or_changed_preview_cannot_be_selected(self):
        profile = self.upload().json()
        url = '/api/local-voices/'+profile['id']
        self.assertEqual(self.client.post(url+'/approve',json={'preview_id':uuid4().hex,'similarity_confirmed':True}).status_code,422)
        generated = self.client.post('/api/takes',json={'voice_id':'local_'+profile['id'],'language':'hi','scenes':[{'text':'एक नई कहानी।'}]})
        self.assertEqual(generated.status_code,422)
        self.assertEqual(self.fake.generate.call_count,0)
        self.client.post(url+'/preview',json={'text':'एक नई कहानी शुरू हुई।','language':'hi'})
        self.fake.identity.return_value = 'test-model-v2'
        current = self.service.repository.read(profile['id'])
        self.assertEqual(self.client.post(url+'/approve',json={'preview_id':current['preview']['id'],'similarity_confirmed':True}).status_code,422)

    def test_failure_retry_missing_reference_and_operation_lock(self):
        profile = self.upload().json()
        url = '/api/local-voices/'+profile['id']+'/preview'
        self.fake.generate.side_effect = ValueError('Test worker failure')
        self.assertEqual(self.client.post(url,json={'text':'यह एक test preview है।','language':'hinglish'}).status_code,422)
        self.assertEqual(self.service.repository.read(profile['id'])['state'],'draft')
        self.assertTrue(self.service.repository.read(profile['id'])['error'])
        main.generation_lock.acquire()
        try:
            self.assertEqual(self.client.post(url,json={'text':'A new preview.','language':'en'}).status_code,409)
        finally:
            main.generation_lock.release()
        reference = self.service.repository.folder(profile['id'])/'reference.wav'
        reference.write_bytes(b'corrupt')
        self.assertEqual(self.client.post(url,json={'text':'A new preview.','language':'en'}).status_code,422)

    def test_generation_retake_export_and_delete_preserve_completed_take(self):
        profile, voice = self.ready_voice()
        body = {'voice_id':voice,'language':'hinglish','project_id':uuid4().hex,
                'scenes':[{'text':'आरव ने bedroom का door खोला।','pause_before_ms':400},{'text':'Who is there?'}]}
        response = self.client.post('/api/takes',json=body)
        self.assertEqual(response.status_code,202,response.text)
        take_id = response.json()['id']
        take = self.client.get('/api/takes/'+take_id).json()
        self.assertEqual(take['status'],'ready',take)
        self.assertEqual(take['voice_name'],profile['name'])
        self.assertEqual([s['text'] for s in take['scenes']],[s['text'] for s in body['scenes']])
        for filename in ('narration.wav','narration.mp3','captions.srt'):
            self.assertEqual(self.client.get(f'/api/takes/{take_id}/files/{filename}').status_code,200)
        retake = self.client.post(f'/api/takes/{take_id}/retakes',json={'index':1,'scene':{'text':'तुम कौन हो?'},'keep_timing':False})
        self.assertEqual(retake.status_code,202,retake.text)
        self.assertEqual(self.client.get('/api/takes/'+retake.json()['id']).json()['status'],'ready')
        original = self.client.get(f'/api/takes/{take_id}/files/narration.wav').content
        self.assertEqual(self.client.delete('/api/local-voices/'+profile['id']).status_code,204)
        self.assertNotIn(voice,[v['id'] for v in self.client.get('/api/voices').json()['voices']])
        self.assertEqual(self.client.get(f'/api/takes/{take_id}/files/narration.wav').content,original)
        self.assertEqual(self.client.post('/api/takes',json=body).status_code,422)

    def test_reference_integrity_changes_identity_and_rejects_corruption(self):
        profile, voice = self.ready_voice()
        original = main.take_engine_identity(voice)
        self.fake.identity.return_value = 'test-model-v2'
        with self.assertRaisesRegex(Exception,'model changed'):
            main.take_engine_identity(voice)
        self.fake.identity.return_value = 'test-model-v1'
        self.assertEqual(original,main.take_engine_identity(voice))
        reference = self.service.repository.folder(profile['id'])/'reference.wav'
        write_wav(reference, bytes(12*16000*2))
        with self.assertRaisesRegex(ValueError,'changed'):
            self.service.ready_profile(voice)

    def test_new_preview_requires_new_approval_and_corrupt_preview_is_rejected(self):
        profile,voice=self.ready_voice()
        original=self.service.repository.read(profile['id'])['reference_sha256']
        url='/api/local-voices/'+profile['id']
        preview=self.client.post(url+'/preview',json={'text':'A fresh sentence to compare.','language':'en'})
        self.assertEqual(preview.status_code,200,preview.text)
        self.assertEqual(preview.json()['state'],'previewed')
        self.assertNotIn(voice,[v['id'] for v in self.client.get('/api/voices').json()['voices']])
        self.assertEqual(self.service.repository.read(profile['id'])['reference_sha256'],original)
        (self.service.repository.folder(profile['id'])/'preview.wav').write_bytes(b'broken')
        approval=self.client.post(url+'/approve',json={'preview_id':preview.json()['preview']['id'],'similarity_confirmed':True})
        self.assertEqual(approval.status_code,422)

    def test_stale_preview_recovers_and_leading_silence_is_not_the_reference(self):
        from voice_take.voice_cloning.service import VoiceCloningService
        profile=self.upload().json()
        stored=self.service.repository.read(profile['id'])
        stored['state']='previewing'
        self.service.repository.save(stored)
        restarted=VoiceCloningService(self.store.root)
        self.assertEqual(restarted.repository.read(profile['id'])['state'],'draft')
        pcm=bytes(12*16000*2)+array('h',(int(5000*math.sin(i*.13)) for i in range(30*16000))).tobytes()
        quality,excerpt=analyze_pcm(pcm)
        self.assertGreaterEqual(quality['reference_start'],12)
        self.assertTrue(any(excerpt))

    def test_interrupted_clone_job_reuses_completed_line_after_resume(self):
        profile,voice=self.ready_voice()
        generate=self.fake.generate.side_effect
        calls=[]
        failure=[True]
        def interrupted(text,reference,output):
            calls.append(text)
            if text=='Second line.' and failure[0]:
                raise ValueError('Test interrupted clone')
            return generate(text,reference,output)
        self.fake.generate.side_effect=interrupted
        body={'voice_id':voice,'language':'en','project_id':uuid4().hex,
              'scenes':[{'text':'First line.'},{'text':'Second line.'},{'text':'Third line.'}]}
        queued=self.client.post('/api/takes',json=body)
        self.assertEqual(queued.status_code,202,queued.text)
        take_id=queued.json()['id']
        take=self.client.get('/api/takes/'+take_id).json()
        self.assertEqual((take['status'],take['progress']['completed']),('failed',1))
        completed=self.store.root/take_id/'0.pcm'
        original_hash=hashlib.sha256(completed.read_bytes()).hexdigest()
        calls.clear()
        failure[0]=False
        resumed=self.client.post('/api/takes/'+take_id+'/resume',json=body)
        self.assertEqual(resumed.status_code,202,resumed.text)
        self.assertEqual(calls,['Second line.','Third line.'])
        self.assertEqual(self.client.get('/api/takes/'+take_id).json()['status'],'ready')
        self.assertEqual(hashlib.sha256(completed.read_bytes()).hexdigest(),original_hash)
