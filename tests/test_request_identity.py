"""A supplied request ID must be checked before signature-based deduplication."""
import tempfile
import unittest
from pathlib import Path
from voice_take.repositories.take_repository import Store

class RequestIdentityTest(unittest.TestCase):
    def test_older_request_id_conflict_cannot_be_hidden_by_newer_signature(self):
        with tempfile.TemporaryDirectory() as folder:
            store=Store(Path(folder));store.initialize()
            store.save({'id':'first','status':'ready','recovery':{'signature':'A','request_id':'request-A'}})
            store.save({'id':'second','status':'failed','recovery':{'signature':'B','request_id':'request-B'}})
            with self.assertRaisesRegex(ValueError,'different generation settings'):
                store.matching_job('B','request-A')
            self.assertEqual(store.matching_job('A','request-A')['id'],'first')
            self.assertEqual(store.matching_job('B','new-request')['id'],'second')
            self.assertEqual(store.matching_job('B')['id'],'second')
