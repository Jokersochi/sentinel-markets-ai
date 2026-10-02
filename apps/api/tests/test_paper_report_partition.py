from app.workers.paper_report_partition import partition_report


def test_partition_keeps_main_leader_separate_from_research() -> None:
    payload = {
        "leader": "v3.0",
        "strategies": [
            {"version": "v3.0", "return_pct": 10.0},
            {"version": "v2.4", "return_pct": 2.0},
            {"version": "v2.8", "return_pct": 1.0},
            {"version": "v3.7", "return_pct": 0.5},
            {"version": "v2.9", "return_pct": 0.4},
            {"version": "v3.4", "return_pct": 0.0},
        ],
    }

    result = partition_report(payload)

    assert result["leader"] == "v2.4"
    assert result["research_leader"] == "v3.0"
    assert result["main_strategy_count"] == 2
    assert result["research_strategy_count"] == 4
    assert result["activity_challenger_count"] == 2
    assert result["activity_leader"] == "v3.7"
    assert [item["version"] for item in result["main_strategies"]] == ["v2.4", "v2.8"]
    assert [item["version"] for item in result["research_strategies"]] == [
        "v3.0",
        "v3.7",
        "v2.9",
        "v3.4",
    ]
    assert [item["version"] for item in result["activity_challengers"]] == ["v3.7", "v2.9"]
    assert all(item["group"] == "main" for item in result["main_strategies"])
    assert all(item["group"] == "research" for item in result["research_strategies"])
