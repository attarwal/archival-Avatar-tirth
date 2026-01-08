import requests, time
import base64
from src.config import settings


def did_create_talk(text: str, source_url: str, voice_preset: str = "en-US"):
    url = f"{settings.did_base_url}/v1/talks"
    # D-ID uses Basic auth - API key is already in format "username:password"
    # Encode it for Basic auth
    auth_string = base64.b64encode(settings.did_api_key.encode()).decode()
    headers = {"Authorization": f"Basic {auth_string}"}
    payload = {
        "source_url": source_url,   # the face image/video URL you control
        "script": {"type": "text", "input": text, "provider": {"type": "elevenlabs", "voice_id": voice_preset}},
        "config": {"stitch": True}
    }
    r = requests.post(url, json=payload, headers=headers, timeout=30)
    r.raise_for_status()
    return r.json()["id"]

def did_wait_result(job_id: str, poll=2, timeout_sec=120):
    url = f"{settings.did_base_url}/v1/talks/{job_id}"
    auth_string = base64.b64encode(settings.did_api_key.encode()).decode()
    headers = {"Authorization": f"Basic {auth_string}"}
    t0 = time.time()
    while time.time() - t0 < timeout_sec:
        r = requests.get(url, headers=headers, timeout=15)
        r.raise_for_status()
        j = r.json()
        if j.get("status") == "done":
            return j["result_url"]
        if j.get("status") == "error":
            raise RuntimeError(j.get("error"))
        time.sleep(poll)
    raise TimeoutError("D-ID job timeout")

