"""Fake embeddings alongside the pinned calculator provider."""

from http.server import ThreadingHTTPServer
import json

from orchestrator.coordinator_provider import CoordinatorProvider


class Provider(CoordinatorProvider):
    embeddings = []

    def do_GET(self):
        if self.path == "/embeddings":
            self.send_json(self.embeddings)
        else:
            super().do_GET()

    def do_POST(self):
        if self.path != "/v1/embeddings":
            super().do_POST()
            return

        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        texts = request["input"]
        if request["model"] != "fixture-kb-embedding" or not all(
            isinstance(text, str) for text in texts
        ):
            self.send_error(400, "Unexpected fixture embedding model or input")
            return
        self.embeddings.append({"model": request["model"], "input": texts})
        self.send_json({
            "object": "list", "model": request["model"],
            "data": [
                {"object": "embedding", "index": index,
                 "embedding": [1, 0, 0] if "calculator" in text.lower() else [0, 1, 0]}
                for index, text in enumerate(texts)
            ],
            "usage": {"prompt_tokens": 1, "total_tokens": 1},
        })


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8000), Provider).serve_forever()
