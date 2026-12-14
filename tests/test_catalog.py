

def test_tools_rated_below_a_describe_every_parameter_and_point_to_their_siblings():
    import aca.mcp.server as server
    tools = server.mcp._tool_manager._tools  # pyright: ignore[reportPrivateUsage]
    weak = ["diagnose_project", "get_device_parameters", "get_lesson", "add_arrangement_marker", "duplicate_clip",
            "export_template", "get_style", "get_template_details", "import_template", "rename_track",
            "interpret_idea", "plan_from_idea", "build_from_idea", "ask_coach", "explain_pattern",
            "explain_progression", "teach_transition", "create_exercise"]
    for name in weak:
        for param, spec in tools[name].parameters.get("properties", {}).items():
            assert spec.get("description"), (name, param)
    assert "build_from_idea" in tools["plan_from_idea"].description
    assert "plan_from_idea" in tools["interpret_idea"].description
    assert "execute_production_plan" in tools["build_from_idea"].description
    assert "ask_coach" in tools["get_lesson"].description and "diagnose_project" in tools["ask_coach"].description
