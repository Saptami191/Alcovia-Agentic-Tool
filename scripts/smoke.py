"""Read-only checks for a trusted HTTPS origin or HTTP on loopback."""
import argparse

import httpx

TOOLS = {
    "list_students", "get_roadmap", "list_sessions", "get_progress", "search_faqs",
    "reschedule_session", "escalate_to_coach", "log_feedback",
}


def require(condition, label):
    if not condition:
        raise SystemExit(f"Smoke check failed: {label}")


def smoke(base):
    url = httpx.URL(base)
    local = url.host in {"localhost", "127.0.0.1", "::1"}
    require(url.host and (url.scheme == "https" or (local and url.scheme == "http")),
            "HTTPS required outside loopback")
    require(not (url.userinfo or url.query or url.fragment) and url.path == "/", "base origin")
    with httpx.Client(base_url=url, timeout=60, follow_redirects=False) as client:
        def read(tool, **args):
            body = {"caller_id": "ST001", "role": "teen", "args": args}
            return client.post("/tools/" + tool, json=body).raise_for_status().json()

        require(client.get("/health").raise_for_status().json() == {"status": "ok"}, "health")
        tools = client.get("/tools").raise_for_status().json()
        require(len(tools) == 8 and {t["name"] for t in tools} == TOOLS, "tool inventory")
        spec = client.get("/openapi.json").raise_for_status().json()
        require(spec["openapi"] and all("post" in spec["paths"]["/tools/" + t] for t in TOOLS),
                "OpenAPI")
        result = read("list_students")
        require(result["ok"] and [s["student_id"] for s in result["data"]["students"]] == ["ST001"],
                "authorized self")
        for result, code in [
            (read("get_roadmap", student_id="ST002"), "forbidden"),
            (read("search_faqs", query="What is the escalation SLA?"), "not_found"),
            (read("search_faqs", query="What retention discount can a coach offer?"), "not_found"),
        ]:
            require(result.get("ok") is False and "data" not in result
                    and result["error"]["code"] == code, code)
    print("Read-only smoke checks passed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base_url")
    smoke(parser.parse_args().base_url)
