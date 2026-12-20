import math

from src.events import decode_log, decode_swap, topic0
from src.pools import price_from_sqrt
from src.state import (
    Fenwick,
    accrue_between,
    reconstruct_liquidity,
    validate_positions,
)
from src.pools import PoolMeta


def _word(value: int) -> str:
    return format(value % (1 << 256), "064x")


def _signed(value: int) -> str:
    return _word(value)


def test_price_roundtrip_weth_usdc():
    price = 3000.0
    raw = price * 10 ** (6 - 18)
    sqrt_x96 = int(math.sqrt(raw) * (2**96))
    got = price_from_sqrt(sqrt_x96, 18, 6)
    assert abs(got - price) / price < 1e-9


def test_decode_swap_roundtrip():
    sig = "Swap(address,address,int256,int256,uint160,uint128,int24)"
    tick = math.floor(math.log(3000.0) / math.log(1.0001))
    sqrt_x96 = int(math.sqrt(3000.0 * 10 ** (6 - 18)) * (2**96))
    sender = "0x" + "11" * 20
    recipient = "0x" + "22" * 20
    log = {
        "topics": [
            topic0(sig),
            "0x" + "00" * 12 + sender[2:],
            "0x" + "00" * 12 + recipient[2:],
        ],
        "data": "0x"
        + _signed(-(10**18))
        + _signed(3000 * 10**6)
        + _word(sqrt_x96)
        + _word(10**18)
        + _signed(tick),
    }
    row = decode_swap(log)
    assert row["amount0"] == -(10**18)
    assert row["amount1"] == 3000 * 10**6
    assert row["sqrt_price_x96"] == sqrt_x96
    assert row["liquidity"] == 10**18
    assert row["tick"] == tick


def test_decode_mint_indices():
    sig = "Mint(address,address,int24,int24,uint128,uint256,uint256)"
    owner = "0x" + "33" * 20
    log = {
        "topics": [
            topic0(sig),
            "0x" + "00" * 12 + owner[2:],
            _signed(-120),
            _signed(120),
        ],
        "data": "0x"
        + _word(int("44" * 20, 16))
        + _word(5)
        + _word(1)
        + _word(2),
    }
    from src.events import EventSpec, decode_mint

    spec = EventSpec("Mint", sig, "pool", decode_mint)
    row = decode_log(
        {
            **log,
            "blockNumber": hex(10),
            "blockHash": "0xabc",
            "transactionHash": "0xdef",
            "logIndex": hex(0),
        },
        spec,
    )
    assert row["owner"] == owner
    assert row["tick_lower"] == -120
    assert row["tick_upper"] == 120
    assert row["amount"] == 5
    assert row["event_type"] == "Mint"


def test_decode_collect_non_indexed_recipient():
    from src.events import decode_collect

    sig = "Collect(address,address,int24,int24,uint128,uint128)"
    owner = "0x" + "55" * 20
    recipient = "0x" + "66" * 20
    log = {
        "topics": [
            topic0(sig),
            "0x" + "00" * 12 + owner[2:],
            _signed(-10),
            _signed(10),
        ],
        "data": "0x"
        + "00" * 12
        + recipient[2:]
        + _word(100)
        + _word(200),
    }
    row = decode_collect(log)
    assert row["owner"] == owner
    assert row["recipient"] == recipient
    assert row["tick_lower"] == -10
    assert row["tick_upper"] == 10
    assert row["amount0"] == 100
    assert row["amount1"] == 200


def test_fenwick_position_prefix():
    tree = Fenwick([-10, 0, 10])
    tree.add(-10, 5)
    tree.add(0, -5)
    assert tree.prefix(-11) == 0
    assert tree.prefix(-10) == 5
    assert tree.prefix(-1) == 5
    assert tree.prefix(0) == 0
    assert tree.prefix(9) == 0
    assert tree.prefix(10) == 0


def _mint(owner, lower, upper, amount, block, log_index=0):
    return {
        "event_type": "Mint",
        "owner": owner,
        "tick_lower": lower,
        "tick_upper": upper,
        "amount": amount,
        "block_number": block,
        "log_index": log_index,
    }


def test_reconstruct_matches_swap_liquidity():
    events = [
        _mint("0xa", -10, 10, 5, 1, 0),
        {
            "event_type": "Swap",
            "tick": 0,
            "liquidity": 5,
            "block_number": 1,
            "log_index": 1,
            "fee0": 0.0,
            "fee1": 0.0,
        },
        {
            "event_type": "Swap",
            "tick": 11,
            "liquidity": 0,
            "block_number": 2,
            "log_index": 0,
            "fee0": 0.0,
            "fee1": 0.0,
        },
    ]
    swaps, mismatches = reconstruct_liquidity(events)
    assert [s["reconstructed_liquidity"] for s in swaps] == [5, 0]
    assert mismatches == []


def test_accrue_share_of_active_liquidity():
    swaps = [
        {
            "tick": 0,
            "liquidity": 10,
            "fee0": 1.0,
            "fee1": 2.0,
            "block_number": 2,
            "log_index": 0,
        },
        {
            "tick": 20,
            "liquidity": 10,
            "fee0": 100.0,
            "fee1": 100.0,
            "block_number": 3,
            "log_index": 0,
        },
    ]
    fee0, fee1 = accrue_between(swaps, -10, 10, 5, (-1, -1), (3, 0))
    assert fee0 == 0.5
    assert fee1 == 1.0


def test_validate_positions_burn_principal_is_not_fee():
    meta = PoolMeta(
        chain="base",
        address="0xpool",
        token0="0xweth",
        token1="0xusdc",
        fee=500,
        tick_spacing=10,
        decimals0=18,
        decimals1=6,
    )
    events = [
        _mint("0xowner", -120, 120, 5, 1, 0),
        {
            "event_type": "Burn",
            "owner": "0xowner",
            "tick_lower": -120,
            "tick_upper": 120,
            "amount": 5,
            "amount0": 0,
            "amount1": 100 * 10**6,
            "block_number": 3,
            "log_index": 0,
        },
        {
            "event_type": "Collect",
            "owner": "0xowner",
            "tick_lower": -120,
            "tick_upper": 120,
            "amount0": int(0.01 * 10**18),
            "amount1": 100 * 10**6 + int(0.02 * 10**6),
            "block_number": 4,
            "log_index": 0,
        },
    ]
    swaps = [
        {
            "tick": 0,
            "liquidity": 5,
            "fee0": 0.01,
            "fee1": 0.02,
            "block_number": 2,
            "log_index": 0,
        }
    ]
    results = validate_positions(events, swaps, meta, max_positions=10)
    assert len(results) == 1
    claim = results[0]["claims"][0]
    assert abs(claim["claimed0"] - 0.01) < 1e-9
    assert abs(claim["claimed1"] - 0.02) < 1e-9
    assert results[0]["ok"] is True


def test_validate_positions_simple_lifecycle():
    meta = PoolMeta(
        chain="base",
        address="0xpool",
        token0="0xweth",
        token1="0xusdc",
        fee=500,
        tick_spacing=10,
        decimals0=18,
        decimals1=6,
    )
    events = [
        _mint("0xowner", -120, 120, 5, 1, 0),
        {
            "event_type": "Collect",
            "owner": "0xowner",
            "tick_lower": -120,
            "tick_upper": 120,
            "amount0": int(0.01 * 10**18),
            "amount1": int(0.02 * 10**6),
            "block_number": 3,
            "log_index": 0,
        },
    ]
    swaps = [
        {
            "tick": 0,
            "liquidity": 5,
            "fee0": 0.01,
            "fee1": 0.02,
            "block_number": 2,
            "log_index": 0,
        }
    ]
    results = validate_positions(events, swaps, meta, max_positions=10)
    assert len(results) == 1
    assert results[0]["ok"] is True
