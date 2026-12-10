from categorydesk import agents, config, live


def test_live_config_builds_offline():
    cfg = live.build_config("sys", agents.tool_names("harbor"), "Kore")
    assert [m.value if hasattr(m, "value") else m for m in cfg.response_modalities] == ["AUDIO"]
    assert cfg.input_audio_transcription is not None and cfg.output_audio_transcription is not None
    assert cfg.realtime_input_config.automatic_activity_detection.disabled is False
    names = {d.name for d in cfg.tools[0].function_declarations}
    assert "reschedule_slot" in names and "end_call" in names and "recall_memory" in names


def test_settings_default_to_mock_without_key():
    s = config.get_settings()
    assert s.mode == "mock" and s.model_live and s.model_text
