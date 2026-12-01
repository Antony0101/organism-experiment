from datetime import datetime

import pytest


def test_log_levels_sequences_and_human_readable_format():
    from simworld.editor.log import LEVELS, LogEntry, LogModel
    log = LogModel()
    for level in LEVELS:
        getattr(log, level)("message")
    assert [e.level for e in log.entries()] == list(LEVELS)
    assert [e.seq for e in log.entries()] == [1, 2, 3, 4]
    entry = LogEntry("warning", "careful", "test", datetime(2026, 12, 1, 12, 34, 56), 1)
    assert entry.format() == "[12:34:56] WARNING test: careful"


def test_log_subscribers_are_notified_from_a_stable_snapshot():
    from simworld.editor.log import LogModel
    log, seen = LogModel(), []
    stop = log.subscribe(seen.append)
    entry = log.info("one")
    assert seen == [entry]
    stop()
    log.info("two")
    assert seen == [entry]


def test_log_limit_filters_error_count_clear_and_invalid_inputs():
    from simworld.editor.log import LogModel
    log = LogModel(limit=2)
    log.error("old", source="a")
    log.info("new", source="b")
    log.warning("latest", source="a")
    assert len(log) == 2 and log.error_count == 0
    assert [e.message for e in log.entries(min_level="warning", source="a")] == ["latest"]
    with pytest.raises(ValueError):
        log.log("fatal", "bad")
    with pytest.raises(ValueError):
        log.entries(min_level="fatal")
    with pytest.raises(ValueError):
        LogModel(limit=0)
    log.clear()
    assert len(log) == 0


@pytest.mark.parametrize("plugin", ["weather", "plugin:weather"])
def test_plugin_errors_have_source_and_exception_context(plugin):
    from simworld.editor.log import LogModel
    log = LogModel()
    entry = log.plugin_error(plugin, ValueError("bad config"))
    assert entry.level == "error" and entry.source == "plugin:weather"
    assert entry.message == "ValueError: bad config" and log.error_count == 1
