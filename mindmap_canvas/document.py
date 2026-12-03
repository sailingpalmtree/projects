"""Validate and normalize the portable, UI-library-independent JSON format."""

import math
import re

MAX_NODES = 1000
MAX_EDGES = 3000
MAX_DEPTH = 20
COLORS = {"teal", "blue", "amber", "rose", "slate", "lavender", "peach", "olive", "seafoam", "clay"}
HANDLES = {"top", "right", "bottom", "left"}
ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,80}$")


def object_value(value, path, keys):
    if not isinstance(value, dict):
        raise ValueError(f"{path} must be an object.")
    unknown = value.keys() - keys
    if unknown:
        raise ValueError(f"{path}: unknown fields: {', '.join(sorted(unknown))}.")
    return value


def text(value, path, limit, allow_empty=False):
    if not isinstance(value, str):
        raise ValueError(f"{path} must be text.")
    value = value.strip()
    if (not allow_empty and not value) or len(value) > limit:
        raise ValueError(f"{path} must contain {'0' if allow_empty else '1'}–{limit} characters.")
    return value


def identifier(value, path):
    if not isinstance(value, str) or not ID_PATTERN.fullmatch(value):
        raise ValueError(f"{path} must be 1–80 letters, digits, underscores or hyphens.")
    return value


def number(value, path, low, high):
    if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:
        raise ValueError(f"{path} must be a finite number between {low} and {high}.")
    return value


def boolean(value, path):
    if not isinstance(value, bool):
        raise ValueError(f"{path} must be true or false.")
    return value


def labels(value, path):
    if not isinstance(value, list) or len(value) > 32:
        raise ValueError(f"{path} must be a list of at most 32 short labels.")
    result, seen = [], set()
    for index, label in enumerate(value):
        label = text(label, f"{path}[{index}]", 60)
        if label.lower() not in seen:
            result.append(label)
            seen.add(label.lower())
    return result


def point(value, path):
    value = object_value(value, path, {"x", "y"})
    return {key: number(value.get(key), f"{path}.{key}", -1_000_000, 1_000_000) for key in ("x", "y")}


def attribute_definitions(value):
    if not isinstance(value, dict) or len(value) > 24:
        raise ValueError("attribute_definitions must be an object with at most 24 fields.")
    result = {}
    for key, options in value.items():
        key = text(key, "attribute definition key", 60).lower()
        if key in result:
            raise ValueError(f"Duplicate attribute definition: {key}.")
        multiple = False
        if isinstance(options, dict):
            definition = object_value(options, f"Definition for {key}", {"values", "multiple"})
            multiple = boolean(definition.get("multiple", False), f"Definition for {key}.multiple")
            options = definition.get("values")
        if not isinstance(options, list) or not 1 <= len(options) <= 50:
            raise ValueError(f"Options for {key} must be a list of 1–50 values.")
        clean, seen = [], set()
        for option in options:
            option = text(option, f"Options for {key}", 160)
            if option.lower() in seen:
                raise ValueError(f"Duplicate option for {key}: {option}.")
            seen.add(option.lower())
            clean.append(option)
        result[key] = {"values": clean, "multiple": True} if multiple else clean
    return result


def attributes(value, path, definitions):
    if not isinstance(value, dict) or len(value) > 32:
        raise ValueError(f"{path} must be an object with at most 32 key/value pairs.")
    result = {}
    for key, item in value.items():
        key = text(key, f"{path} key", 60).lower()
        if key in result:
            raise ValueError(f"{path} has a duplicate key: {key}.")
        definition = definitions.get(key)
        multiple = isinstance(definition, dict)
        options = definition["values"] if multiple else definition
        is_list = isinstance(item, list)
        items = item if is_list else [item]
        if not 1 <= len(items) <= 50:
            raise ValueError(f"{path}.{key} must contain 1–50 values.")
        clean, seen = [], set()
        for index, entry in enumerate(items):
            entry = text(entry, f"{path}.{key}[{index}]", 160)
            if options is not None:
                canonical = next((option for option in options if option.lower() == entry.lower()), None)
                if canonical is None:
                    raise ValueError(f"{path}.{key}: “{entry}” is not an allowed value. Choose from: {', '.join(options)}.")
                entry = canonical
            if entry.lower() not in seen:
                clean.append(entry)
                seen.add(entry.lower())
        if options is not None and not multiple and len(clean) > 1:
            raise ValueError(f"{path}.{key} allows only one value. Enable multiple values for this field or reassign its elements first.")
        result[key] = clean if multiple or (is_list and options is None) else clean[0]
    return result


def validate_document(value):
    """Return canonical JSON data or raise an actionable ValueError."""
    value = object_value(value, "document", {"version", "name", "nodes", "edges", "viewport", "filters", "attribute_definitions"})
    if type(value.get("version")) is not int or value["version"] != 1:
        raise ValueError("document.version must be 1.")
    result = {"version": 1, "name": text(value.get("name"), "document.name", 160)}
    definitions = attribute_definitions(value.get("attribute_definitions", {}))
    result["attribute_definitions"] = definitions
    nodes = value.get("nodes")
    edges = value.get("edges")
    if not isinstance(nodes, list) or len(nodes) > MAX_NODES:
        raise ValueError(f"document.nodes must be a list of at most {MAX_NODES} boxes.")
    if not isinstance(edges, list) or len(edges) > MAX_EDGES:
        raise ValueError(f"document.edges must be a list of at most {MAX_EDGES} connections.")
    result["nodes"] = []
    by_id = {}
    for index, node in enumerate(nodes):
        path = f"nodes[{index}]"
        node = object_value(node, path, {
            "id", "title", "labels", "parent_id", "position", "size",
            "collapsed", "labels_collapsed", "color",
            "description", "description_collapsed", "attributes",
        })
        node_id = identifier(node.get("id"), f"{path}.id")
        if node_id in by_id:
            raise ValueError(f"Duplicate box id: {node_id}.")
        parent = node.get("parent_id")
        if parent is not None:
            parent = identifier(parent, f"{path}.parent_id")
        size = object_value(node.get("size", {"width": 248, "height": 156}), f"{path}.size", {"width", "height"})
        color = node.get("color", "teal")
        if not isinstance(color, str) or color not in COLORS:
            raise ValueError(f"{path}.color must be one of {', '.join(sorted(COLORS))}.")
        clean = {
            "id": node_id,
            "title": text(node.get("title"), f"{path}.title", 160),
            "labels": labels(node.get("labels", []), f"{path}.labels"),
            "description": text(node.get("description", ""), f"{path}.description", 10000, allow_empty=True),
            "description_collapsed": boolean(node.get("description_collapsed", False), f"{path}.description_collapsed"),
            "attributes": attributes(node.get("attributes", {}), f"{path}.attributes", definitions),
            "parent_id": parent,
            "position": point(node.get("position"), f"{path}.position"),
            "size": {
                "width": number(size.get("width"), f"{path}.size.width", 180, 8000),
                "height": number(size.get("height"), f"{path}.size.height", 100, 8000),
            },
            "collapsed": boolean(node.get("collapsed", False), f"{path}.collapsed"),
            "labels_collapsed": boolean(node.get("labels_collapsed", False), f"{path}.labels_collapsed"),
            "color": color,
        }
        by_id[node_id] = clean
        result["nodes"].append(clean)
    for node in result["nodes"]:
        seen = {node["id"]}
        parent = node["parent_id"]
        while parent is not None:
            if parent not in by_id:
                raise ValueError(f"Box {node['id']} refers to missing parent {parent}.")
            if parent in seen:
                raise ValueError("Boxes cannot be nested inside themselves or their descendants.")
            seen.add(parent)
            if len(seen) > MAX_DEPTH + 1:
                raise ValueError(f"Nesting may not exceed {MAX_DEPTH} levels below the root.")
            parent = by_id[parent]["parent_id"]

    # React Flow requires ancestors before children, regardless of import order.
    def depth(node):
        count, parent = 0, node["parent_id"]
        while parent:
            count += 1
            parent = by_id[parent]["parent_id"]
        return count

    result["nodes"].sort(key=depth)
    result["edges"] = []
    edge_ids = set()
    for index, edge in enumerate(edges):
        path = f"edges[{index}]"
        edge = object_value(edge, path, {
            "id", "source", "target", "source_handle", "target_handle",
            "title", "labels", "labels_collapsed",
            "attributes",
        })
        edge_id = identifier(edge.get("id"), f"{path}.id")
        if edge_id in edge_ids:
            raise ValueError(f"Duplicate connection id: {edge_id}.")
        edge_ids.add(edge_id)
        clean = {"id": edge_id}
        for endpoint in ("source", "target"):
            clean[endpoint] = identifier(edge.get(endpoint), f"{path}.{endpoint}")
            if clean[endpoint] not in by_id:
                raise ValueError(f"{path}.{endpoint} refers to a missing box.")
        if clean["source"] == clean["target"]:
            raise ValueError("A connection must join two different boxes.")
        for handle, default in (("source_handle", "right"), ("target_handle", "left")):
            side = edge.get(handle, default)
            if not isinstance(side, str) or side not in HANDLES:
                raise ValueError(f"{path}.{handle} must be top, right, bottom or left.")
            clean[handle] = side
        clean.update(
            title=text(edge.get("title", ""), f"{path}.title", 160, allow_empty=True),
            labels=labels(edge.get("labels", []), f"{path}.labels"),
            attributes=attributes(edge.get("attributes", {}), f"{path}.attributes", definitions),
            labels_collapsed=boolean(edge.get("labels_collapsed", False), f"{path}.labels_collapsed"),
        )
        result["edges"].append(clean)
    viewport = object_value(value.get("viewport", {"x": 0, "y": 0, "zoom": 1}), "viewport", {"x", "y", "zoom"})
    result["viewport"] = {
        "x": number(viewport.get("x"), "viewport.x", -1_000_000, 1_000_000),
        "y": number(viewport.get("y"), "viewport.y", -1_000_000, 1_000_000),
        "zoom": number(viewport.get("zoom"), "viewport.zoom", 0.05, 4),
    }
    filters = object_value(value.get("filters", {}), "filters", {"include", "exclude", "max_depth"})
    max_depth = filters.get("max_depth")
    if max_depth is not None and (type(max_depth) is not int or not 0 <= max_depth <= MAX_DEPTH):
        raise ValueError(f"filters.max_depth must be null or an integer from 0 to {MAX_DEPTH}.")
    result["filters"] = {
        "include": labels(filters.get("include", []), "filters.include"),
        "exclude": labels(filters.get("exclude", []), "filters.exclude"),
        "max_depth": max_depth,
    }
    return result
