import io
import zipfile

import pyarrow.parquet as pq
import pytest

from trade_risk_collector import config, parse

TS = "20261016170000"


def make_zip(text: str, compression=zipfile.ZIP_DEFLATED) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression) as z:
        z.writestr(f"{TS}.gkg.csv", text)
    return buf.getvalue()


def gkg_row(extras: str) -> str:
    row = [""] * len(config.GKG_COLUMNS)
    row[0], row[1], row[-1] = f"{TS}-0", TS, extras
    return "\t".join(row) + "\n"


def flip_middle_byte(data: bytes) -> bytes:
    i = len(data) // 2
    return data[:i] + bytes([data[i] ^ 0xFF]) + data[i + 1:]


def empty_archive() -> bytes:
    buf = io.BytesIO()
    zipfile.ZipFile(buf, "w").close()
    return buf.getvalue()


CORRUPT = {
    "not a zip": lambda z: b"<html>Service Unavailable</html>",
    "empty bytes": lambda z: b"",
    "truncated": lambda z: z[: len(z) // 2],
    "bad CRC": lambda z: z.replace(b"Tariffs rise", b"Tariffs RISE"),  # gkg_zip is stored uncompressed
    "bad deflate stream": lambda z: flip_middle_byte(make_zip("GKG row\t" * 5000)),
    "no members": lambda z: empty_archive(),
}


def test_zip_ok_accepts_valid_zip(gkg_zip):
    assert parse.zip_ok(gkg_zip)
    assert parse.zip_ok(make_zip(""))  # a valid batch with no rows is not corrupt


@pytest.mark.parametrize("corrupt", CORRUPT.values(), ids=CORRUPT.keys())
def test_zip_ok_rejects_corrupt_zip(gkg_zip, corrupt):
    assert not parse.zip_ok(corrupt(gkg_zip))


def parquet_schema(df):
    buf = io.BytesIO()
    df.to_parquet(buf, index=False)
    return pq.read_schema(io.BytesIO(buf.getvalue()))


def test_timestamp_schema_does_not_depend_on_content():
    with_pub = gkg_row(f"<PAGE_TITLE>T</PAGE_TITLE><PAGE_PRECISEPUBTIMESTAMP>{TS}</PAGE_PRECISEPUBTIMESTAMP>")
    expected = parquet_schema(parse.parse_gkg(make_zip(with_pub), TS))
    assert str(expected.field("pub_time").type) == "timestamp[us, tz=UTC]"
    assert str(expected.field("crawl_time").type) == "timestamp[us, tz=UTC]"

    no_pub = parse.parse_gkg(make_zip(gkg_row("<PAGE_TITLE>T</PAGE_TITLE>")), TS)  # every pub_time null
    empty = parse.parse_gkg(make_zip(""), TS)
    assert len(empty) == 0 and no_pub["pub_time"].isna().all()
    for df in (no_pub, empty):
        assert parquet_schema(df).remove_metadata().equals(expected.remove_metadata())
