from __future__ import annotations

from dataclasses import dataclass, field
import json


@dataclass(slots=True)
class GISResult:
    success: bool
    summary: str
    output_path: str = ""
    messages: list[str] = field(default_factory=list)
    elapsed_seconds: float = 0.0
    error: str = ""

    def to_text(self):
        data = {"状态": "成功" if self.success else "失败", "摘要": self.summary,
                "输出路径": self.output_path or "无", "耗时秒": round(self.elapsed_seconds, 2),
                "消息": self.messages}
        if self.error:
            data["错误"] = self.error
        return json.dumps(data, ensure_ascii=False, indent=2)
