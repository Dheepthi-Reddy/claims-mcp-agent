import json

from claims_mcp import data_store


# to test all 7 mock policies load
def test_loads_all_seven_mock_policies():
    data = data_store.load_policyholders()
    # to check if the function returns exactly 7 policies
    assert sorted(data) == [f"POL-100{i}" for i in range(1, 8)]

# testing if the file path is injectable
def test_path_is_injectable(tmp_path):
    # creating temporary json file 
    f = tmp_path / "ph.json"
    # writing test data into it
    f.write_text(json.dumps({"POL-X": {"name": "Test"}}))
    # passing the file path into the function
    assert data_store.load_policyholders(f) == {"POL-X":{"name": "Test"}}

# all three plans load from policies.json
def test_loads_three_plans():
    assert sorted(data_store.load_policies()) == ["basic", "premium", "standard"]

def test_missing_escalations_file_is_empty_queue(tmp_path):
    assert data_store.load_escalations(tmp_path / "nope.json") == []


def test_append_escalation_round_trips(tmp_path):
    path = tmp_path / "escalations.json"
    data_store.append_escalation({"ticket_id": "ESC-0001"}, path)
    assert data_store.load_escalations(path) == [{"ticket_id": "ESC-0001"}]