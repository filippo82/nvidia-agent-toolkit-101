"""Gym records independently computed artifact rewards, never a placeholder score."""

import asyncio
import json
import re
import time
from pathlib import Path
from typing import Any

from nemo_gym.server_runtime import (
    BaseResourcesServerConfig,
    BaseVerifyRequest,
    BaseVerifyResponse,
    SimpleResourcesServer,
)


class Config(BaseResourcesServerConfig):
    campaign_root: str
    grading_timeout: int = 120


class Request(BaseVerifyRequest):
    question: str
    metadata: dict[str, Any]


class ToolkitResourcesServer(SimpleResourcesServer):
    config: Config
    checkpoint_mode = "stateless"
    checkpoint_verify = "replay"

    async def verify(self, body: Request) -> BaseVerifyResponse:
        case_id = body.metadata["case_id"]
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", case_id):
            raise ValueError("Invalid case identity")
        root = Path(self.config.campaign_root)
        manifest = json.loads((root / "manifest.json").read_text())
        case = next(c for c in manifest["cases"] if c["case_id"] == case_id)
        folder = (root / case["directory"]).resolve()
        if not folder.is_relative_to(root.resolve()):
            raise ValueError("Invalid case directory")
        deadline = time.monotonic() + self.config.grading_timeout
        path = folder / "verification.json"
        while not path.exists() and time.monotonic() < deadline:
            await asyncio.sleep(0.1)
        result = json.loads(path.read_text())
        if result["case_id"] != case_id or result.get("infrastructure_error"):
            raise ValueError("Artifact verification failed; inspect campaign logs")
        response = BaseVerifyResponse(**body.model_dump(), reward=float(result["passed"]))
        target = folder / "gym-result.json"
        temp = target.with_suffix(".tmp")
        temp.write_text(response.model_dump_json())
        temp.replace(target)
        return response


if __name__ == "__main__":
    ToolkitResourcesServer.run_webserver()
