"""Uniswap v3 event signatures and decoders.

Topic0 is derived from the signature with keccak256, so the ABI is the source
of truth. Non-indexed fields are decoded from the 32-byte words in `data`;
indexed fields come from `topics`.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from typing import Callable

from Crypto.Hash import keccak


@lru_cache(maxsize=None)
def topic0(signature: str) -> str:
    digest = keccak.new(digest_bits=256)
    digest.update(signature.encode("utf-8"))
    return "0x" + digest.hexdigest()


def _words(data: str) -> list[str]:
    raw = data[2:] if data.startswith("0x") else data
    if len(raw) % 64:
        raise ValueError(f"data length {len(raw)} is not a multiple of 32 bytes")
    return [raw[i : i + 64] for i in range(0, len(raw), 64)]


def _uint(word: str) -> int:
    return int(word, 16)


def _int(word: str) -> int:
    value = int(word, 16)
    return value - (1 << 256) if value >= (1 << 255) else value


def _address_topic(topic: str) -> str:
    return "0x" + topic[-40:]


def _address_word(word: str) -> str:
    return "0x" + word[-40:]


def _int_topic(topic: str) -> int:
    return int.from_bytes(bytes.fromhex(topic[2:]), "big", signed=True)


def decode_swap(log: dict) -> dict:
    topics = log["topics"]
    words = _words(log["data"])
    return {
        "sender": _address_topic(topics[1]),
        "recipient": _address_topic(topics[2]),
        "amount0": _int(words[0]),
        "amount1": _int(words[1]),
        "sqrt_price_x96": _uint(words[2]),
        "liquidity": _uint(words[3]),
        "tick": _int(words[4]),
    }


def decode_mint(log: dict) -> dict:
    topics = log["topics"]
    words = _words(log["data"])
    return {
        "sender": _address_word(words[0]),
        "owner": _address_topic(topics[1]),
        "tick_lower": _int_topic(topics[2]),
        "tick_upper": _int_topic(topics[3]),
        "amount": _uint(words[1]),
        "amount0": _uint(words[2]),
        "amount1": _uint(words[3]),
    }


def decode_burn(log: dict) -> dict:
    topics = log["topics"]
    words = _words(log["data"])
    return {
        "owner": _address_topic(topics[1]),
        "tick_lower": _int_topic(topics[2]),
        "tick_upper": _int_topic(topics[3]),
        "amount": _uint(words[0]),
        "amount0": _uint(words[1]),
        "amount1": _uint(words[2]),
    }


def decode_collect(log: dict) -> dict:
    topics = log["topics"]
    words = _words(log["data"])
    # v3-core: owner is indexed; recipient is NOT indexed and sits in data.
    return {
        "owner": _address_topic(topics[1]),
        "recipient": _address_word(words[0]),
        "tick_lower": _int_topic(topics[2]),
        "tick_upper": _int_topic(topics[3]),
        "amount0": _uint(words[1]),
        "amount1": _uint(words[2]),
    }


def decode_initialize(log: dict) -> dict:
    words = _words(log["data"])
    return {"sqrt_price_x96": _uint(words[0]), "tick": _int(words[1])}


def decode_flash(log: dict) -> dict:
    topics = log["topics"]
    words = _words(log["data"])
    return {
        "sender": _address_topic(topics[1]),
        "recipient": _address_topic(topics[2]),
        "amount0": _uint(words[0]),
        "amount1": _uint(words[1]),
        "paid0": _uint(words[2]),
        "paid1": _uint(words[3]),
    }


def decode_pool_created(log: dict) -> dict:
    topics = log["topics"]
    words = _words(log["data"])
    return {
        "token0": _address_topic(topics[1]),
        "token1": _address_topic(topics[2]),
        "fee": _uint(topics[3]),
        "tick_spacing": _int(words[0]),
        "pool": _address_word(words[1]),
    }


def decode_increase_liquidity(log: dict) -> dict:
    topics = log["topics"]
    words = _words(log["data"])
    return {
        "token_id": _uint(topics[1]),
        "liquidity": _uint(words[0]),
        "amount0": _uint(words[1]),
        "amount1": _uint(words[2]),
    }


def decode_decrease_liquidity(log: dict) -> dict:
    return decode_increase_liquidity(log)


def decode_nfpm_collect(log: dict) -> dict:
    topics = log["topics"]
    words = _words(log["data"])
    return {
        "token_id": _uint(topics[1]),
        "recipient": _address_word(words[0]),
        "amount0": _uint(words[1]),
        "amount1": _uint(words[2]),
    }


@dataclass(frozen=True)
class EventSpec:
    name: str
    signature: str
    address: str  # "pool" | "factory" | "nfpm"
    decoder: Callable[[dict], dict]

    @property
    def topic(self) -> str:
        return topic0(self.signature)


POOL_EVENT_SPECS = (
    EventSpec("Initialize", "Initialize(uint160,int24)", "pool", decode_initialize),
    EventSpec(
        "Mint",
        "Mint(address,address,int24,int24,uint128,uint256,uint256)",
        "pool",
        decode_mint,
    ),
    EventSpec(
        "Burn",
        "Burn(address,int24,int24,uint128,uint256,uint256)",
        "pool",
        decode_burn,
    ),
    EventSpec(
        "Swap",
        "Swap(address,address,int256,int256,uint160,uint128,int24)",
        "pool",
        decode_swap,
    ),
    EventSpec(
        "Collect",
        "Collect(address,address,int24,int24,uint128,uint128)",
        "pool",
        decode_collect,
    ),
    EventSpec(
        "Flash",
        "Flash(address,address,uint256,uint256,uint256,uint256)",
        "pool",
        decode_flash,
    ),
)

FACTORY_EVENT_SPEC = EventSpec(
    "PoolCreated",
    "PoolCreated(address,address,uint24,int24,address)",
    "factory",
    decode_pool_created,
)

NFPM_EVENT_SPECS = (
    EventSpec(
        "IncreaseLiquidity",
        "IncreaseLiquidity(uint256,uint128,uint256,uint256)",
        "nfpm",
        decode_increase_liquidity,
    ),
    EventSpec(
        "DecreaseLiquidity",
        "DecreaseLiquidity(uint256,uint128,uint256,uint256)",
        "nfpm",
        decode_decrease_liquidity,
    ),
    EventSpec(
        "Collect",
        "Collect(uint256,address,uint256,uint256)",
        "nfpm",
        decode_nfpm_collect,
    ),
)


def decode_log(log: dict, spec: EventSpec) -> dict:
    """Decode a raw log with a known spec and attach the common fields."""
    row = spec.decoder(log)
    row.update(
        {
            "event_type": spec.name,
            "block_number": int(log["blockNumber"], 16),
            "block_hash": log["blockHash"],
            "tx_hash": log["transactionHash"],
            "log_index": int(log["logIndex"], 16),
        }
    )
    if "blockTimestamp" in log:
        row["block_timestamp"] = int(log["blockTimestamp"], 16)
    return row
