"""One chat call to a model, through OpenRouter or through Google Cloud (Vertex AI).

OpenRouter needs OPENROUTER_API_KEY. Google Cloud bills your project (and its
credits); it uses the sign-in from `gcloud auth application-default login`, the
project from GOOGLE_CLOUD_PROJECT (or that sign-in's default project), and the
"global" location unless VERTEX_LOCATION says otherwise. Only Google's own models
(google/...) are offered there.
"""
import json
import os
import threading
import urllib.request

PROVIDERS = ("openrouter", "vertex")
_lock = threading.Lock()
_creds = {}


def check(provider, model):
    """Exit with a plain message if this provider can't run this model."""
    import sys
    if provider == "openrouter" and not os.environ.get("OPENROUTER_API_KEY"):
        sys.exit("Set OPENROUTER_API_KEY first.")
    if provider == "vertex":
        if not model.startswith("google/"):
            sys.exit(f"--provider vertex runs Google's models only (google/...), not {model}.")
        try:
            _vertex_token()
        except Exception as e:
            sys.exit(f"Google Cloud sign-in not found ({e}).\nRun: gcloud auth application-default login\n"
                     "and: gcloud config set project YOUR_PROJECT_ID")


def _vertex_token():
    """An access token and project from Application Default Credentials, refreshed when stale."""
    import google.auth
    from google.auth.transport.requests import Request
    with _lock:
        if "c" not in _creds:
            c, project = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
            _creds["c"], _creds["project"] = c, os.environ.get("GOOGLE_CLOUD_PROJECT") or project
            if not _creds["project"]:
                raise RuntimeError("no project: set GOOGLE_CLOUD_PROJECT")
        c = _creds["c"]
        if not c.valid:
            c.refresh(Request())
        return c.token, _creds["project"]


def chat(provider, model, prompt, title="Samskritam.ai", max_tokens=4000, effort=None, timeout=120):
    """The reply text and the usage report. Raises urllib.error.HTTPError as the API does."""
    body = {"model": model, "max_tokens": max_tokens, "messages": [{"role": "user", "content": prompt}]}
    if provider == "vertex":
        token, project = _vertex_token()
        loc = os.environ.get("VERTEX_LOCATION", "global")
        host = "aiplatform.googleapis.com" if loc == "global" else f"{loc}-aiplatform.googleapis.com"
        url = f"https://{host}/v1/projects/{project}/locations/{loc}/endpoints/openapi/chat/completions"
        if effort:  # Vertex's levels are low, medium, high
            body["reasoning_effort"] = "low" if effort in ("minimal", "low") else effort
        headers = {"Content-Type": "application/json", "Authorization": f"Bearer {token}"}
    else:
        url = "https://openrouter.ai/api/v1/chat/completions"
        body["usage"] = {"include": True}
        if effort:
            body["reasoning"] = {"effort": effort}
        headers = {"Content-Type": "application/json",
                   "Authorization": f"Bearer {os.environ['OPENROUTER_API_KEY']}",
                   "HTTP-Referer": "https://samskritam.ai", "X-Title": title}
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        d = json.loads(r.read())
    return d["choices"][0]["message"]["content"] or "", d.get("usage") or {}
