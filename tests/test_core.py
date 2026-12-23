import math

from src.events import (
    EventSpec,
    decode_collect,
    decode_log,
    decode_mint,
    decode_swap,
    topic0,
)
from src.pools import PoolMeta, price_from_sqrt
from src.state import (
    Fenwick,
    TickState,
    accrue_between,
    reconstruct_liquidity,
    tick_to_sqrt,
    validate_positions,
    walk_swap_fees,
)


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
        "data": "0x" + "00" * 12 + recipient[2:] + _word(100) + _word(200),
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
            "sqrt_price_x96": int(tick_to_sqrt(0) * (2**96)),
            "block_number": 1,
            "log_index": 1,
            "fee0": 0.0,
            "fee1": 0.0,
        },
        {
            "event_type": "Swap",
            "tick": 11,
            "liquidity": 0,
            "sqrt_price_x96": int(tick_to_sqrt(11) * (2**96)),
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


# --- exact tick-walk -------------------------------------------------------

FEE = 0.0005
L = 10**39


def _state_with_position(lower=-10, upper=10, liquidity=L) -> TickState:
    our = {
        "event_type": "Mint",
        "tick_lower": lower,
        "tick_upper": upper,
        "amount": liquidity,
    }
    # A market position below the range so a swap can continue past our lower
    # boundary without hitting zero liquidity.
    market = {
        "event_type": "Mint",
        "tick_lower": -30000,
        "tick_upper": lower,
        "amount": liquidity,
    }
    state = TickState.build([our, market])
    state.apply(our)
    state.apply(market)
    return state


def _net_zero_for_one(liquidity: int, pre: float, post: float) -> float:
    return liquidity * (pre - post) / (pre * post)


def test_walk_swap_in_range():
    state = _state_with_position()
    pre, post = tick_to_sqrt(0), tick_to_sqrt(-1)
    net = _net_zero_for_one(L, pre, post)
    gross = int(net / (1 - FEE))
    fee = walk_swap_fees(
        pre, post, 0, state, -10, 10, L, gross, True, 0
    )
    expected = gross - net
    assert fee > 0
    assert abs(fee - expected) / expected < 1e-9


def test_walk_swap_crosses_lower_boundary():
    state = _state_with_position()
    pre, post = tick_to_sqrt(0), tick_to_sqrt(-20)
    net = _net_zero_for_one(L, pre, post)
    gross = int(net / (1 - FEE))
    fee = walk_swap_fees(
        pre, post, 0, state, -10, 10, L, gross, True, 0
    )
    # Post tick is -20, outside [-10, 10), so the old post-tick method gives 0.
    # The crossing method must credit the in-range portion.
    assert fee > 0
    full_fee = gross - net
    assert fee < full_fee


def test_walk_swap_fully_out_of_range():
    state = _state_with_position()
    pre, post = tick_to_sqrt(-20), tick_to_sqrt(-30)
    net = _net_zero_for_one(L, pre, post)
    gross = int(net / (1 - FEE))
    fee = walk_swap_fees(
        pre, post, -20, state, -10, 10, L, gross, True, 0
    )
    assert fee == 0.0


def _exact_lifecycle(burn: bool = False):
    pre, post = tick_to_sqrt(0), tick_to_sqrt(-1)
    net = _net_zero_for_one(L, pre, post)
    gross = int(net / (1 - FEE))
    fee_raw = gross - net
    events = [
        {
            "event_type": "Initialize",
            "sqrt_price_x96": int(pre * (2**96)),
            "tick": 0,
            "block_number": 1,
            "log_index": 0,
        },
        {
            "event_type": "Mint",
            "owner": "0xowner",
            "tick_lower": -10,
            "tick_upper": 10,
            "amount": L,
            "amount0": 0,
            "amount1": 0,
            "block_number": 2,
            "log_index": 0,
        },
        {
            "event_type": "Swap",
            "amount0": gross,
            "amount1": -1,
            "sqrt_price_x96": int(post * (2**96)),
            "tick": -1,
            "liquidity": L,
            "block_number": 3,
            "log_index": 0,
        },
    ]
    if burn:
        events.append(
            {
                "event_type": "Burn",
                "owner": "0xowner",
                "tick_lower": -10,
                "tick_upper": 10,
                "amount": L,
                "amount0": 0,
                "amount1": 100,
                "block_number": 4,
                "log_index": 0,
            }
        )
    events.append(
        {
            "event_type": "Collect",
            "owner": "0xowner",
            "tick_lower": -10,
            "tick_upper": 10,
            "amount0": int(round(fee_raw)),
            "amount1": 100 if burn else 0,
            "block_number": 5,
            "log_index": 0,
        }
    )
    return events


def _meta() -> PoolMeta:
    return PoolMeta(
        chain="base",
        address="0xpool",
        token0="0xweth",
        token1="0xusdc",
        fee=500,
        tick_spacing=10,
        decimals0=0,
        decimals1=0,
    )


def test_validate_positions_exact_single_segment():
    results = validate_positions(_exact_lifecycle(), [], _meta())
    assert len(results) == 1
    assert results[0]["ok"] is True
    assert results[0]["claims"][0]["computed0"] > 0


def test_validate_tokens_separates_two_tokens_with_same_ticks():
    from src.state import validate_tokens

    pre, mid, post = tick_to_sqrt(0), tick_to_sqrt(-1), tick_to_sqrt(-2)
    net_a = _net_zero_for_one(L, pre, mid)
    gross_a = int(net_a / (1 - FEE))
    fee_a = gross_a - net_a
    net_b = _net_zero_for_one(2 * L, mid, post)
    gross_b = int(net_b / (1 - FEE))
    fee_b = (gross_b - net_b) * 0.5  # active L is 2L, token B is half

    def mint(tx, block, amount1):
        return {
            "event_type": "Mint",
            "owner": "0x03a520b32c04bf3beef7beb72e919cf822ed34f1",
            "tick_lower": -10,
            "tick_upper": 10,
            "amount": L,
            "amount0": 0,
            "amount1": amount1,
            "tx_hash": tx,
            "block_number": block,
            "log_index": 0,
        }

    def swap(tx, block, gross, liquidity, pre_sqrt, post_sqrt, pre_tick, post_tick):
        return {
            "event_type": "Swap",
            "amount0": gross,
            "amount1": -1,
            "sqrt_price_x96": int(post_sqrt * (2**96)),
            "tick": post_tick,
            "liquidity": liquidity,
            "tx_hash": tx,
            "block_number": block,
            "log_index": 0,
        }

    pool_events = [
        {
            "event_type": "Initialize",
            "sqrt_price_x96": int(pre * (2**96)),
            "tick": 0,
            "tx_hash": "0xinit",
            "block_number": 1,
            "log_index": 0,
        },
        mint("0xA", 2, 100),
        swap("0xA", 3, gross_a, L, pre, mid, 0, -1),
        mint("0xB", 4, 200),
        swap("0xB", 5, gross_b, 2 * L, mid, post, -1, -2),
    ]
    nfpm_events = [
        {
            "event_type": "IncreaseLiquidity",
            "token_id": 1,
            "liquidity": L,
            "amount0": 0,
            "amount1": 100,
            "tx_hash": "0xA",
            "block_number": 2,
            "log_index": 0,
        },
        {
            "event_type": "Collect",
            "token_id": 1,
            "amount0": int(round(fee_a)),
            "amount1": 0,
            "tx_hash": "0xA",
            "block_number": 3,
            "log_index": 1,
        },
        {
            "event_type": "IncreaseLiquidity",
            "token_id": 2,
            "liquidity": L,
            "amount0": 0,
            "amount1": 200,
            "tx_hash": "0xB",
            "block_number": 4,
            "log_index": 0,
        },
        {
            "event_type": "Collect",
            "token_id": 2,
            "amount0": int(round(fee_b)),
            "amount1": 0,
            "tx_hash": "0xB",
            "block_number": 6,
            "log_index": 0,
        },
    ]
    results = validate_tokens(pool_events, nfpm_events, _meta(), max_positions=10)
    assert {r["token_id"] for r in results} == {1, 2}
    assert all(r["ok"] for r in results), results



def test_validate_positions_burn_principal_is_not_fee():
    results = validate_positions(_exact_lifecycle(burn=True), [], _meta())
    assert len(results) == 1
    claim = results[0]["claims"][0]
    assert claim["claimed0"] > 0
    assert claim["claimed1"] == 0
    assert results[0]["ok"] is True


def test_walk_swap_protocol_fee_denominator_scales_fee():
    # Denominator 4 = protocol takes 1/4 of swap fees; LP fee is 3/4 of gross.
    # Omitting it overstates by exactly 4/3 (docs/DECISIONS.md 2026-12-23).
    state = _state_with_position()
    pre, post = tick_to_sqrt(0), tick_to_sqrt(-1)
    net = _net_zero_for_one(L, pre, post)
    gross = int(net / (1 - FEE))
    full = walk_swap_fees(pre, post, 0, state, -10, 10, L, gross, True, 0)
    netted = walk_swap_fees(
        pre, post, 0, state, -10, 10, L, gross, True, 0,
        protocol_fee_denominator=4,
    )
    assert abs(netted - 0.75 * full) / full < 1e-12


def test_protocol_fee_schedule_lookup_by_block_and_side():
    from src.state import protocol_fee_denominator

    schedule = ((100, 0, 0), (200, 4, 5))
    assert protocol_fee_denominator(schedule, 99, True) == 0
    assert protocol_fee_denominator(schedule, 100, True) == 0
    assert protocol_fee_denominator(schedule, 199, False) == 0
    assert protocol_fee_denominator(schedule, 200, True) == 4
    assert protocol_fee_denominator(schedule, 10_000, False) == 5
    assert protocol_fee_denominator((), 10_000, True) == 0


def test_validate_positions_with_protocol_fee_schedule():
    # Same lifecycle, but the Collect claim is the LP share after a 1/4
    # protocol fee switched on before the swap (block 3).
    events = _exact_lifecycle()
    claim = events[-1]["amount0"]
    events[-1]["amount0"] = int(round(claim * 0.75))
    schedule = ((0, 0, 0), (3, 4, 4))
    results = validate_positions(
        events, [], _meta(), protocol_fee_schedule=schedule
    )
    assert len(results) == 1
    assert results[0]["ok"] is True
    # And without the schedule the same claim must fail (the 4/3 signature).
    results = validate_positions(events, [], _meta())
    assert results[0]["ok"] is False
