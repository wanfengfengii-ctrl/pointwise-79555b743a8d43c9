import argparse
import json
import signal
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from urllib.request import ProxyHandler, build_opener

from issue.service import IssueService
from press.service import PressService
from runtime import encode, invoke, local_url, make_server, running


@contextmanager
def pair(root, port, confirmation_scope="selected"):
    issuer = IssueService(root / "issue.sqlite", "", sample=True)
    with make_server(issuer.dispatch, port) as issue_server:
        issue_url = local_url(issue_server.server_port)
        press = PressService(root / "press.sqlite", issue_url,
                             confirmation_scope=confirmation_scope)
        with running(make_server(press.dispatch)) as press_url:
            issuer.press_url = press_url

            class ReadyHandler(issue_server.RequestHandlerClass):
                def do_GET(self):
                    if self.path == "/health":
                        self.reply(200, {"result": {"issue": issue_url, "press": press_url}})
                    else:
                        self.reply(404, {"error": {"code": "unknown_operation", "message": "Unknown path"}})

            issue_server.RequestHandlerClass = ReadyHandler
            with running(issue_server):
                yield issue_url, press_url


def smoke(root):
    sample = json.loads(Path(__file__).with_name("process_sample.json").read_text(encoding="utf-8"))
    with pair(root, 0) as (issue_url, press_url):
        opener = build_opener(ProxyHandler({}))
        with opener.open(f"{issue_url}/health", timeout=5) as response:
            assert json.load(response)["result"] == {"issue": issue_url, "press": press_url}
        layout = invoke(issue_url, "layout", sample["layout"])
        assert layout == sample["layout"]
        edition = invoke(issue_url, "freeze", {"layout": layout["layout"], "edition": "smoke-edition"})
        paper = sample["papers"][0]
        invoke(issue_url, "issue", {"paper": paper, "edition": edition["edition"]})
        arrival = invoke(press_url, "stage", {"action": "arrive", "paper": paper, "label": paper})
        assert arrival == {"paper": paper, "original": "smoke-edition", "state": "waiting"}
        print(encode({"arrived": arrival, "sequence": edition["sequences"][0]}))


def main():
    parser = argparse.ArgumentParser(description="Start both workshop HTTP desks")
    parser.add_argument("--host", choices=("127.0.0.1",), default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8701)
    parser.add_argument("--confirmation-scope", choices=("selected", "prefix"), default="selected")
    parser.add_argument("--smoke", action="store_true")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="yuzhi-api-") as directory:
        root = Path(directory)
        if args.smoke:
            smoke(root)
            return
        stopped = Event()
        signal.signal(signal.SIGTERM, lambda *_: stopped.set())
        try:
            with pair(root, args.port, args.confirmation_scope):
                stopped.wait()
        except KeyboardInterrupt:
            return


if __name__ == "__main__":
    main()
