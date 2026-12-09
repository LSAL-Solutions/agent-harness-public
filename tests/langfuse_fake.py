"""A fake Langfuse for the dashboard and queue tests (httpx.MockTransport): widgets, dashboards, models, score configs, annotation
queues and the metrics API, kept by id as the real one keeps them, with the server's habit of adding ids and defaults to what it
echoes. No network. Every request is in `requests`; the writes (POST, PUT, PATCH, DELETE) are in `writes`."""

import base64
import json
import re

import httpx

KEYS = {"pk-test": "sk-test"}
ENV = {"LANGFUSE_PUBLIC_KEY": "pk-test", "LANGFUSE_SECRET_KEY": "sk-test", "LANGFUSE_BASE_URL": "http://lf.test"}


class FakeLangfuse:
    def __init__(self, *, known_traces=None, metrics=None, page_size=None):
        self.requests, self.writes = [], []
        self.models, self.widgets, self.dashboards, self.configs, self.queues, self.items = {}, {}, {}, {}, {}, {}
        self.known_traces, self.metrics, self.page_size = known_traces, metrics or {}, page_size
        self.count = 0

    def new_id(self, kind):
        self.count += 1
        return f"{kind}-{self.count}"

    def client(self):
        return httpx.Client(transport=httpx.MockTransport(self.handler))

    def paged(self, request, rows):
        page, limit = int(request.url.params.get("page", 1)), self.page_size or int(request.url.params.get("limit", 50))
        total = max(1, -(-len(rows) // limit))
        return httpx.Response(200, json={"data": rows[(page - 1) * limit:page * limit],
                                         "meta": {"page": page, "limit": limit, "totalItems": len(rows), "totalPages": total}})

    def handler(self, request):
        self.requests.append(request)
        user, _, secret = base64.b64decode(request.headers.get("authorization", "Basic ")[6:]).decode().partition(":")
        if KEYS.get(user) != secret:
            return httpx.Response(401, json={"message": "Invalid credentials"})
        path, method = request.url.path, request.method
        body = json.loads(request.content) if request.content else None
        if method != "GET":
            self.writes.append((method, path, body))
        found = self.route(request, path, method, body)
        return found if found is not None else httpx.Response(404, json={"message": f"no route {method} {path}"})

    def route(self, request, path, method, body):
        if path == "/api/public/unstable/dashboard-widgets":
            if method == "GET":
                return self.paged(request, list(self.widgets.values()))
            made = {"id": self.new_id("w"), **body, "chartConfig": {"row_limit": 100, **body["chartConfig"]}}
            self.widgets[made["id"]] = made
            return httpx.Response(200, json=made)
        if (m := re.fullmatch(r"/api/public/unstable/dashboard-widgets/([^/]+)", path)) and method == "PATCH":
            self.widgets[m[1]] = {**self.widgets[m[1]], **body}
            return httpx.Response(200, json=self.widgets[m[1]])
        if path == "/api/public/unstable/dashboards":
            if method == "GET":
                return self.paged(request, list(self.dashboards.values()))
            made = {"id": self.new_id("d"), "filters": [], **body}
            self.dashboards[made["id"]] = made
            return httpx.Response(200, json=made)
        if (m := re.fullmatch(r"/api/public/unstable/dashboards/([^/]+)", path)) and method == "PATCH":
            self.dashboards[m[1]] = {**self.dashboards[m[1]], **body}
            return httpx.Response(200, json=self.dashboards[m[1]])
        if path == "/api/public/models" and method == "GET":
            return self.paged(request, list(self.models.values()))
        if (m := re.fullmatch(r"/api/public/models/([^/]+)", path)) and method == "PUT":
            tiers = [{"id": f"tier-{i}", **t, "conditions": [{"caseSensitive": False, **c} for c in t["conditions"]]}
                     for i, t in enumerate(body["pricingTiers"])]
            self.models[m[1]] = {"id": m[1], "scope": "PROJECT", **body, "pricingTiers": tiers}
            return httpx.Response(200, json=self.models[m[1]])
        if path == "/api/public/v2/metrics" and method == "GET":
            query = json.loads(request.url.params["query"])
            status, found = self.metrics.get(query["view"], (200, {"data": [{"count_count": 3}]}))
            return httpx.Response(status, json=found)
        if path == "/api/public/score-configs":
            if method == "GET":
                return self.paged(request, list(self.configs.values()))
            categories = body.get("categories") or ([{"label": "True", "value": 1}, {"label": "False", "value": 0}] if body["dataType"] == "BOOLEAN" else None)
            made = {"id": self.new_id("sc"), "isArchived": False, **body, "categories": categories}
            self.configs[made["id"]] = made
            return httpx.Response(200, json=made)
        if (m := re.fullmatch(r"/api/public/score-configs/([^/]+)", path)) and method == "PATCH":
            self.configs[m[1]] = {**self.configs[m[1]], **body}
            return httpx.Response(200, json=self.configs[m[1]])
        if path == "/api/public/annotation-queues":
            if method == "GET":
                return self.paged(request, list(self.queues.values()))
            made = {"id": self.new_id("q"), **body}
            self.queues[made["id"]], self.items[made["id"]] = made, []
            return httpx.Response(200, json=made)
        if (m := re.fullmatch(r"/api/public/annotation-queues/([^/]+)/items/([^/]+)", path)) and method == "DELETE":
            self.items[m[1]] = [i for i in self.items[m[1]] if i["id"] != m[2]]
            return httpx.Response(200, json={"success": True, "message": "Annotation queue item deleted successfully"})
        if m := re.fullmatch(r"/api/public/annotation-queues/([^/]+)/items", path):
            if method == "GET":
                return self.paged(request, self.items[m[1]])
            if self.known_traces is not None and body["objectId"] not in self.known_traces:
                return httpx.Response(404, json={"message": "trace not found"})
            made = {"id": self.new_id("i"), "queueId": m[1], "status": "PENDING", **body}
            self.items[m[1]].append(made)
            return httpx.Response(200, json=made)
        return None

    def writes_to(self, fragment):
        return [w for w in self.writes if fragment in w[1]]
