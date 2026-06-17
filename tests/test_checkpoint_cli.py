"""Tests for checkpointing, sinks, CLI, and plugins (brief §28, §29, §31, §33)."""

from __future__ import annotations

import json

import pytest

import goodput as gp
from goodput.checkpoint import CheckpointStore
from goodput.cli import build_parser, main
from goodput.engine import Engine
from goodput.models import LogicalResult, Outcome
from goodput.plugins import PluginRegistry
from goodput.sim import SimServer, SimTransport
from goodput.sinks.jsonl import JSONLSink
from goodput.sinks.memory import MemorySink

pytestmark = pytest.mark.anyio


# -- checkpoint ----------------------------------------------------------------


def test_checkpoint_roundtrip(tmp_path):
    path = tmp_path / "ckpt.jsonl"
    store = CheckpointStore(path, config_hash="abc")
    store.open()
    store.record("lr-1")
    store.record("lr-2")
    store.close()

    store2 = CheckpointStore(path, config_hash="abc")
    completed = store2.load()
    assert completed == {"lr-1", "lr-2"}


def test_checkpoint_config_hash_mismatch_refuses(tmp_path):
    path = tmp_path / "ckpt.jsonl"
    store = CheckpointStore(path, config_hash="abc")
    store.open()
    store.record("lr-1")
    store.close()

    store2 = CheckpointStore(path, config_hash="DIFFERENT")
    with pytest.raises(ValueError):
        store2.load()


async def test_resume_skips_completed_ids(tmp_path):
    path = tmp_path / "ckpt.jsonl"
    pre = CheckpointStore(path, config_hash="")
    pre.open()
    for i in range(1, 6):
        pre.record(f"lr-{i}")
    pre.close()

    server = SimServer(capacity=50, base_latency=0.0001)
    transport = SimTransport(server)
    cfg = gp.EngineConfig(global_concurrency=gp.fixed(5), mode=gp.Mode.MANUAL)

    # Use explicit LogicalRequest IDs matching lr-1..lr-10 by generating them.
    async def source():
        for i in range(1, 11):
            yield gp.LogicalRequest(request=gp.Request("GET", "https://sim/x"), id=f"lr-{i}")

    store = CheckpointStore(path, config_hash="")
    engine = Engine(cfg, transport=transport, checkpoint=store, seed=1)
    async with engine:
        run = await engine.run(source())
    # 5 already completed → only 5 newly executed.
    assert run.report.completed == 5
    assert run.report.skipped == 5


# -- sinks ---------------------------------------------------------------------


async def test_jsonl_sink_writes_redaction_safe(tmp_path):
    path = tmp_path / "results.jsonl"
    sink = JSONLSink(path, flush_every=1)
    await sink.open()
    await sink.write(LogicalResult(logical_id="lr-1", outcome=Outcome.SUCCESS, final_status=200))
    await sink.aclose()
    lines = path.read_text().strip().splitlines()
    assert len(lines) == 1
    obj = json.loads(lines[0])
    assert obj["outcome"] == "success"
    assert obj["logical_id"] == "lr-1"
    # No headers/bodies in the serialized form.
    assert "headers" not in obj


async def test_memory_sink_bounded():
    sink = MemorySink(max_results=10)
    for i in range(25):
        await sink.write(LogicalResult(logical_id=f"lr-{i}", outcome=Outcome.SUCCESS))
    assert len(sink) == 10
    assert sink.dropped == 15


# -- plugins -------------------------------------------------------------------


def test_plugin_registry_discovers_groups():
    registry = PluginRegistry()
    found = registry.discover_all()
    assert "goodput.controllers" in found
    assert "goodput.sinks" in found


def test_plugin_registry_disabled():
    registry = PluginRegistry(enabled=False)
    assert registry.discover_all()["goodput.sinks"] == []


# -- CLI -----------------------------------------------------------------------


def test_cli_version(capsys):
    rc = main(["version"])
    assert rc == 0
    assert "goodput" in capsys.readouterr().out


def test_cli_validate_ok(capsys):
    rc = main(["validate", "--concurrency", "10"])
    assert rc == 0
    assert "no contradictions" in capsys.readouterr().out


def test_cli_validate_conflict(capsys):
    # per-route > global fixed → conflict, exit 1.
    rc = main([
        "validate", "--mode", "manual",
        "--config", _write_conflict_config(capsys),
    ])
    assert rc == 1


def test_cli_plugins(capsys):
    rc = main(["plugins"])
    assert rc == 0
    assert "goodput.controllers" in capsys.readouterr().out


def test_cli_parser_requires_command():
    parser = build_parser()
    with pytest.raises(SystemExit):
        parser.parse_args([])


def _write_conflict_config(capsys) -> str:
    import tempfile

    # A JSON config that yields a conflict via objective without threshold.
    fd = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False, encoding="utf-8")
    json.dump({"objective": "max_goodput_under_latency"}, fd)
    fd.close()
    return fd.name
