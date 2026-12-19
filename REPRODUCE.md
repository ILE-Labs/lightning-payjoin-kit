# Reproducing the results

These steps reproduce, from a fresh clone, what the README and the research record
report as run: the test suite, the LDK and Bitcoin Core integration tests, and the
four research harnesses. Each step states the output to expect.

## What this shows, and what it does not

- The funding flow works. Two real LDK `ChannelManager` instances accept the
  library's funding outpoint and reach a usable channel (step 3), and Bitcoin Core
  accepts and mines a collaborative funding transaction built by the library
  (step 4).
- The research harnesses reproduce the recorded results (step 5).
- None of this is evidence of privacy. The recorded finding is that the
  construction does not deliver its privacy property; see
  [the central result](./research/02-the-central-result.md).
- Steps 3 and 4 are separate tests. The two-node test runs inside LDK's own test
  framework with no blockchain, and the regtest test uses the library's simulated
  channel funder with no Lightning nodes. No single run has LDK nodes funding a
  channel on regtest.

## Requirements

- git and bash
- Rust 1.78 or later. The library and its own tests need only 1.75.
- Docker with Compose, for step 4
- Python 3, for the mainnet harness in step 5
- Internet access, for crates, the `bitcoin/bitcoin:28.0` image, and 31 mainnet
  blocks of about 47 MB

Last run in full, exactly as written, on 2026-12-15: Ubuntu 26.04, Rust 1.100.0,
Docker 29.9.3 with Compose v5.7.1, Python 3.14.4.

## 1. Get the code

    git clone https://github.com/ILE-Labs/lightning-payjoin-kit
    cd lightning-payjoin-kit

If you were given a commit or tag to review, check it out with `git checkout <commit>`.

## 2. Test suite

    cargo test

Every `test result:` line reads `ok`, and the passed counts add up to 33.

## 3. Two LDK nodes accept the collaborative funding outpoint

    cargo test --features ldk-test-utils --test ldk_two_node_harness -- --ignored

Expected: `test two_ldk_nodes_accept_collaborative_manual_funding_outpoint ... ok`.

## 4. Bitcoin Core accepts and mines the funding transaction

    docker compose up -d bitcoind
    docker compose exec -T bitcoind bitcoin-cli -regtest -rpcuser=lpk -rpcpassword=lpk -rpcwait getblockcount
    cargo test --features corepc --test corepc_regtest -- --ignored
    docker compose exec -T bitcoind bitcoin-cli -regtest -rpcuser=lpk -rpcpassword=lpk getblockcount
    docker compose down -v

The first `getblockcount` waits until the node answers, then prints `0`. The test
prints `test broadcasts_collaborative_funding_transaction_on_bitcoin_core_regtest ... ok`.
The second `getblockcount` prints `103`, the block the research record names for this
transaction. `docker compose down -v` removes the node and its data.

The compose file publishes the RPC port, 18443, on all interfaces with fixed
credentials. On a machine reachable from the internet, keep that port closed.

## 5. Research harnesses

Each harness writes its output over the recorded copy in its `raw/` folder, so
`git diff` shows exactly where a run differs from the record.

    (cd research/adversarial-harness && ./run.sh)
    (cd research/fee-arithmetic && ./run.sh)
    (cd research/roundtrip-timing && ./run.sh)
    (cd research/mainnet-baseline && ./run.sh)
    git diff --stat -- research
    git diff -- research

On its first run the mainnet harness downloads the 31 pinned blocks into
`research/mainnet-baseline/raw/blocks/`, which git does not track. Every block,
downloaded or already present, must match `raw/manifest.json` before it is
analysed: byte length, header hash, transaction count, and the merkle root of its
transactions. A block that does not match stops the run.

The only differences to expect:

- `adversarial-harness`, `fee-arithmetic` and `mainnet-baseline`: the environment
  and date lines at the top of each output file.
- `roundtrip-timing`: the environment and date lines, and the measured timings and
  the figures derived from them, which depend on the machine. It still reports
  `result: PASS`.

Restore the recorded files with `git checkout -- research`.
