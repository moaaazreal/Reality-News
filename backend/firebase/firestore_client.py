"""Reality News — Firestore writer (primary production datastore)
Writes: news_data/{live,breaking,trending,manifest}, archive_data/{index,topic_*,event_*},
meta/pipeline_status. Uses firebase-admin with a service account JSON from
GOOGLE_APPLICATION_CREDENTIALS (or FIREBASE_SERVICE_ACCOUNT_JSON inline).
Graceful skip when credentials are missing (local dev)."""

import json
import os

_collection_map = {
    "live": "news_data",
    "breaking": "news_data",
    "trending": "news_data",
    "manifest": "news_data",
}


class FirestoreWriter:
    def __init__(self):
        self.db = None
        self.available = False
        cred_path = os.environ.get("GOOGLE_APPLICATION_CREDENTIALS", "")
        cred_json = os.environ.get("FIREBASE_SERVICE_ACCOUNT_JSON", "")
        if cred_path and os.path.exists(cred_path):
            self._init_path(cred_path)
        elif cred_json and "{" in cred_json:
            self._init_json(cred_json)

    def _init_path(self, path):
        try:
            import firebase_admin
            from firebase_admin import credentials, firestore
            if not firebase_admin._apps:
                firebase_admin.initialize_app(credentials.Certificate(path))
            self.db = firestore.client()
            self.available = True
            print("  ✓ Firestore: connected (service account)")
        except Exception as e:
            print(f"  ✗ Firestore init failed: {str(e)[:120]}")

    def _init_json(self, raw):
        try:
            import tempfile
            data = json.loads(raw)
            fd, path = tempfile.mkstemp(suffix=".json")
            with os.fdopen(fd, "w") as f:
                json.dump(data, f)
            self._init_path(path)
            os.unlink(path)
        except Exception as e:
            print(f"  ✗ Firestore init failed: {str(e)[:120]}")

    def _doc(self, collection, doc_id):
        return self.db.collection(collection).document(doc_id)

    def write_news(self, kind, payload):
        """kind: live|breaking|trending|manifest"""
        if not self.available:
            return False
        try:
            self._doc("news_data", kind).set(payload, merge=False)
            return True
        except Exception as e:
            print(f"  ✗ Firestore write {kind}: {str(e)[:120]}")
            return False

    def write_archive_index(self, index_payload):
        if not self.available:
            return False
        try:
            self._doc("archive_data", "index").set(index_payload, merge=False)
            return True
        except Exception as e:
            print(f"  ✗ Firestore write archive index: {str(e)[:120]}")
            return False

    def write_archive_doc(self, prefix, slug, payload):
        """prefix: topic|event"""
        if not self.available:
            return False
        try:
            self._doc("archive_data", f"{prefix}_{slug}").set(payload, merge=False)
            return True
        except Exception as e:
            print(f"  ✗ Firestore write {prefix}_{slug}: {str(e)[:120]}")
            return False

    def write_pipeline_status(self, status):
        if not self.available:
            return False
        try:
            self._doc("meta", "pipeline_status").set(status, merge=True)
            return True
        except Exception as e:
            print(f"  ✗ Firestore write status: {str(e)[:120]}")
            return False
