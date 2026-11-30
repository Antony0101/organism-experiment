"""Exact array bytes and malformed payloads for the v1 JSON wire format."""

import base64
import json
import zlib

import numpy as np
import pytest

from simworld.errors import SerializationError
from simworld.layers import Layer
from simworld.serialization import _decode_array, _encode_array


def _sources():
    scalar = Layer("terrain", 3, 2, dtype=np.int16)
    scalar.data[:] = [[0, 1, -2], [32767, -32768, 5]]
    vector = Layer("velocity", 3, 2, dtype=np.float32, shape=(2,))
    vector.data[:] = np.arange(12, dtype=np.float32).reshape(2, 3, 2) / 4
    opposite_endian = ">f8" if np.little_endian else "<f8"
    special = np.array([[0.0, -0.0, np.inf], [-np.inf, np.nan, 1.25]],
                       dtype=opposite_endian)
    noncontiguous = np.arange(48, dtype=np.float32).reshape(4, 6, 2)[::-2, ::2, ::-1]
    assert not noncontiguous.flags.c_contiguous
    return [scalar.data, vector.data, special, noncontiguous,
            np.empty((0, 3, 2), dtype=np.uint8), np.array(-0.0)]


@pytest.mark.parametrize("source", _sources(),
                         ids=["scalar-layer", "vector-layer", "endian-and-special-values",
                              "noncontiguous", "empty", "zero-dimensional"])
def test_json_roundtrip_preserves_exact_bytes_dtype_shape_and_independent_storage(source):
    original = source.tobytes()
    payload = json.loads(json.dumps(_encode_array(source)))
    restored = _decode_array(payload)
    assert restored.dtype.str == source.dtype.str
    assert restored.shape == source.shape
    assert restored.tobytes() == original
    assert restored.flags.writeable and restored.flags.owndata
    assert not np.shares_memory(source, restored)
    if restored.size:
        restored.flat[0] = 17
        assert source.tobytes() == original
        assert _decode_array(payload).tobytes() == original


def test_encoder_matches_the_v1_envelope_and_standard_library_readers():
    source = np.arange(300, dtype=np.int16).reshape(10, 30)
    payload = _encode_array(source)
    assert list(payload) == ["dtype", "shape", "data"]
    assert payload["dtype"] == source.dtype.str
    assert payload["shape"] == [10, 30]
    assert isinstance(payload["data"], str)
    compressed = base64.b64decode(payload["data"], validate=True)
    assert compressed == zlib.compress(source.tobytes(), 3)
    assert zlib.decompress(compressed) == source.tobytes()


def _payload(*, dtype="<i2", shape=None, raw=b"\x01\x00\x02\x00"):
    return {"dtype": dtype, "shape": [1, 2] if shape is None else shape,
            "data": base64.b64encode(zlib.compress(raw, 3)).decode("ascii")}


def test_decoder_accepts_an_independently_built_payload():
    result = _decode_array(_payload(dtype=">i2", raw=b"\x00\x01\xff\xfe"))
    assert result.dtype.str == ">i2"
    assert result.tolist() == [[1, -2]]


@pytest.mark.parametrize("payload", [None, [], "array",
                                     {"shape": [1, 2], "data": ""},
                                     {"dtype": "<i2", "data": ""},
                                     {"dtype": "<i2", "shape": [1, 2]}])
def test_decoder_rejects_missing_or_invalid_envelopes(payload):
    with pytest.raises(SerializationError, match="[Aa]rray"):
        _decode_array(payload)


@pytest.mark.parametrize("shape", ["1,2", 2, None, [-1, 2], [1.0, 2], [True, 2]])
def test_decoder_rejects_invalid_shapes_without_numpy_shape_inference(shape):
    payload = _payload()
    payload["shape"] = shape
    with pytest.raises(SerializationError, match="shape"):
        _decode_array(payload)


@pytest.mark.parametrize("dtype", [None, "not-a-dtype", "O", "|V0", [["x", "<i4"]]])
def test_decoder_rejects_invalid_or_unsupported_dtypes(dtype):
    with pytest.raises(SerializationError, match="dtype"):
        _decode_array(_payload(dtype=dtype))


@pytest.mark.parametrize("encoded", [None, 42, b"eF4=", "not base64!", "\u00e9",
                                     base64.b64encode(b"not zlib").decode("ascii"),
                                     base64.b64encode(zlib.compress(b"abcd")[:-1]).decode("ascii")])
def test_decoder_rejects_nontext_base64_corruption_and_truncated_compression(encoded):
    payload = _payload()
    payload["data"] = encoded
    with pytest.raises(SerializationError, match="[Aa]rray"):
        _decode_array(payload)


@pytest.mark.parametrize("shape,raw", [([2, 2], b"\x01\x00\x02\x00"),
                                       ([1, 2], b"\x01\x00\x02"),
                                       ([], b""), ([0, 2], b"\x01\x00")])
def test_decoder_rejects_byte_counts_inconsistent_with_shape_and_dtype(shape, raw):
    with pytest.raises(SerializationError, match="shape|bytes"):
        _decode_array(_payload(shape=shape, raw=raw))


@pytest.mark.parametrize("source", [np.array([object()], dtype=object),
                                    np.zeros((2, 3), dtype=[("x", "<i4"), ("y", "<f4")]),
                                    np.empty((2, 3), dtype="V0")],
                         ids=["object", "structured", "zero-itemsize"])
def test_encoder_rejects_dtypes_that_the_v1_wire_format_cannot_restore(source):
    with pytest.raises(SerializationError, match="dtype"):
        _encode_array(source)


def test_encoder_requires_an_array():
    with pytest.raises(SerializationError, match="[Aa]rray"):
        _encode_array([[1, 2]])
