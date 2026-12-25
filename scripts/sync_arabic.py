"""Build an Arabic-only copy of the Keiyoushi index (index.pb). APK/JAR links stay upstream."""
import gzip
import json
import pathlib
import urllib.request

BASE = "https://raw.githubusercontent.com/keiyoushi/extensions/repo/"
OUT = pathlib.Path("repo/index.pb")


def fetch(name):
    req = urllib.request.Request(BASE + name, headers={"User-Agent": "arabic-hub/1.0"})
    with urllib.request.urlopen(req, timeout=60) as res:
        return res.read()


def read_varint(buf, i):
    value = shift = 0
    while True:
        byte = buf[i]
        i += 1
        value |= (byte & 0x7F) << shift
        if byte < 0x80:
            return value, i
        shift += 7


def write_varint(n):
    out = bytearray()
    while n > 0x7F:
        out.append((n & 0x7F) | 0x80)
        n >>= 7
    out.append(n)
    return bytes(out)


def fields(buf):
    """Yield (field_number, wire_type, raw_bytes, payload) for a protobuf message."""
    i = 0
    while i < len(buf):
        start = i
        key, i = read_varint(buf, i)
        number, wire = key >> 3, key & 7
        payload = b""
        if wire == 0:
            _, i = read_varint(buf, i)
        elif wire == 1:
            i += 8
        elif wire == 5:
            i += 4
        elif wire == 2:
            size, i = read_varint(buf, i)
            payload = buf[i:i + size]
            i += size
        else:
            raise ValueError(f"Unsupported wire type {wire}")
        yield number, wire, buf[start:i], payload


def main():
    listing = json.loads(fetch("index.json"))["extensionList"]["extensions"]
    wanted = {
        e["packageName"].encode()
        for e in listing
        if ".extension.ar." in e["packageName"]
        and e.get("contentWarning") != "CONTENT_WARNING_NSFW"
    }
    if not wanted:
        raise RuntimeError("No Arabic extensions found; keeping the old index.")

    raw = fetch("index.pb")
    zipped = raw[:2] == b"\x1f\x8b"
    data = gzip.decompress(raw) if zipped else raw

    top = list(fields(data))
    list_number = max((f for f in top if f[1] == 2), key=lambda f: len(f[3]))[0]
    result = bytearray()
    kept = 0
    for number, _, chunk, payload in top:
        if number != list_number:
            result += chunk
            continue
        body = bytearray()
        for _, _, entry, inner in fields(payload):
            if any(value in wanted for _, wire, _, value in fields(inner) if wire == 2):
                body += entry
                kept += 1
        result += write_varint((number << 3) | 2) + write_varint(len(body)) + body

    if kept != len(wanted):
        raise RuntimeError(f"Expected {len(wanted)} entries, matched {kept}.")

    OUT.parent.mkdir(exist_ok=True)
    out = bytes(result)
    OUT.write_bytes(gzip.compress(out, mtime=0) if zipped else out)
    print(f"Published {kept} Arabic extensions.")


if __name__ == "__main__":
    main()
