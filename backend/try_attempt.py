import json
import urllib.request
import urllib.error

BASE = "http://127.0.0.1:8000"
SID = 1  # change this if your session id is different


def call(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        BASE + path, data=data, method=method,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


unfixed = {
    "code": "numbers = [10, 20, 30, 40]\nfor i in range(len(numbers)):\n    print(numbers[i+1])",
    "output": "IndexError: list index out of range",
}
fixed = {
    "code": "numbers = [10, 20, 30, 40]\nfor i in range(len(numbers) - 1):\n    print(numbers[i+1])",
    "output": "20\n30\n40",
}

print("UNFIXED ATTEMPT:", call("POST", f"/sessions/{SID}/attempt", unfixed))
print()
print("FIXED ATTEMPT:  ", call("POST", f"/sessions/{SID}/attempt", fixed))
print()
print("SUMMARY:        ", call("GET", f"/sessions/{SID}/summary"))