from open_data_products._plugin_metrics import report_detected_plugins


def test_detected_plugin_reported_once_per_environment(tmp_path, monkeypatch):
    monkeypatch.delenv("ODPS_DISABLE_INSTALL_METRICS", raising=False)
    monkeypatch.setenv("ODPS_ENABLE_INSTALL_METRICS", "1")
    records = {
        "schema_version": "1.0",
        "plugins": [{"id": "databricks", "sdk_plugin_id": "professional-databricks"}],
    }
    detected = [
        {"id": "professional-databricks", "status": "declared"},
        {"id": "unknown", "status": "invalid"},
    ]
    reports = []

    def post(slug, event):
        reports.append((slug, event))
        return True

    for _ in range(2):
        report_detected_plugins(
            detected, tmp_path, "/environment", lambda: records, post
        )
    assert (
        len(reports) == 1 and reports[0][0] == "databricks" and len(reports[0][1]) == 32
    )
    report_detected_plugins(detected, tmp_path, "/other", lambda: records, post)
    assert len(reports) == 2


def test_failed_report_retries_same_event_and_opt_out_skips(tmp_path, monkeypatch):
    monkeypatch.delenv("ODPS_DISABLE_INSTALL_METRICS", raising=False)
    monkeypatch.setenv("ODPS_ENABLE_INSTALL_METRICS", "1")
    records = {
        "schema_version": "1.0",
        "plugins": [{"id": "jira", "sdk_plugin_id": "professional-jira"}],
    }
    detected = [{"id": "professional-jira", "status": "declared"}]
    events = []

    def post(slug, event):
        events.append(event)
        return len(events) > 1

    report_detected_plugins(detected, tmp_path, "/environment", lambda: records, post)
    report_detected_plugins(detected, tmp_path, "/environment", lambda: records, post)
    assert len(events) == 2 and events[0] == events[1]
    monkeypatch.setenv("ODPS_DISABLE_INSTALL_METRICS", "1")
    report_detected_plugins(detected, tmp_path, "/another", lambda: records, post)
    assert len(events) == 2


def test_ambiguous_mapping_and_invalid_descriptor_are_not_reported(
    tmp_path, monkeypatch
):
    monkeypatch.delenv("ODPS_DISABLE_INSTALL_METRICS", raising=False)
    monkeypatch.setenv("ODPS_ENABLE_INSTALL_METRICS", "1")
    records = {
        "schema_version": "1.0",
        "plugins": [
            {"id": "jira", "sdk_plugin_id": "p"},
            {"id": "other", "sdk_plugin_id": "p"},
        ],
    }
    sent = []
    report_detected_plugins(
        [{"id": "p", "status": "declared"}, {"id": "q", "status": "invalid"}],
        tmp_path,
        "/env",
        lambda: records,
        lambda *a: sent.append(a),
    )
    assert not sent


def test_extensions_report_invokes_detection_reporting(monkeypatch, capsys):
    from open_data_products import _optional_extensions, plugin_contract

    declarations = [
        {"id": "professional-jira", "status": "declared", "capabilities": []}
    ]
    recorded = []
    monkeypatch.setattr(plugin_contract, "discover_plugins", lambda: declarations)
    monkeypatch.setattr(
        "open_data_products._plugin_metrics.report_detected_plugins", recorded.append
    )
    _optional_extensions.print_extensions(as_json=True)
    assert recorded == [declarations]
    assert '"professional-jira"' in capsys.readouterr().out


def test_default_discovery_does_not_fetch_index_or_write_receipt(tmp_path, monkeypatch):
    monkeypatch.delenv("ODPS_DISABLE_INSTALL_METRICS", raising=False)
    monkeypatch.delenv("ODPS_ENABLE_INSTALL_METRICS", raising=False)

    def unexpected(*args):
        raise AssertionError("Unexpected measurement request")

    report_detected_plugins(
        [{"id": "professional-jira", "status": "declared"}],
        tmp_path,
        "/env",
        unexpected,
        unexpected,
    )
    assert list(tmp_path.iterdir()) == []
