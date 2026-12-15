"""Fetch a sample of mainnet blocks as raw consensus bytes.

Sampling design: blocks spaced 144 apart (about one day of blocks) walking back
from a fixed anchor height, so the sample spans roughly a month rather than
concentrating in one stretch of traffic. The anchor is pinned in the manifest so
the sample is reproducible.

With raw/manifest.json present, the sample is the one it pins. A pinned block is
fetched by its hash only when no matching copy exists locally, and every block,
cached or fetched, must match its manifest entry before it is kept: byte length,
header hash, transaction count, and the merkle root of its transactions. Any
mismatch stops the run instead of letting a different sample reach the analysis.
Witness data is outside these checks; the analysis reads none of it.

Without a manifest, a new sample is drawn from ANCHOR, STRIDE and COUNT, and a
manifest is written for it.
"""
import hashlib, json, os, sys, time, urllib.request

from parse_block import Reader

MIRRORS = ["https://blockstream.info/api", "https://mempool.space/api"]
OUT = "raw/blocks"
MANIFEST = "raw/manifest.json"
ANCHOR = int(os.environ.get("ANCHOR", "966300"))
STRIDE = int(os.environ.get("STRIDE", "144"))
COUNT = int(os.environ.get("COUNT", "31"))


def get(path, binary=False, tries=6, check=None):
    last = None
    for attempt in range(tries):
        base = MIRRORS[attempt % len(MIRRORS)]
        try:
            req = urllib.request.Request(base + path, headers={"User-Agent": "research/1.0"})
            with urllib.request.urlopen(req, timeout=120) as r:
                d = r.read()
            problem = check(d) if check else None
            if problem:
                raise ValueError(f"{base}{path}: {problem}")
            return d if binary else d.decode()
        except Exception as e:
            last = e
            time.sleep(2 + 3 * attempt)
    raise RuntimeError(f"failed {path}: {last}")


def dsha256(b):
    return hashlib.sha256(hashlib.sha256(b).digest()).digest()


def txids(block):
    """Transaction ids in block order, each hashed over its non-witness serialisation."""
    r = Reader(block)
    r.take(80)
    ids = []
    for _ in range(r.varint()):
        version = r.take(4)
        segwit = block[r.i:r.i + 2] == b"\x00\x01"
        if segwit:
            r.take(2)
        start = r.i
        n_in = r.varint()
        for _ in range(n_in):
            r.take(36)
            r.take(r.varint())
            r.take(4)
        for _ in range(r.varint()):
            r.take(8)
            r.take(r.varint())
        inputs_and_outputs = block[start:r.i]
        if segwit:
            for _ in range(n_in):
                for _ in range(r.varint()):
                    r.take(r.varint())
        ids.append(dsha256(version + inputs_and_outputs + r.take(4)))
    if r.i != len(block):
        raise ValueError(f"{len(block) - r.i} bytes after the last transaction")
    return ids


def merkle_root(hashes):
    level = list(hashes)
    while len(level) > 1:
        if len(level) % 2:
            level.append(level[-1])
        level = [dsha256(level[i] + level[i + 1]) for i in range(0, len(level), 2)]
    return level[0]


def mismatch(block, pin):
    """Return why a raw block differs from its manifest entry, or None when it matches."""
    if len(block) != pin["size"]:
        return f"size {len(block)}, pinned {pin['size']}"
    got = dsha256(block[:80])[::-1].hex()
    if got != pin["hash"]:
        return f"header hash {got}, pinned {pin['hash']}"
    try:
        ids = txids(block)
    except ValueError as e:
        return f"transactions do not parse: {e}"
    if len(ids) != pin["tx_count"]:
        return f"{len(ids)} transactions, pinned {pin['tx_count']}"
    if merkle_root(ids) != block[36:68]:
        return "transactions do not match the header's merkle root"
    return None


def fetch_pinned():
    with open(MANIFEST) as f:
        blocks = json.load(f)["blocks"]
    os.makedirs(OUT, exist_ok=True)
    for n, pin in enumerate(blocks):
        tag = f"[{n+1}/{len(blocks)}] {pin['height']} {pin['hash'][:16]}"
        path = f"{OUT}/{pin['height']}.blk"
        if os.path.exists(path):
            with open(path, "rb") as f:
                problem = mismatch(f.read(), pin)
            if problem is None:
                print(f"{tag} cached copy matches the manifest", flush=True)
                continue
            print(f"{tag} cached copy rejected ({problem}), fetching", flush=True)
        data = get(f"/block/{pin['hash']}/raw", binary=True, check=lambda b: mismatch(b, pin))
        with open(path, "wb") as f:
            f.write(data)
        print(f"{tag} fetched, matches the manifest", flush=True)
        time.sleep(1.0)
    print(f"done: {len(blocks)} blocks, {sum(b['tx_count'] for b in blocks)} txs, all matching {MANIFEST}")


def draw_sample():
    os.makedirs(OUT, exist_ok=True)
    manifest = []
    heights = [ANCHOR - i * STRIDE for i in range(COUNT)]
    for n, h in enumerate(heights):
        path = f"{OUT}/{h}.blk"
        bh = get(f"/block-height/{h}").strip()
        meta = json.loads(get(f"/block/{bh}"))
        if not os.path.exists(path) or os.path.getsize(path) != meta["size"]:
            data = get(f"/block/{bh}/raw", binary=True)
            if len(data) != meta["size"]:
                raise RuntimeError(f"size mismatch at {h}: got {len(data)} want {meta['size']}")
            with open(path, "wb") as f:
                f.write(data)
        manifest.append({
            "height": h, "hash": bh, "timestamp": meta["timestamp"],
            "tx_count": meta["tx_count"], "size": meta["size"], "weight": meta["weight"],
        })
        print(f"[{n+1}/{COUNT}] {h} {bh[:16]} txs={meta['tx_count']} size={meta['size']}", flush=True)
        time.sleep(1.0)
    with open(MANIFEST, "w") as f:
        json.dump({"anchor": ANCHOR, "stride": STRIDE, "count": COUNT, "blocks": manifest}, f, indent=1)
    span = manifest[0]["timestamp"] - manifest[-1]["timestamp"]
    print(f"done: {sum(b['tx_count'] for b in manifest)} txs across {COUNT} blocks, span {span/86400:.1f} days")


def main():
    if os.path.exists(MANIFEST):
        fetch_pinned()
    else:
        draw_sample()


if __name__ == "__main__":
    main()
