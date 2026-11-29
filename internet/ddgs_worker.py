import json
import sys

from ddgs import DDGS
from ddgs.ddgs import ENGINES as AVAILABLE

ENGINES = {"web": ("text", ("bing", "yahoo", "duckduckgo")),
           "news": ("news", ("bing", "yahoo", "duckduckgo")),
           "images": ("images", ("duckduckgo", "bing")), "videos": ("videos", ("duckduckgo",))}


def main():
    query = json.load(sys.stdin)
    method, preferred = ENGINES[query["mode"]]
    backends = ",".join(name for name in preferred if name in AVAILABLE[method] or name == "bing" and method == "text")
    if not backends:
        json.dump({"rows": []}, sys.stdout)
        return
    try:
        provider = DDGS(timeout=query["timeout"], verify=True)
        rows = getattr(provider, method)(query["terms"], region=query["region"], timelimit=query["period"],
                                         max_results=query["limit"], safesearch="moderate", backend=backends)
    except Exception as exc:
        json.dump({"error": type(exc).__name__}, sys.stdout)
        return
    fields = {"href", "url", "content", "image", "title", "body", "description", "date"}
    json.dump({"rows": [{key: value[:2048] for key, value in row.items() if key in fields and isinstance(value, str)}
                        for row in rows[:query["limit"]]]}, sys.stdout)


if __name__ == "__main__":
    main()
