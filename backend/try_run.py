import json, urllib.request

req = urllib.request.Request(
    "https://wandbox.org/api/list.json", headers={"User-Agent": "ThinkCode"}
)
items = json.loads(urllib.request.urlopen(req, timeout=20).read())
print("C:", [i["name"] for i in items if i.get("language") == "C"][:3])
print("Java:", [i["name"] for i in items if i.get("language") == "Java"][:3])