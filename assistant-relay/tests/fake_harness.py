"""假的 DeepSeekHarness：按脚本回放通知、发审批请求，不启动真进程。"""
import json
import queue
import threading
from dataclasses import dataclass
from pathlib import Path

from deepseek_harness import IncomingRequest, Notification


@dataclass
class FakeResult:
    final_response: str
    finish_reason: str = "completed"


class FakeClient:
    def __init__(self):
        self.requests: queue.Queue = queue.Queue()
        self.responses: dict = {}
        self.errors: dict = {}
        self.responded = threading.Event()

    def next_request(self):
        item = self.requests.get()
        if isinstance(item, BaseException):
            raise item
        return item

    def respond(self, request_id, result):
        self.responses[request_id] = result
        self.responded.set()

    def respond_error(self, request_id, *, code, message, data=None):
        self.errors[request_id] = (code, message)
        self.responded.set()


class FakeSession:
    def __init__(self, harness, session_id):
        self.harness = harness
        self.id = session_id

    def run(self, input, *, on_notification=None, time_zone=None):
        self.harness.runs.append((self.id, input, time_zone))
        if self.harness.before_finish:
            self.harness.before_finish()
        for line in self.harness.notes:
            obj = json.loads(line.replace('"S"', json.dumps(self.id)))
            if on_notification:
                on_notification(Notification(obj["method"], obj["payload"]))
        return FakeResult(self.harness.reply, self.harness.finish_reason)


class FakeHarness:
    def __init__(self, notes_file: str | None = None, reply="附近有两家。", finish_reason="completed",
                 resume_fails=False):
        self.client = FakeClient()
        self.notes = Path(notes_file).read_text().splitlines() if notes_file else []
        self.reply = reply
        self.finish_reason = finish_reason
        self.resume_fails = resume_fails
        self.runs: list = []
        self.started = 0
        self.resumed: list = []
        self.resume_options: list = []
        self.closed = False
        self.before_finish = None

    def start(self):
        self.started += 1

    def start_session(self, session_id=None):
        return FakeSession(self, session_id)

    def resume_session(self, session_id, options=None):
        if self.resume_fails:
            raise RuntimeError("missing session")
        self.resumed.append(session_id)
        self.resume_options.append(options)
        return FakeSession(self, session_id)

    def close(self):
        self.closed = True
        self.client.requests.put(RuntimeError("closed"))

    def push_approval(self, request_id, tool="bash", reason="要写 /tmp/x"):
        self.client.requests.put(IncomingRequest(id=request_id, method="approval/request",
                                                 payload={"sessionId": "x", "toolName": tool, "reason": reason}))
