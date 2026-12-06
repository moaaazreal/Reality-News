"""One-shot: wipe ALL Firestore collections + ALL B2 bucket files, so the
v9 pipeline can re-seed everything with the new method."""
import os, sys, json

BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BACKEND)
from dotenv import load_dotenv
load_dotenv(os.path.join(BACKEND, ".env"))

def clear_firestore():
    from google.cloud import firestore
    db = firestore.Client()
    deleted_docs = 0
    # doc-style collections used by the pipeline
    for coll in ["news_data", "archive_data", "article_details", "archive_search_queue",
                 "archive_research", "archive_topics", "archive_events", "meta"]:
        for doc in db.collection(coll).list_documents():
            # also wipe subcollections of each doc (users-style nesting safety)
            for sub in doc.collections():
                for sdoc in sub.list_documents():
                    sdoc.delete()
                    deleted_docs += 1
            doc.delete()
            deleted_docs += 1
    print(f"Firestore: deleted {deleted_docs} documents")
    return deleted_docs

def clear_b2():
    import requests
    from storage.b2_client import B2Client
    c = B2Client()
    c._authorize()
    tok = c.auth["token"]
    api_url = c.auth["api_url"]
    lst = requests.post(api_url + "/b2api/v2/b2_list_file_names",
        json={"bucketId": c.bucket_id, "maxFileCount": 10000},
        headers={"Authorization": tok}, timeout=30).json()
    files = lst.get("files", [])
    n = 0
    for f in files:
        r = requests.post(api_url + "/b2api/v2/b2_delete_file_version",
            json={"fileName": f["fileName"], "fileId": f["fileId"]},
            headers={"Authorization": tok}, timeout=30)
        if r.status_code == 200: n += 1
    print(f"B2: deleted {n}/{len(files)} files from bucket {c.bucket_name}")
    return n

if __name__ == "__main__":
    which = sys.argv[1] if len(sys.argv) > 1 else "both"
    if which in ("both", "firestore"): clear_firestore()
    if which in ("both", "b2"): clear_b2()
    print("CLEAR DONE")
