from pathlib import Path


ROOT = Path(__file__).parents[2]
PERSONAS = ROOT / "docs" / "sprint2" / "vuong020304" / "customer_persona_experiment.md"
PRODUCT_BACKLOG = ROOT / "BACKLOG" / "PRODUCT_BACKLOG.md"
SPRINT_BACKLOG = ROOT / "BACKLOG" / "SPRINT_2_SEGMENTATION_INSIGHT.md"
TASK_CHECKLIST = ROOT / "BACKLOG" / "TASK_CHECKLIST.md"
MY_SPRINT_TASKS = ROOT / "MY_SPRINT_TASKS.md"


def test_persona_experiment_covers_required_personas_and_governance():
    text = PERSONAS.read_text(encoding="utf-8")

    for persona in ("Luxury Traveler", "Family Traveler", "Business Traveler"):
        assert persona in text

    for required_statement in (
        "## 2. Feature-support matrix",
        "segment IN {VIP, High Value}",
        "Churn Risk, VIP, High Value, New Customer, Inactive, hoặc Potential",
        "`party_size`",
        "`child_count`",
        "`family_room_signal`",
        "party_size",
        "`trip_purpose`",
        "`corporate_account_id`",
        "`company_booking_signal`",
        "trip_purpose",
        "`gender`, `nationality`, `favorite_location`, `favorite_hotel_id`, và",
        "không được dùng làm proxy",
        "documentation-only",
        "may overlap",
        "exactly one primary segment",
        "not evaluable",
    ):
        assert required_statement in text


def test_persona_experiment_trackers_mark_the_artifact_done():
    artifact = "[Bộ persona thử nghiệm và ánh xạ feature](../docs/sprint2/vuong020304/customer_persona_experiment.md)"

    for tracker in (PRODUCT_BACKLOG, SPRINT_BACKLOG):
        text = tracker.read_text(encoding="utf-8")
        task_line = next(line for line in text.splitlines() if line.startswith("| `S2-C360-05`"))
        assert artifact in task_line
        assert task_line.endswith("| DONE |")

    checklist = TASK_CHECKLIST.read_text(encoding="utf-8")
    task_line = next(line for line in checklist.splitlines() if "`S2-C360-05`" in line)
    assert task_line.startswith("- [x] `S2-C360-05`")
    assert "**Trạng thái:** `DONE`" in task_line
    assert "artifact: [Customer Persona Experiment](../docs/sprint2/vuong020304/customer_persona_experiment.md)" in task_line


def test_persona_experiment_updates_local_tracker_and_deferred_intro():
    local_tracker = MY_SPRINT_TASKS.read_text(encoding="utf-8")
    assert "13/23 task bắt buộc hoàn thành" in local_tracker
    assert "3 task P2 ở `DEFERRED`" in local_tracker

    task_line = next(line for line in local_tracker.splitlines() if line.startswith("| `S2-C360-05`"))
    assert "[Persona thử nghiệm và ánh xạ feature](docs/sprint2/vuong020304/customer_persona_experiment.md)" in task_line
    assert task_line.endswith("| `DONE` |")

    checklist = TASK_CHECKLIST.read_text(encoding="utf-8")
    assert "Các task sau không tính vào Sprint Goal bắt buộc; task chưa triển khai giữ `P2 / DEFERRED`." in checklist
