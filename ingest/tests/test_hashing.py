import hashlib
from pathlib import Path

from cs2ingest.hashing import sha256_file


def test_known_vector(tmp_path: Path) -> None:
    path = tmp_path / "abc.dem"
    path.write_bytes(b"abc")
    assert sha256_file(path) == ("ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad")


def test_empty_file(tmp_path: Path) -> None:
    path = tmp_path / "empty.dem"
    path.write_bytes(b"")
    assert sha256_file(path) == hashlib.sha256(b"").hexdigest()


def test_streamed_in_chunks_matches_whole_file(tmp_path: Path) -> None:
    content = bytes(range(256)) * 1000 + b"tail"  # not a multiple of the chunk size
    path = tmp_path / "big.dem"
    path.write_bytes(content)
    expected = hashlib.sha256(content).hexdigest()
    for chunk_size in (1, 7, 4096, len(content), len(content) * 2):
        assert sha256_file(path, chunk_size=chunk_size) == expected


def test_same_bytes_same_hash_different_bytes_different_hash(tmp_path: Path) -> None:
    a = tmp_path / "a.dem"
    b = tmp_path / "b.dem"
    c = tmp_path / "c.dem"
    a.write_bytes(b"match one")
    b.write_bytes(b"match one")
    c.write_bytes(b"match two")
    assert sha256_file(a) == sha256_file(b) != sha256_file(c)
