import os, time, uuid, mimetypes, requests
from pathlib import Path
from typing import Optional, List, Dict

BASE = os.getenv("GIGACHAT_BASE", "https://gigachat.devices.sberbank.ru/api/v1")
AUTH_URL = os.getenv("GIGACHAT_AUTH_URL", "https://ngw.devices.sberbank.ru:9443/api/v2/oauth")
SCOPE = os.getenv("GIGACHAT_SCOPE", "GIGACHAT_API_PERS")
MODEL = os.getenv("GIGACHAT_MODEL", "GigaChat-Pro")
TIMEOUT = int(os.getenv("GIGACHAT_TIMEOUT", "120"))

_access_token: Optional[str] = None
_token_exp: float = 0.0

def _request_token() -> str:
    auth_key = os.getenv("GIGACHAT_AUTH_KEY")
    if not auth_key:
        # Последняя соломинка: взять одноразовый токен из ENV (если внезапно указан)
        env_tok = os.getenv("GIGACHAT_ACCESS_TOKEN")
        if not env_tok:
            raise RuntimeError("Нет GIGACHAT_AUTH_KEY (Base64 от CLIENT_ID:CLIENT_SECRET).")
        return env_tok  # Внимание: протухает ~30 мин и не обновится
    headers = {
        "Content-Type": "application/x-www-form-urlencoded",
        "Accept": "application/json",
        "RqUID": str(uuid.uuid4()),
        "Authorization": f"Basic {auth_key}",
    }
    r = requests.post(AUTH_URL, headers=headers, data={"scope": SCOPE}, timeout=30)
    r.raise_for_status()
    data = r.json()
    # Пробуем разные поля истечения, если есть
    now = time.time()
    exp = now + float(data.get("expires_in", 30*60))
    global _access_token, _token_exp
    _access_token = data["access_token"]
    _token_exp = exp
    return _access_token

def _get_token(force: bool = False) -> str:
    now = time.time()
    if not force and _access_token and now < _token_exp - 15:
        return _access_token
    return _request_token()

def _auth_headers() -> Dict[str, str]:
    return {"Authorization": f"Bearer {_get_token()}", "Accept": "application/json"}

def upload_file(path: str) -> str:
    p = Path(path)
    mime = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
    with open(p, "rb") as f:
        files = {"file": (p.name, f, mime), "purpose": (None, "general")}
        r = requests.post(f"{BASE}/files", headers=_auth_headers(), files=files, timeout=TIMEOUT)
    if r.status_code == 401:
        # протух токен — обновим и повторим
        r = requests.post(f"{BASE}/files", headers={**_auth_headers(), "Accept":"application/json"}, files=files, timeout=TIMEOUT)
    try:
        r.raise_for_status()
    except requests.HTTPError as e:
        raise RuntimeError(f"/files {r.status_code}: {r.text}") from e
    return r.json()["id"]

def chat_completion(user_text: str, attachments: Optional[List[str]] = None, system: Optional[str] = None) -> str:
    messages = []
    if system:
        messages.append({"role": "system", "content": system})
    user_msg = {"role": "user", "content": user_text}
    if attachments:
        user_msg["attachments"] = attachments[:1]  # 1 фото в сообщении
    messages.append(user_msg)

    payload = {"model": MODEL, "messages": messages, "stream": False}
    r = requests.post(f"{BASE}/chat/completions",
                      headers={**_auth_headers(), "Content-Type": "application/json"},
                      json=payload, timeout=TIMEOUT)
    if r.status_code in (401, 403):
        _get_token(force=True)
        r = requests.post(f"{BASE}/chat/completions",
                          headers={**_auth_headers(), "Content-Type": "application/json"},
                          json=payload, timeout=TIMEOUT)
    try:
        r.raise_for_status()
    except requests.HTTPError as e:
        raise RuntimeError(f"/chat/completions {r.status_code}: {r.text}") from e
    j = r.json()
    return j["choices"][0]["message"]["content"]
