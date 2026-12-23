"""Reality News — Backblaze B2 image storage
Uploads article images, returns public-loadable URLs with download authorization
(bucket is private; token refreshed each pipeline run, valid up to 7 days)."""

import base64
import hashlib
import json
import os
import re
import time

import requests

# Runtime-only token cache — must NEVER live in tracked data/ (blueprint 26.6)
TOKEN_CACHE = os.path.join(os.path.dirname(__file__), "..", "..", ".secrets", "b2_token.json")


class B2Client:
    def __init__(self, role="news"):
        """role: 'news' (main bucket, 35-day retention) or
        'archive' (RealityNewsArchive bucket — owner rule: archive data
        stored separately and kept FOREVER, never auto-deleted)."""
        self.role = role
        if role == "archive":
            self.key_id = os.environ.get("B2_ARCHIVE_KEY_ID", "")
            self.app_key = os.environ.get("B2_ARCHIVE_APP_KEY", "")
            self.bucket_name = os.environ.get("B2_ARCHIVE_BUCKET_NAME", "RealityNewsArchive")
            self.bucket_id = os.environ.get("B2_ARCHIVE_BUCKET_ID", "")
        else:
            self.key_id = os.environ.get("B2_KEY_ID", "")
            self.app_key = os.environ.get("B2_APP_KEY", "")
            self.bucket_name = os.environ.get("B2_BUCKET_NAME", "RealityNews")
            self.bucket_id = os.environ.get("B2_BUCKET_ID", "")
        self.auth = None
        self.available = bool(self.key_id and self.app_key and self.bucket_id)

    def _authorize(self):
        r = requests.get("https://api.backblazeb2.com/b2api/v3/b2_authorize_account",
                         auth=(self.key_id, self.app_key), timeout=30)
        r.raise_for_status()
        d = r.json()
        info = d["apiInfo"]["storageApi"]
        self.auth = {
            "token": d["authorizationToken"],
            "api_url": info["apiUrl"].rstrip("/"),
            "download_url": info["downloadUrl"].rstrip("/"),
            "account_id": d["accountId"],
        }
        if not self.bucket_id:
            r = requests.get(self.auth["api_url"] + "/b2api/v3/b2_list_buckets",
                             params={"accountId": self.auth["account_id"]},
                             headers={"Authorization": self.auth["token"]}, timeout=30)
            for b in r.json().get("buckets", []):
                if b["bucketName"] == self.bucket_name:
                    self.bucket_id = b["bucketId"]
                    break

    def _token_cached(self):
        """Download-authorization token valid <=7 days; reuse if fresh."""
        if os.path.exists(TOKEN_CACHE):
            try:
                with open(TOKEN_CACHE, "r", encoding="utf-8") as f:
                    d = json.load(f)
                if d.get("expires_at", 0) > time.time() + 3600:
                    return d
            except Exception:
                pass
        return None

    def _save_token(self, tok):
        os.makedirs(os.path.dirname(TOKEN_CACHE), exist_ok=True)
        with open(TOKEN_CACHE, "w", encoding="utf-8") as f:
            json.dump(tok, f)

    def download_authorization(self):
        """b2_get_download_authorization for the whole bucket, 7-day validity."""
        if not self.available:
            return None
        cached = self._token_cached()
        if cached:
            return cached
        if not self.auth:
            self._authorize()
        r = requests.post(self.auth["api_url"] + "/b2api/v3/b2_get_download_authorization",
                          headers={"Authorization": self.auth["token"]},
                          json={
                              "bucketId": self.bucket_id,
                              "fileNamePrefix": "",
                              "validDurationInSeconds": 604800,  # 7 days max
                          }, timeout=30)
        if not r.ok:
            return None
        tok = {
            "token": r.json()["authorizationToken"],
            "download_url": self.auth["download_url"],
            "bucket": self.bucket_name,
            "expires_at": time.time() + 604800 - 3600,
        }
        self._save_token(tok)
        return tok

    def upload_image(self, image_bytes, ext="jpg", content_type="image/jpeg"):
        """Upload to bucket; returns {url, key} or None."""
        if not self.available:
            return None
        try:
            if not self.auth:
                self._authorize()
            # get upload URL
            r = requests.post(self.auth["api_url"] + "/b2api/v3/b2_get_upload_url",
                              headers={"Authorization": self.auth["token"]},
                              json={"bucketId": self.bucket_id}, timeout=30)
            up = r.json()
            key = f"news-images/{hashlib.sha1(image_bytes).hexdigest()}.{ext}"
            r = requests.post(up["uploadUrl"],
                              headers={
                                  "Authorization": up["authorizationToken"],
                                  "X-Bz-File-Name": key.replace("/", "%2F").replace("%2F", "/"),
                                  "Content-Type": content_type,
                                  "X-Bz-Content-Sha1": hashlib.sha1(image_bytes).hexdigest(),
                              }, data=image_bytes, timeout=60)
            r.raise_for_status()
            return {"key": key}
        except Exception:
            return None

    def image_url(self, key, auth_tok):
        if not key or not auth_tok:
            return None
        return f"{auth_tok['download_url']}/file/{auth_tok['bucket']}/{key}?Authorization={auth_tok['token']}"

    def storage_report(self):
        """Dec 23 owner spec — NO AUTO-DELETE: report bucket size/objects only.
        Nothing is ever deleted from the buckets automatically."""
        if not self.available:
            return {"total_bytes": 0, "objects": 0, "error": "B2 not configured"}
        try:
            r = requests.get("https://api.backblazeb2.com/b2api/v3/b2_authorize_account",
                             auth=(self.key_id, self.app_key), timeout=30).json()
            tok = r["authorizationToken"]
            api = r["apiInfo"]["storageApi"]["apiUrl"]
            total_bytes, objects = 0, 0
            start = None
            while True:
                params = {"bucketId": self.bucket_id, "maxFileCount": 1000}
                if start:
                    params["startFileName"] = start
                resp = requests.get(f"{api}/b2api/v3/b2_list_file_names",
                                    headers={"Authorization": tok}, params=params, timeout=30).json()
                for f in resp.get("files", []):
                    total_bytes += f.get("size", 0)
                    objects += 1
                start = resp.get("nextFileName")
                if not start:
                    break
            return {"total_bytes": total_bytes, "objects": objects}
        except Exception as e:
            return {"total_bytes": 0, "objects": 0, "error": str(e)[:120]}

    def purge_bucket(self):
        """Dec 23 owner ORDER: clear this bucket completely (ONE-OFF manual
        operation, run only via --clear-buckets). Deletes every file version.
        Automatic pipelines must NEVER call this."""
        if not self.available:
            return {"deleted": 0, "error": "B2 not configured"}
        try:
            r = requests.get("https://api.backblazeb2.com/b2api/v3/b2_authorize_account",
                             auth=(self.key_id, self.app_key), timeout=30).json()
            tok = r["authorizationToken"]
            api = r["apiInfo"]["storageApi"]["apiUrl"]
            deleted, start = 0, None
            while True:
                params = {"bucketId": self.bucket_id, "maxFileCount": 1000}
                if start:
                    params["startFileName"] = start
                resp = requests.get(f"{api}/b2api/v3/b2_list_file_names",
                                    headers={"Authorization": tok}, params=params, timeout=30).json()
                files = resp.get("files", [])
                for f in files:
                    try:
                        requests.post(f"{api}/b2api/v3/b2_delete_file_version",
                                      headers={"Authorization": tok},
                                      json={"fileName": f["fileName"], "fileId": f["fileId"]},
                                      timeout=30)
                        deleted += 1
                    except Exception:
                        continue
                start = resp.get("nextFileName")
                if not start:
                    break
            return {"deleted": deleted}
        except Exception as e:
            return {"deleted": deleted if "deleted" in dir() else 0, "error": str(e)[:120]}

    def cleanup_old_images(self, live_articles, days=35):
        """Feature 9 — B2 storage management: delete images older than `days`,
        EXCEPT any still referenced by a current article. Returns a report."""
        if not self.available:
            return {"deleted": 0, "kept": 0, "total_bytes": 0, "error": "B2 not configured"}
        try:
            r = requests.get("https://api.backblazeb2.com/b2api/v3/b2_authorize_account",
                             auth=(self.key_id, self.app_key), timeout=30).json()
            tok = r["authorizationToken"]
            api = r["apiInfo"]["storageApi"]["apiUrl"]
            # keys still in use (parsed from article image URLs)
            in_use = set()
            for a in live_articles or []:
                u = a.get("image") or ""
                m = re.search(r"/file/[^/]+/(.+?)(\?|$)", u)
                if m:
                    in_use.add(m.group(1))
            # OWNER RULE: Reality Archive data is NEVER auto-deleted —
            # archive topic images + cached category fallbacks are protected.
            tdir = os.path.join(os.path.dirname(__file__), "..", "..", "data", "archive", "topics")
            try:
                for fn in os.listdir(tdir):
                    if not fn.endswith(".json"):
                        continue
                    tp = json.load(open(os.path.join(tdir, fn), encoding="utf-8"))
                    mu = re.search(r"/file/[^/]+/(.+?)(\?|$)", tp.get("image") or "")
                    if mu:
                        in_use.add(mu.group(1))
            except Exception:
                pass
            for k in in_use:
                pass
            in_use = {k for k in in_use}
            cutoff = time.time() - days * 86400
            deleted, kept, total_bytes = 0, 0, 0
            start = None
            while True:
                params = {"bucketId": self.bucket_id, "maxFileCount": 1000}
                if start:
                    params["startFileName"] = start
                lst = requests.post(api + "/b2api/v2/b2_list_file_names", json=params,
                                    headers={"Authorization": tok}, timeout=30).json()
                files = lst.get("files", [])
                if not files:
                    break
                for f in files:
                    start = f["fileName"] + "\x00"
                    total_bytes += f.get("size", 0)
                    if f["fileName"] in in_use or f["fileName"].startswith("news-images/fallback/"):
                        kept += 1
                        continue
                    if f.get("uploadTimestamp", 0) < cutoff * 1000:
                        requests.post(api + "/b2api/v2/b2_delete_file_version",
                                      json={"fileName": f["fileName"], "fileId": f["fileId"]},
                                      headers={"Authorization": tok}, timeout=30)
                        deleted += 1
                    else:
                        kept += 1
                if not lst.get("nextFileName"):
                    break
            return {"deleted": deleted, "kept": kept, "total_bytes": total_bytes, "retention_days": days}
        except Exception as e:
            return {"deleted": 0, "kept": 0, "total_bytes": 0, "error": str(e)[:120]}
