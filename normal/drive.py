"""Google Drive: connect once, then always save into one folder (named by the hook title).
UNTESTED against real Google (needs YOUR OAuth client json). Scope 'drive.file' = the app only sees folders/files it created (safer);
'drive' = any folder (set opts.drive_full_access)."""
from pathlib import Path

SCOPE_FILE = "https://www.googleapis.com/auth/drive.file"
SCOPE_FULL = "https://www.googleapis.com/auth/drive"


class DriveError(RuntimeError):
    pass


class DriveStore:
    def __init__(self, client_secret, token_path, full_access=False):
        self.client_secret, self.token_path = str(client_secret), Path(token_path)
        self.scopes = [SCOPE_FULL if full_access else SCOPE_FILE]
        self._svc = None

    def _creds(self, interactive):
        try:
            from google.oauth2.credentials import Credentials
            from google.auth.transport.requests import Request
            from google_auth_oauthlib.flow import InstalledAppFlow
        except ImportError as e:
            raise DriveError("install: pip install google-api-python-client google-auth-oauthlib") from e
        creds = None
        if self.token_path.exists():
            try:
                creds = Credentials.from_authorized_user_file(str(self.token_path), self.scopes)
            except Exception:  # noqa
                creds = None
        if creds and creds.expired and creds.refresh_token:
            try:
                creds.refresh(Request())
            except Exception:  # noqa
                creds = None
        if not creds or not creds.valid:
            if not interactive:
                raise DriveError("Google Drive is not connected yet (press Connect).")
            if not Path(self.client_secret).exists():
                raise DriveError("OAuth client json not found: " + self.client_secret)
            creds = InstalledAppFlow.from_client_secrets_file(self.client_secret, self.scopes).run_local_server(port=0)
        self.token_path.parent.mkdir(parents=True, exist_ok=True)
        self.token_path.write_text(creds.to_json(), encoding="utf8")
        return creds

    def connect(self, interactive=True):
        from googleapiclient.discovery import build
        self._svc = build("drive", "v3", credentials=self._creds(interactive), cache_discovery=False)
        return self

    @property
    def svc(self):
        if self._svc is None:
            self.connect(interactive=False)
        return self._svc

    def ensure_folder(self, name, folder_id=""):
        """Reuse the remembered id, else find a folder with this name, else create it. -> folder id."""
        if folder_id:
            try:
                f = self.svc.files().get(fileId=folder_id, fields="id,trashed").execute()
                if not f.get("trashed"):
                    return f["id"]
            except Exception:  # noqa - id from an old run / no access: look by name
                pass
        q = "mimeType='application/vnd.google-apps.folder' and trashed=false and name='%s'" % name.replace("'", "\\'")
        found = self.svc.files().list(q=q, fields="files(id,name)", pageSize=1).execute().get("files", [])
        if found:
            return found[0]["id"]
        return self.svc.files().create(body={"name": name, "mimeType": "application/vnd.google-apps.folder"}, fields="id").execute()["id"]

    def upload(self, path, folder_id, name=None, retries=3):
        from googleapiclient.http import MediaFileUpload
        import time
        p = Path(path)
        last = None
        for k in range(retries):
            try:
                media = MediaFileUpload(str(p), resumable=True)
                r = self.svc.files().create(body={"name": name or p.name, "parents": [folder_id]}, media_body=media,
                                            fields="id,webViewLink").execute()
                return r
            except Exception as e:  # noqa
                last = e
                time.sleep(2 * (k + 1))
        raise DriveError(f"upload failed: {last}")
