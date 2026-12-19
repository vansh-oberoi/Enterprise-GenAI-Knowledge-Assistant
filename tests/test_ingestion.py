import pytest
from app.ingestion import extract_file, chunk_units

def test_text_ingestion_and_chunking():
    units = extract_file('policy.txt', b'Annual leave policy. ' * 30)
    assert len(units) == 1
    chunks = chunk_units('policy.txt', units, chunk_size=150, overlap=20)
    assert len(chunks) > 1
    assert all(chunk['metadata']['source'] == 'policy.txt' for chunk in chunks)

def test_unsupported_file_type():
    with pytest.raises(ValueError):
        extract_file('archive.exe', b'not allowed')

def test_invalid_chunk_overlap():
    units = extract_file('policy.txt', b'Some policy text')
    with pytest.raises(ValueError):
        chunk_units('policy.txt', units, chunk_size=100, overlap=100)


def test_csv_lexical_values_and_blanks_preserved():
    units = extract_file("catalog.csv", b"id,region,ratio,notes\n00042,NA,1.200,\n")
    assert units[0]["metadata"]["row"] == 2
    assert units[0]["text"] == "id: 00042 | region: NA | ratio: 1.200 | notes: "
