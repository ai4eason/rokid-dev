"""每日提问上限，按本地日期计数，存在文件里，重启不丢。"""
import json
from datetime import date
from pathlib import Path
from typing import Callable


class DailyCounter:
    def __init__(self, path: Path, limit: int, today: Callable[[], date] = date.today):
        self.path = path
        self.limit = limit
        self.today = today

    def try_take(self) -> bool:
        day = self.today().isoformat()
        count = 0
        try:
            data = json.loads(self.path.read_text())
            if data.get("date") == day:
                count = int(data.get("count", 0))
        except (FileNotFoundError, ValueError):
            pass
        if count >= self.limit:
            return False
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps({"date": day, "count": count + 1}))
        return True
