"""Minimal JSON-RPC client for free public endpoints.

Only the methods the study needs: blocks, logs, eth_call, code. No web3
dependency, no wallet, no signing.
"""

from __future__ import annotations

import json
import random
import time
from dataclasses import dataclass, field
from typing import Any, Iterable, Sequence

import requests


class RpcError(RuntimeError):
    """A JSON-RPC call failed."""


@dataclass
class Rpc:
    url: str
    timeout: float = 30.0
    max_retries: int = 6
    min_interval: float = 0.05
    fallbacks: tuple[str, ...] = ()
    session: requests.Session = field(default_factory=requests.Session, repr=False)
    _last_request: float = field(default=0.0, repr=False)

    def __post_init__(self) -> None:
        self.session.headers.update(
            {
                "Content-Type": "application/json",
                "User-Agent": "dex-lp-research/0.1 (+feasibility study)",
            }
        )

    @property
    def urls(self) -> tuple[str, ...]:
        return (self.url, *self.fallbacks)

    def _pace(self) -> None:
        if self.min_interval <= 0:
            return
        wait = self.min_interval - (time.monotonic() - self._last_request)
        if wait > 0:
            time.sleep(wait)
        self._last_request = time.monotonic()

    def _post(self, payload: Any) -> Any:
        last: Exception | None = None
        urls = self.urls
        for attempt in range(self.max_retries):
            target = urls[attempt % len(urls)]
            try:
                self._pace()
                resp = self.session.post(
                    target, data=json.dumps(payload), timeout=self.timeout
                )
                if resp.status_code in (403, 429) or resp.status_code >= 500:
                    raise RpcError(f"HTTP {resp.status_code}: {resp.text[:200]}")
                resp.raise_for_status()
                return resp.json()
            except (requests.RequestException, ValueError, RpcError) as exc:
                last = exc
                if attempt == self.max_retries - 1:
                    break
                time.sleep(min(30.0, (2**attempt) + random.random()))
        raise RpcError(
            f"RPC request failed after {self.max_retries} attempts: {last}"
        ) from last

    def call(self, method: str, params: Sequence[Any] | None = None) -> Any:
        body = self._post(
            {"jsonrpc": "2.0", "id": 1, "method": method, "params": list(params or [])}
        )
        if "error" in body:
            err = body["error"]
            raise RpcError(f"{method}: {err.get('code')} {err.get('message')}")
        return body.get("result")

    def call_batch(self, calls: Sequence[tuple[str, Sequence[Any]]]) -> list[Any]:
        payload = [
            {"jsonrpc": "2.0", "id": i, "method": m, "params": list(p)}
            for i, (m, p) in enumerate(calls)
        ]
        body = self._post(payload)
        if not isinstance(body, list):
            raise RpcError(f"batch response was not a list: {body!r}")
        by_id = {item["id"]: item for item in body}
        out: list[Any] = []
        for i in range(len(calls)):
            item = by_id.get(i)
            if item is None:
                raise RpcError(f"missing batch response id {i}")
            if "error" in item:
                raise RpcError(f"batch item {i}: {item['error']}")
            out.append(item.get("result"))
        return out

    def block_number(self) -> int:
        return int(self.call("eth_blockNumber"), 16)

    def get_block(self, number: int) -> dict:
        block = self.call("eth_getBlockByNumber", [hex(number), False])
        if not block:
            raise RpcError(f"block {number} not found")
        return {
            "number": int(block["number"], 16),
            "timestamp": int(block["timestamp"], 16),
            "hash": block["hash"],
        }

    def get_block_timestamps(
        self, numbers: Iterable[int], batch_size: int = 100
    ) -> dict[int, int]:
        unique = sorted(set(numbers))
        out: dict[int, int] = {}
        for start in range(0, len(unique), batch_size):
            chunk = unique[start : start + batch_size]
            calls = [("eth_getBlockByNumber", [hex(n), False]) for n in chunk]
            results = self.call_batch(calls)
            for number, block in zip(chunk, results):
                if not block:
                    raise RpcError(f"block {number} not found")
                out[number] = int(block["timestamp"], 16)
        return out

    def get_logs(
        self,
        address: str,
        topics: Sequence[Any],
        from_block: int,
        to_block: int,
    ) -> list[dict]:
        if from_block > to_block:
            return []
        result = self.call(
            "eth_getLogs",
            [
                {
                    "address": address,
                    "topics": list(topics),
                    "fromBlock": hex(from_block),
                    "toBlock": hex(to_block),
                }
            ],
        )
        return result or []

    def get_code(self, address: str) -> str:
        return self.call("eth_getCode", [address, "latest"])

    def get_code_at(self, address: str, block: int) -> str:
        return self.call("eth_getCode", [address, hex(block)])

    def find_deployment_block(
        self, address: str, low: int = 0, high: int | None = None
    ) -> int:
        """First block at which the address has code (archive RPC required)."""
        if high is None:
            high = self.block_number()
        if self.get_code_at(address, high) in ("0x", ""):
            raise RpcError(f"{address} has no code at block {high}")
        while low < high:
            mid = (low + high) // 2
            if self.get_code_at(address, mid) not in ("0x", ""):
                high = mid
            else:
                low = mid + 1
        return low

    def eth_call(self, to: str, data: str) -> str:
        return self.call("eth_call", [{"to": to, "data": data}, "latest"])

    def find_block_by_timestamp(
        self, timestamp: int, low: int = 0, high: int | None = None
    ) -> int:
        """Highest block whose timestamp is <= the target (UTC seconds)."""
        if high is None:
            high = self.block_number()
        while low < high:
            mid = (low + high + 1) // 2
            block = self.get_block(mid)
            if block["timestamp"] <= timestamp:
                low = mid
            else:
                high = mid - 1
        return low
