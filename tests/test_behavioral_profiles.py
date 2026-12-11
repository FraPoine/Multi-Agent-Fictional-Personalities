"""Offline contract tests for the authored behavioral intervention catalogue."""

from copy import deepcopy
from hashlib import sha256
import json
import os
import subprocess
import sys

import pytest
from pydantic import ValidationError
import yaml

from multi_agent_personalities.behavioral_profiles import (
    EXPERIMENTAL_CHARACTER_IDS,
    PROFILE_DIRECTORY,
    PROJECT_ROOT,
    load_behavioral_profile,
    load_behavioral_profiles,
)
from multi_agent_personalities.models.behavioral_profile import (
    BehavioralProfile,
    BehavioralProfileCatalog,
)


@pytest.fixture
def definition():
    return yaml.safe_load((PROFILE_DIRECTORY / "sherlock_holmes_v1.yaml").read_text())


@pytest.fixture
def sandbox(tmp_path):
    """Copy real source bytes; never regenerate Personas or repair fingerprints."""
    directory = tmp_path / "profiles"
    directory.mkdir()
    for path in PROFILE_DIRECTORY.glob("*.yaml"):
        data = yaml.safe_load(path.read_text())
        source = data["source_persona"]["path"]
        target = tmp_path / source
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes((PROJECT_ROOT / source).read_bytes())
        (directory / path.name).write_bytes(path.read_bytes())
    return tmp_path, directory


def write_definition(directory, data, name="sherlock_holmes_v1.yaml"):
    path = directory / name
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return path


def test_authored_profiles_against_actual_repository_personas():
    profiles = load_behavioral_profiles()
    assert tuple(p.character_id for p in profiles) == EXPERIMENTAL_CHARACTER_IDS
    assert tuple(p.profile_id for p in profiles) == tuple(
        f"{character}_behavior_v1" for character in EXPERIMENTAL_CHARACTER_IDS
    )
    assert all(p.profile_version == 1 and len(p.tendencies) == 4 for p in profiles)
    for profile in profiles:
        raw = (PROJECT_ROOT / profile.source_persona.path).read_bytes()
        assert sha256(raw).hexdigest() == profile.source_persona.sha256
        persona = json.loads(raw)
        assert persona["character_id"] == profile.character_id
        for tendency in profile.tendencies:
            for ref in tendency.authorship.persona_refs:
                value = persona[ref.field]
                assert (value if ref.index is None else value[ref.index]) == ref.quote


def test_deep_immutability_and_serialization():
    profiles = load_behavioral_profiles()
    catalog = BehavioralProfileCatalog(profiles=profiles)
    assert BehavioralProfileCatalog.model_validate_json(catalog.model_dump_json()) == catalog
    for profile in profiles:
        assert BehavioralProfile.model_validate(profile.model_dump(mode="json")) == profile
        assert BehavioralProfile.model_validate_json(profile.model_dump_json()) == profile
        tendency = profile.tendencies[0]
        ref = tendency.authorship.persona_refs[0]
        for model, field in (
            (catalog, "profiles"), (profile, "character_id"),
            (profile.source_persona, "sha256"), (tendency, "preferred_behavior"),
            (tendency.authorship, "design_interpretation"), (ref, "quote"),
        ):
            with pytest.raises(ValidationError, match="frozen_instance"):
                setattr(model, field, getattr(model, field))
        assert isinstance(profile.tendencies, tuple)
        assert isinstance(tendency.dimensions, tuple)
        assert isinstance(tendency.authorship.persona_refs, tuple)
        with pytest.raises(TypeError):
            profile.tendencies[0] = tendency


@pytest.mark.parametrize("field", ["profile_id", "character_id"])
@pytest.mark.parametrize("value", ["", " ", "Sherlock", "../holmes", "a/b", "_holmes", "holmes_", 1, None])
def test_invalid_identifiers(definition, field, value):
    definition[field] = value
    with pytest.raises(ValidationError):
        BehavioralProfile.model_validate(definition)


@pytest.mark.parametrize("value", [0, 2, -1, "1", True, 1.0, None])
def test_invalid_versions(definition, value):
    definition["profile_version"] = value
    with pytest.raises(ValidationError):
        BehavioralProfile.model_validate(definition)


@pytest.mark.parametrize("location", ["profile", "source", "tendency", "authorship", "reference"])
def test_unknown_fields_are_rejected_at_every_level(definition, location):
    tendency = definition["tendencies"][0]
    target = {
        "profile": definition, "source": definition["source_persona"],
        "tendency": tendency, "authorship": tendency["authorship"],
        "reference": tendency["authorship"]["persona_refs"][0],
    }[location]
    target["unexpected"] = "ignored?"
    with pytest.raises(ValidationError, match="extra_forbidden"):
        BehavioralProfile.model_validate(definition)


@pytest.mark.parametrize("field", ["activation_condition", "attention_priority", "preferred_behavior", "boundaries"])
@pytest.mark.parametrize("value", ["", " \n ", 3, False, None])
def test_tendency_text_requires_nonblank_strings(definition, field, value):
    definition["tendencies"][0][field] = value
    with pytest.raises(ValidationError):
        BehavioralProfile.model_validate(definition)


@pytest.mark.parametrize("mutation", ["missing_field", "empty_tendencies", "bad_tendency_id", "duplicate_tendency", "empty_dimensions", "unknown_dimension", "duplicate_dimension", "empty_refs", "duplicate_refs", "blank_interpretation", "bad_digest"])
def test_invalid_structure(definition, mutation):
    tendency = definition["tendencies"][0]
    if mutation == "missing_field":
        del definition["profile_id"]
    elif mutation == "empty_tendencies":
        definition["tendencies"] = []
    elif mutation == "bad_tendency_id":
        tendency["tendency_id"] = "Not an ID"
    elif mutation == "duplicate_tendency":
        definition["tendencies"].append(deepcopy(tendency))
    elif mutation == "empty_dimensions":
        tendency["dimensions"] = []
    elif mutation == "unknown_dimension":
        tendency["dimensions"] = ["linguistic"]
    elif mutation == "duplicate_dimension":
        tendency["dimensions"] *= 2
    elif mutation == "empty_refs":
        tendency["authorship"]["persona_refs"] = []
    elif mutation == "duplicate_refs":
        tendency["authorship"]["persona_refs"] *= 2
    elif mutation == "blank_interpretation":
        tendency["authorship"]["design_interpretation"] = " "
    else:
        definition["source_persona"]["sha256"] = "not-a-sha256"
    with pytest.raises(ValidationError):
        BehavioralProfile.model_validate(definition)


@pytest.mark.parametrize("mutation", ["unknown_field", "negative_index", "boolean_index", "string_index", "missing_index", "description_with_index", "out_of_range", "wrong_quote", "substring", "blank_quote", "nonstring_quote"])
def test_invalid_persona_references(sandbox, definition, mutation):
    root, directory = sandbox
    ref = definition["tendencies"][0]["authorship"]["persona_refs"][0]
    if mutation == "unknown_field":
        ref["field"] = "display_name"
    elif mutation == "negative_index":
        ref["index"] = -1
    elif mutation == "boolean_index":
        ref["index"] = True
    elif mutation == "string_index":
        ref["index"] = "0"
    elif mutation == "missing_index":
        del ref["index"]
    elif mutation == "description_with_index":
        ref["field"] = "description"
    elif mutation == "out_of_range":
        ref["index"] = 10000
    elif mutation == "wrong_quote":
        ref["quote"] += " (unsupported)"
    elif mutation == "substring":
        ref["quote"] = ref["quote"][:5]
    elif mutation == "blank_quote":
        ref["quote"] = " "
    else:
        ref["quote"] = 42
    with pytest.raises(ValueError):
        load_behavioral_profile(write_definition(directory, definition), project_root=root)


def test_description_reference_without_index(sandbox, definition):
    root, directory = sandbox
    persona = json.loads((root / definition["source_persona"]["path"]).read_bytes())
    definition["tendencies"][0]["authorship"]["persona_refs"] = [
        {"field": "description", "quote": persona["description"]}
    ]
    assert load_behavioral_profile(write_definition(directory, definition), project_root=root)


def test_requested_identity_mismatch():
    with pytest.raises(ValueError, match="requested character"):
        load_behavioral_profile(PROFILE_DIRECTORY / "sherlock_holmes_v1.yaml", expected_character_id="hercule_poirot")


def test_source_identity_mismatch(sandbox, definition):
    root, directory = sandbox
    definition["character_id"] = "hercule_poirot"
    with pytest.raises(ValueError, match="source Persona"):
        load_behavioral_profile(write_definition(directory, definition), project_root=root)


@pytest.mark.parametrize("change", ["expected_digest", "source_bytes"])
def test_fingerprint_mismatch_is_not_repaired(sandbox, definition, change):
    root, directory = sandbox
    source = root / definition["source_persona"]["path"]
    if change == "expected_digest":
        definition["source_persona"]["sha256"] = "0" * 64
    else:
        source.write_bytes(source.read_bytes() + b"\n")
    path = write_definition(directory, definition)
    before = (path.read_bytes(), source.read_bytes())
    with pytest.raises(ValueError, match="fingerprint"):
        load_behavioral_profile(path, project_root=root)
    assert (path.read_bytes(), source.read_bytes()) == before


@pytest.mark.parametrize("path", ["/tmp/persona.json", "../persona.json", "outputs/../../persona.json", "outputs/./persona.json", "outputs//persona.json", "outputs/", ".", "C:/persona.json", r"outputs\persona.json", ""])
def test_invalid_source_paths(sandbox, definition, path):
    root, directory = sandbox
    definition["source_persona"]["path"] = path
    with pytest.raises(ValueError):
        load_behavioral_profile(write_definition(directory, definition), project_root=root)


def test_symlink_escape_is_rejected(sandbox, definition):
    root, directory = sandbox
    # A sibling directory models a source outside the supplied project root.
    project = root / "isolated_project"
    project.mkdir()
    (project / "source.json").symlink_to(root / definition["source_persona"]["path"])
    definition["source_persona"]["path"] = "source.json"
    with pytest.raises(ValueError, match="escapes project root"):
        load_behavioral_profile(write_definition(directory, definition), project_root=project)


def test_contained_symlink_is_allowed(sandbox, definition):
    root, directory = sandbox
    (root / "source.json").symlink_to(root / definition["source_persona"]["path"])
    definition["source_persona"]["path"] = "source.json"
    assert load_behavioral_profile(write_definition(directory, definition), project_root=root)


@pytest.mark.parametrize("target", ["profile", "source"])
def test_missing_files(sandbox, definition, target):
    root, directory = sandbox
    path = directory / "sherlock_holmes_v1.yaml"
    (path if target == "profile" else root / definition["source_persona"]["path"]).unlink()
    with pytest.raises(ValueError, match="unable to"):
        load_behavioral_profile(path, project_root=root)


@pytest.mark.parametrize("payload", ["{broken: [", "!!python/object:builtins.object {}", "- a\n- b", "", "null", "42", "1: value", "profile_id: first\nprofile_id: second", "source_persona:\n  path: first\n  path: second", "tendencies:\n- authorship:\n    persona_refs:\n    - field: reasoning_style\n      field: description"])
def test_malformed_or_duplicate_key_yaml(tmp_path, payload):
    path = tmp_path / "invalid.yaml"
    path.write_text(payload)
    with pytest.raises(ValueError):
        load_behavioral_profile(path)


def test_invalid_encoding(tmp_path):
    path = tmp_path / "invalid.yaml"
    path.write_bytes(b"\xff")
    with pytest.raises(ValueError, match="unable to load"):
        load_behavioral_profile(path)


@pytest.mark.parametrize("case", ["missing", "empty", "duplicate_character", "duplicate_profile", "extra"])
def test_catalogue_completeness_and_uniqueness(sandbox, definition, case):
    root, directory = sandbox
    if case == "missing":
        (directory / "hercule_poirot_v1.yaml").unlink()
    elif case == "empty":
        for path in directory.glob("*.yaml"):
            path.unlink()
    elif case == "duplicate_profile":
        definition["profile_id"] = "hercule_poirot_behavior_v1"
        write_definition(directory, definition)
    elif case == "duplicate_character":
        definition["profile_id"] = "another_profile"
        write_definition(directory, definition, "duplicate.yaml")
    with pytest.raises(ValueError):
        load_behavioral_profiles(directory, project_root=root, expected_character_ids=(
            ("hercule_poirot", "professor_layton") if case == "extra" else EXPERIMENTAL_CHARACTER_IDS
        ))


@pytest.mark.parametrize("expected", [(), "sherlock_holmes", b"sherlock_holmes", ("sherlock_holmes", "sherlock_holmes"), (" ",), (1,), ("unknown",)])
def test_invalid_expected_catalogue(expected):
    with pytest.raises(ValueError):
        load_behavioral_profiles(expected_character_ids=expected)


def test_catalogue_order_comes_from_requested_ids_not_filenames(sandbox):
    root, directory = sandbox
    for i, character in enumerate(EXPERIMENTAL_CHARACTER_IDS):
        (directory / f"{character}_v1.yaml").rename(directory / f"{2-i}.yaml")
    # Unrelated suffixes are intentionally not profile catalogue entries.
    (directory / "ignored.txt").write_text("invalid yaml: [")
    for expected in (EXPERIMENTAL_CHARACTER_IDS, EXPERIMENTAL_CHARACTER_IDS[::-1]):
        first = load_behavioral_profiles(directory, project_root=root, expected_character_ids=expected)
        assert tuple(p.character_id for p in first) == expected
        assert load_behavioral_profiles(directory, project_root=root, expected_character_ids=expected) == first


@pytest.mark.parametrize("first", [
    "multi_agent_personalities.models.behavioral_profile",
    "multi_agent_personalities.behavioral_profiles",
    "multi_agent_personalities.models",
    "multi_agent_personalities.scenario_information",
    "multi_agent_personalities.scenario_execution",
])
def test_fresh_process_imports_and_standalone_loading(first, tmp_path):
    result = subprocess.run(
        [sys.executable, "-c", "\n".join([
            "import importlib, sys",
            "importlib.import_module(sys.argv[1])",
            "if sys.argv[1] == 'multi_agent_personalities.models.behavioral_profile':",
            "    assert 'multi_agent_personalities.behavioral_profiles' not in sys.modules",
            "from multi_agent_personalities.behavioral_profiles import load_behavioral_profiles",
            "assert len(load_behavioral_profiles()) == 3",
            "from multi_agent_personalities.scenario_information import load_scenarios",
            "assert len(load_scenarios()) == 2",
            "from multi_agent_personalities import models",
            "assert all(getattr(models, name) is not None for name in models.__all__)",
        ]), first],
        cwd=tmp_path, env={**os.environ, "PYTHONPATH": str(PROJECT_ROOT / "src")},
        capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr
