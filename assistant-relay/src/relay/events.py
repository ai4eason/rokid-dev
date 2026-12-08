"""中转站 → 眼镜的事件（见实施计划「事件协议」）。"""
import json

Event = dict


def status(text: str) -> Event:
    return {"type": "status", "text": text}


def delta(text: str) -> Event:
    return {"type": "delta", "text": text}


def confirm(id: str, summary: str) -> Event:
    return {"type": "confirm", "id": id, "summary": summary}


def navigate(destination: dict, travel_mode: str, name: str) -> Event:
    return {"type": "navigate", "destination": destination, "travel_mode": travel_mode, "name": name}


def done(text: str) -> Event:
    return {"type": "done", "text": text}


def error(message: str) -> Event:
    return {"type": "error", "message": message}


def to_sse(event: Event) -> bytes:
    return f"data: {json.dumps(event, ensure_ascii=False)}\n\n".encode("utf-8")
