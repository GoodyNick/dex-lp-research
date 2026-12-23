from src.snapshot import (
    MIN_TICK,
    MAX_TICK,
    TickInfo,
    Snapshot,
    _encode_signed,
    _int,
    ticks_from_words,
    word_range,
)


def _word(value: int) -> str:
    return format(value % (1 << 256), "064x")


def test_encode_signed_is_twos_complement():
    assert _encode_signed(-1) == "f" * 64
    assert _encode_signed(5) == _word(5)


def test_word_range_covers_full_tick_range():
    words = word_range(10)
    first, last = words.start, words.stop - 1
    assert first * 256 * 10 <= MIN_TICK
    assert (last + 1) * 256 * 10 >= MAX_TICK
    assert len(words) == 694


def test_signed_word_decoding():
    assert _int("0x" + "f" * 64, 0) == -1
    assert _int("0x" + "f" * 63 + "e", 0) == -2
    assert _int("0x" + _word(7) + _word(-120), 1) == -120


def test_ticks_from_words_positions():
    # Word 0, bits 0 and 255 -> compressed 0 and 255.
    assert ticks_from_words({0: 1}, 10) == [0]
    assert ticks_from_words({0: (1 << 255) | 1}, 10) == [0, 2550]
    # Negative word: bits map to negative compressed ticks.
    assert ticks_from_words({-1: 1 << 255}, 10) == [-10]


def test_snapshot_liquidity_invariant():
    tick = 100
    ticks = [
        TickInfo(-10, 10, 10, 0, 0, True),
        TickInfo(100, 10, -10, 0, 0, True),
        TickInfo(200, 5, 5, 0, 0, True),
        TickInfo(300, 5, -5, 0, 0, True),
    ]
    snapshot = Snapshot(
        chain="base",
        pool="0xpool",
        block=1,
        tick_spacing=10,
        sqrt_price_x96=1,
        tick=tick,
        liquidity=0,
        words={},
        ticks=ticks,
    )
    # Ticks at -10 and 100 are at or below the current tick, so they cancel.
    assert snapshot.active_from_ticks() == 0

    snapshot.tick = 250
    assert snapshot.active_from_ticks() == 5


def test_ticks_from_words_bitmap_bit_boundaries():
    # bit 255 of word 1 is compressed 511, i.e. tick 5110 at spacing 10.
    assert ticks_from_words({1: 1 << 255}, 10) == [5110]


def test_detect_protocol_fee_schedule_finds_switch_block():
    from src.snapshot import detect_protocol_fee_schedule

    class FakeRpc:
        def call(self, method, params):
            block = int(params[1], 16)
            packed = 0x00 if block < 43005493 else 0x44
            words = [0, 0, 0, 0, 0, packed, 1]
            return "0x" + "".join(_word(w) for w in words)

    schedule = detect_protocol_fee_schedule(
        FakeRpc(), "0xpool", 39138126, 67056126
    )
    assert schedule == ((39138126, 0, 0), (43005493, 4, 4))


def test_detect_protocol_fee_schedule_constant():
    from src.snapshot import detect_protocol_fee_schedule

    class FakeRpc:
        def call(self, method, params):
            words = [0, 0, 0, 0, 0, 0x44, 1]
            return "0x" + "".join(_word(w) for w in words)

    assert detect_protocol_fee_schedule(FakeRpc(), "0xpool", 10, 20) == (
        (10, 4, 4),
    )
