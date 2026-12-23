from pathlib import Path

from src import pipeline
from src.daily import DailySeries
from src.pipeline import Request, _configs, ensure_coords, ensure_daily, parts
from src.rpc import Rpc


def _request(**kwargs) -> Request:
    base = dict(
        rpc=Rpc("http://localhost:1"),
        chain="base",
        pool="0xpool",
        from_block=1,
        to_block=2,
        out_dir=Path("/tmp/does-not-matter"),
    )
    base.update(kwargs)
    return Request(**base)


def test_configs_are_three_runs():
    combos = list(_configs(_request()))
    assert combos == [(5_000.0, 1.0), (5_000.0, 1.5), (50_000.0, 1.0)]


def test_default_roots_are_per_pool():
    request = _request()
    assert request.swap_root == Path(
        "data/ingest/swap/raw/base/0xpool/rpc"
    )
    assert request.state_root == Path(
        "data/ingest/state/raw/base/0xpool/rpc"
    )


def test_override_roots_keep_the_repo_layout():
    request = _request(swap_dir=Path("data/e00_swap"))
    assert request.swap_root == Path("data/e00_swap/raw/base/0xpool/rpc")


def test_parts_sorted_by_block(tmp_path):
    for name in ("part_300_400.parquet", "part_100_200.parquet"):
        (tmp_path / name).write_bytes(b"")
    assert [p.name for p in parts(tmp_path)] == [
        "part_100_200.parquet",
        "part_300_400.parquet",
    ]


def test_ensure_daily_creates_missing_out_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline, "pre_window_closes", lambda *a, **k: [])
    monkeypatch.setattr(pipeline, "window_daily_closes", lambda *a, **k: [])
    monkeypatch.setattr(
        pipeline, "build_daily_series", lambda *a, **k: DailySeries([1], [2.0])
    )
    out = tmp_path / "fresh" / "run"
    daily = ensure_daily(None, "0xpool", None, {"number": 1, "timestamp": 0}, out, [], 30)
    assert daily.days == [1]
    assert (out / "daily.json").exists()


def test_ensure_coords_creates_missing_out_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline, "collect_coords", lambda parts: {10, -10})
    out = tmp_path / "fresh" / "run"
    assert ensure_coords(out, []) == {10, -10}
    assert (out / "coords.json").exists()
