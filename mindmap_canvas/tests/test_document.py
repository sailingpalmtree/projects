import copy

import pytest

from mindmap_canvas.document import validate_document


def test_full_document_round_trips(document):
    """Validation preserves editable content and view state."""
    assert validate_document(document) == document
    assert next(node for node in document["nodes"] if node["id"] == "gateway")["attributes"]["priority"] == "high"


@pytest.mark.parametrize("labels,expected", [
    (["backend", "Backend", " critical "], ["backend", "critical"]),
    ([], []),
])
def test_labels_normalize_without_losing_extra_labels(document, labels, expected):
    """Case-insensitive duplicates disappear, but distinct labels remain."""
    document["nodes"][0]["labels"] = labels
    assert validate_document(document)["nodes"][0]["labels"] == expected


@pytest.mark.parametrize("field,value", [
    ("title", "x" * 161),
    ("title", ""),
    ("description", "x" * 10001),
    ("color", "bright-red"),
    ("labels", ["x" * 61]),
    ("labels", ["x"] * 33),
    ("collapsed", "false"),
    ("description_collapsed", "false"),
    ("description_collapsed", 1),
    ("description_collapsed", None),
    ("position", {"x": float("nan"), "y": 0}),
    ("position", {"x": True, "y": 0}),
    ("size", {"width": 0, "height": 140}),
    ("parent_id", "missing-parent"),
    ("id", "<script>"),
])
def test_malformed_box_fields_are_rejected(document, field, value):
    """Invalid box data cannot enter the database through import or save."""
    document["nodes"][0][field] = value
    with pytest.raises(ValueError):
        validate_document(document)


def test_cycles_are_rejected(document):
    """A box cannot become its own ancestor."""
    next(node for node in document["nodes"] if node["id"] == "platform")["parent_id"] = "gateway"
    with pytest.raises(ValueError, match="descendants"):
        validate_document(document)


def test_duplicate_box_ids_are_rejected(document):
    """Connections cannot ambiguously refer to multiple boxes."""
    document["nodes"].append(copy.deepcopy(document["nodes"][0]))
    with pytest.raises(ValueError, match="Duplicate box"):
        validate_document(document)


def test_child_before_parent_is_sorted_without_moving_it(document):
    """Imported children retain relative coordinates after topological ordering."""
    document["nodes"].reverse()
    clean = validate_document(document)
    ids = [node["id"] for node in clean["nodes"]]
    assert ids.index("platform") < ids.index("gateway")
    assert next(node for node in clean["nodes"] if node["id"] == "gateway")["position"] == {"x": 36, "y": 146}


@pytest.mark.parametrize("field,value", [
    ("source", "missing"),
    ("source", "gateway"),
    ("source_handle", "unknown"),
    ("labels_collapsed", 1),
])
def test_invalid_connections_are_rejected(document, field, value):
    """Every arc has valid, distinct endpoints and valid display state."""
    document["edges"][0][field] = value
    with pytest.raises(ValueError):
        validate_document(document)


@pytest.mark.parametrize("version", [2, True, "1", None])
def test_unsupported_versions_are_rejected(document, version):
    """The importer never silently interprets a different document format."""
    document["version"] = version
    with pytest.raises(ValueError, match="version"):
        validate_document(document)


def test_deep_nesting_is_rejected(document):
    """Imported graphs cannot exceed the supported depth."""
    prototype = document["nodes"][0]
    document["edges"] = []
    document["nodes"] = [
        {**prototype, "id": f"box-{index}", "parent_id": f"box-{index - 1}" if index else None}
        for index in range(22)
    ]
    with pytest.raises(ValueError, match="20 levels"):
        validate_document(document)


def test_description_retains_long_multiline_text(document):
    """Notes are not forced into a short title or label."""
    description = "Long notes\n" * 700
    document["nodes"][0]["description"] = description
    assert validate_document(document)["nodes"][0]["description"] == description.strip()


@pytest.mark.parametrize("collapsed", [False, True])
def test_description_collapse_state_round_trips_without_losing_text(document, collapsed):
    """Description visibility is independent of other collapse states and preserves notes."""
    node = document["nodes"][0]
    node.update(description="Longer notes", description_collapsed=collapsed, labels_collapsed=True)
    clean = validate_document(document)["nodes"][0]
    assert clean["description_collapsed"] is collapsed
    assert clean["description"] == "Longer notes"
    assert clean["labels_collapsed"] is True
    assert clean["collapsed"] is False


def test_older_documents_default_descriptions_to_expanded(document):
    """Canvases without the new flag keep their descriptions visible."""
    del document["nodes"][0]["description_collapsed"]
    assert validate_document(document)["nodes"][0]["description_collapsed"] is False


def test_predefined_attribute_values_are_enforced(document):
    """A dropdown-backed field cannot store values outside its definition."""
    document["nodes"][1]["attributes"]["priority"] = "urgent"
    with pytest.raises(ValueError, match="not an allowed value"):
        validate_document(document)


def test_predefined_and_freeform_attributes_coexist(document):
    """Defined values normalize in case while custom text remains intact."""
    document["nodes"][1]["attributes"] = {"Priority": "HIGH", "owner": "Some team"}
    assert validate_document(document)["nodes"][1]["attributes"] == {"priority": "high", "owner": "Some team"}


def test_arcs_can_store_attributes(document):
    """Attribute definitions also apply to connection properties."""
    document["edges"][0]["attributes"]["priority"] = "unknown"
    with pytest.raises(ValueError, match="not an allowed value"):
        validate_document(document)


@pytest.mark.parametrize("definitions", [
    {"priority": []},
    {"priority": ["high", "HIGH"]},
    {"": ["value"]},
    {"priority": "high"},
    {"priority": ["x"] * 51},
])
def test_malformed_attribute_definitions_are_rejected(document, definitions):
    """Choice sets have nonempty unique names and values."""
    document["attribute_definitions"] = definitions
    with pytest.raises(ValueError):
        validate_document(document)


def test_removing_definition_preserves_existing_freeform_values(document):
    """Deleting a choice definition never deletes assigned data."""
    document["attribute_definitions"] = {}
    assert next(node for node in validate_document(document)["nodes"] if node["id"] == "gateway")["attributes"]["priority"] == "high"


@pytest.mark.parametrize("collection", ["nodes", "edges"])
def test_multiple_attribute_choices_are_canonicalized_and_deduplicated(document, collection):
    """Nodes and arcs retain all selected choices, using their defined spelling."""
    document["attribute_definitions"]["KPI"] = document["attribute_definitions"].pop("kpi")
    document[collection][0]["attributes"] = {"KPI": [" throughput ", "STABILITY", "Throughput"]}
    clean = validate_document(document)
    assert clean[collection][0]["attributes"] == {"kpi": ["Throughput", "Stability"]}
    assert clean["attribute_definitions"]["kpi"]["multiple"] is True


def test_enabling_multiple_values_preserves_existing_single_assignments(document):
    """An existing single-select field can become multi-select without data loss."""
    document["attribute_definitions"]["priority"] = {"values": ["high", "medium", "low"], "multiple": True}
    clean = validate_document(document)
    assert next(node for node in clean["nodes"] if node["id"] == "gateway")["attributes"]["priority"] == ["high"]


def test_disabling_multiple_values_with_one_selection_preserves_that_value(document):
    """A one-value list can safely become a legacy single-select string."""
    document["nodes"][0]["attributes"] = {"kpi": ["Stability"]}
    document["attribute_definitions"]["kpi"] = ["Throughput", "Stability"]
    assert validate_document(document)["nodes"][0]["attributes"] == {"kpi": "Stability"}


def test_disabling_multiple_values_with_several_selections_is_rejected(document):
    """Changing a definition must not silently discard extra selections."""
    document["attribute_definitions"]["kpi"] = ["Throughput", "Stability"]
    with pytest.raises(ValueError, match="allows only one value"):
        validate_document(document)


def test_removing_multi_value_definition_preserves_editable_list(document):
    """Deleting a multi-select definition retains all selections as free text."""
    del document["attribute_definitions"]["kpi"]
    assert validate_document(document)["nodes"][0]["attributes"]["kpi"] == ["Throughput", "Stability"]


def test_multi_value_attribute_rejects_any_choice_outside_the_definition(document):
    """One valid choice does not excuse an invalid second choice."""
    document["nodes"][0]["attributes"]["kpi"] = ["Throughput", "Not a KPI"]
    with pytest.raises(ValueError, match="Not a KPI.*not an allowed value"):
        validate_document(document)


@pytest.mark.parametrize("value", [[], [""], ["x" * 161], [7], [["Throughput"]], ["Throughput"] * 51])
def test_malformed_attribute_lists_are_rejected(document, value):
    """Attribute lists have bounded counts and nonempty short text values."""
    document["nodes"][0]["attributes"]["kpi"] = value
    with pytest.raises(ValueError):
        validate_document(document)


@pytest.mark.parametrize("definition", [
    {"values": [], "multiple": True},
    {"values": ["x", "X"], "multiple": True},
    {"values": ["x"], "multiple": "yes"},
    {"values": ["x"], "multiple": 1},
    {"multiple": True},
    {"values": ["x"], "multiple": True, "unknown": True},
])
def test_malformed_multi_value_definitions_are_rejected(document, definition):
    """Multi-select definitions enforce the same limits and strict field types."""
    document["attribute_definitions"]["kpi"] = definition
    with pytest.raises(ValueError):
        validate_document(document)


def test_freeform_attribute_lists_keep_text_and_remove_duplicate_values(document):
    """Lists remain usable without predefined choices, with case-insensitive deduplication."""
    document["nodes"][0]["attributes"] = {"teams": [" Platform ", "Operations", "platform"]}
    assert validate_document(document)["nodes"][0]["attributes"] == {"teams": ["Platform", "Operations"]}


def test_filter_selections_and_colors_are_persistable(document):
    """View settings and pastel colors survive the portable format."""
    document["nodes"][0]["color"] = "rose"
    document["filters"] = {"include": ["backend", "critical"], "exclude": ["deprecated"], "max_depth": 2}
    clean = validate_document(document)
    assert clean["filters"] == document["filters"]
    assert clean["nodes"][0]["color"] == "rose"


def test_unknown_fields_are_not_silently_discarded(document):
    """Typos or unsupported data produce a useful import error."""
    document["nodes"][0]["colour"] = "rose"
    with pytest.raises(ValueError, match="unknown fields: colour"):
        validate_document(document)
