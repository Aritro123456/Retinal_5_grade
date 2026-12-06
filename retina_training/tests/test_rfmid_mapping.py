from retina_training.map_rfmid import map_row
import json
from pathlib import Path
import zipfile
import pytest
from retina_training.map_rfmid import extract_archives


def test_supported_mapping_and_unknowns():
    mapping = {"RVO": ["BRVO", "CRVO"], "NPDR": None, "PDR": None, "Normal": ["WNL"]}
    result = map_row({"BRVO": "0", "CRVO": "1", "DR": "1", "WNL": "0"}, mapping)
    assert result == {"RVO": "1", "NPDR": "?", "PDR": "?", "Normal": "0"}


def test_selected_columns_keep_order_and_values():
    base = Path("retina_training")
    labels = json.loads((base / "labels.json").read_text())
    mapping = json.loads((base / "rfmid_mapping.json").read_text())
    assert labels == ["WNL", "AH", "AION", "ARMD", "BRVO", "CB", "CF", "CL", "CME", "CNV", "CRAO", "CRS", "CRVO", "CSR"]
    row = {label: str(i % 2) for i, label in enumerate(labels)}
    assert map_row(row, mapping) == row


def test_split_extraction_preserves_files_and_rejects_traversal(tmp_path):
    base = tmp_path / "7505822/RFMiD2_0"
    base.mkdir(parents=True)
    for name in ["Validation_set", "Test_set"]:
        with zipfile.ZipFile(base / (name + ".zip"), "w") as archive:
            archive.writestr("example.txt", "archive")
    target = base / "Test_set"
    target.mkdir()
    (target / "example.txt").write_text("existing")
    extract_archives(tmp_path)
    assert (target / "example.txt").read_text() == "existing"
    assert (base / "Validation_set/example.txt").read_text() == "archive"
    with zipfile.ZipFile(base / "Validation_set.zip", "w") as archive:
        archive.writestr("../escape.txt", "bad")
    with pytest.raises(ValueError, match="Unsafe"):
        extract_archives(tmp_path)
