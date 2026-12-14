# Monitor One Wallet Across Five Chains with Pocket Network

A practical developer tutorial by PixelClipz for Pocket Network Season 2, CC-05.

Most RPC tutorials stop at "fetch the block number." Real apps have a harder problem. One wallet now lives on many chains at the same time, and any one of those chains can be slow, rate limited or temporarily unreachable. This tutorial builds a small monitoring tool that checks one wallet across Ethereum, Base, Arbitrum, Polygon and Optimism through Pocket Network, reports the latest block and balance for each chain, and tells you what to do when a request is slow or fails.

## What you will build

A Python script called `wallet_monitor.py` that:

1. Takes one wallet address.
2. Queries five chains in parallel through Pocket RPC endpoints.
3. Prints the latest block, the native token balance, the response time and the number of attempts for each chain.
4. Keeps going when one chain fails, instead of crashing the whole run.
5. Prints a plain English hint for common failures.
6. Can switch from the limited free trial endpoint to a paid production endpoint without changing the code.

## Prerequisites

* Python 3.9 or newer. Check with `python3 --version`.
* An internet connection.
* One EVM wallet address to monitor. This guide uses a well known public address for the test run so anyone can reproduce the result. Use your own address for real monitoring.
* No packages to install. The script uses only the Python standard library.
* No API key in the code. That is deliberate, for security.

## How Pocket endpoints work here

Every supported network is available at `https://{chain-slug}.api.pocket.network`. The five slugs used in this tutorial are `eth`, `base`, `arb-one`, `poly` and `op`. The full list is in the Pocket docs under Supported Chains.

One important note on access. The public endpoint is best treated as a limited trial with tight rate limits. It is fine for learning and testing this script. For production traffic, use Pocket's paid service. This script supports that move through an environment variable, shown near the end, so your code does not change when your access does.

## The code

Save this as `wallet_monitor.py`.

```python
#!/usr/bin/env python3
"""Monitor one wallet across five chains using Pocket Network RPC.

Standard library only. No API key is stored in this file.
Set POCKET_ENDPOINT_TEMPLATE to use your own paid endpoints, for example:
  POCKET_ENDPOINT_TEMPLATE="https://{slug}.api.pocket.network"
"""
import argparse, json, os, sys, time, urllib.error, urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

CHAINS = [
    ("Ethereum", "eth", "ETH"),
    ("Base", "base", "ETH"),
    ("Arbitrum", "arb-one", "ETH"),
    ("Polygon", "poly", "POL"),
    ("Optimism", "op", "ETH"),
]
TEMPLATE = os.environ.get("POCKET_ENDPOINT_TEMPLATE", "https://{slug}.api.pocket.network")

def rpc(slug, method, params, timeout, retries):
    url = TEMPLATE.format(slug=slug)
    body = json.dumps({"jsonrpc": "2.0", "method": method, "params": params, "id": 1}).encode()
    last_error = None
    for attempt in range(retries + 1):
        started = time.time()
        try:
            request = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"})
            with urllib.request.urlopen(request, timeout=timeout) as response:
                payload = json.load(response)
            elapsed = time.time() - started
            if "error" in payload:
                raise RuntimeError(f"RPC error {payload['error'].get('code')}: {payload['error'].get('message')}")
            return payload["result"], elapsed, attempt + 1
        except Exception as exc:  # timeout, HTTP error, RPC error, bad JSON
            last_error = exc
            if attempt < retries:
                time.sleep(1.5 * (attempt + 1))  # simple backoff, do not hammer the endpoint
    raise RuntimeError(str(last_error))

def check_chain(name, slug, symbol, address, timeout, retries):
    started = time.time()
    try:
        block_hex, _, tries_block = rpc(slug, "eth_blockNumber", [], timeout, retries)
        balance_hex, _, tries_balance = rpc(slug, "eth_getBalance", [address, "latest"], timeout, retries)
        return {
            "chain": name, "slug": slug, "status": "OK",
            "block": int(block_hex, 16),
            "balance": int(balance_hex, 16) / 10**18,
            "symbol": symbol,
            "seconds": round(time.time() - started, 2),
            "attempts": tries_block + tries_balance,
        }
    except Exception as exc:
        return {
            "chain": name, "slug": slug, "status": "FAILED",
            "error": str(exc), "seconds": round(time.time() - started, 2),
            "hint": hint_for(str(exc)),
        }

def hint_for(message):
    text = message.lower()
    if "timed out" in text or "timeout" in text:
        return "Slow response. Raise --timeout, retry later, or move production traffic to a paid endpoint."
    if "429" in text or "rate" in text:
        return "Rate limited. Slow down, add backoff, or use a paid endpoint for production."
    if "404" in text or "name or service not known" in text or "nodename" in text:
        return "Endpoint or chain slug is probably wrong. Check the slug in the Pocket supported chains list."
    if "invalid" in text and "address" in text:
        return "Wallet address is invalid. Check the 0x address and try again."
    return "Check your internet connection, the chain slug, and whether the endpoint is reachable."

def main():
    parser = argparse.ArgumentParser(description="Monitor one wallet across five chains with Pocket RPC.")
    parser.add_argument("address", help="Wallet address, for example 0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045")
    parser.add_argument("--timeout", type=float, default=20, help="Seconds to wait per request. Default 20.")
    parser.add_argument("--retries", type=int, default=2, help="Retries per request. Default 2.")
    parser.add_argument("--json", action="store_true", help="Print machine readable JSON instead of a table.")
    args = parser.parse_args()

    if not (args.address.startswith("0x") and len(args.address) == 42):
        print("Error: address must be a 42 character 0x wallet address.", file=sys.stderr)
        return 2

    results = []
    with ThreadPoolExecutor(max_workers=5) as pool:
        futures = [pool.submit(check_chain, name, slug, symbol, args.address, args.timeout, args.retries)
                   for name, slug, symbol in CHAINS]
        for future in as_completed(futures):
            results.append(future.result())
    order = {name: i for i, (name, _, _) in enumerate(CHAINS)}
    results.sort(key=lambda row: order[row["chain"]])

    if args.json:
        print(json.dumps({"address": args.address, "results": results}, indent=2))
    else:
        print(f"Wallet: {args.address}")
        print(f"{'Chain':<12} {'Status':<8} {'Block':<12} {'Balance':<22} {'Time':<8} Attempts")
        print("-" * 82)
        for row in results:
            if row["status"] == "OK":
                print(f"{row['chain']:<12} {row['status']:<8} {row['block']:<12} "
                      f"{row['balance']:.6f} {row['symbol']:<15} {row['seconds']:<8} {row['attempts']}")
            else:
                print(f"{row['chain']:<12} {row['status']:<8} {'-':<12} {'-':<22} {row['seconds']:<8} -")
                print(f"  Error: {row['error']}")
                print(f"  Hint: {row['hint']}")
    return 0 if any(row["status"] == "OK" for row in results) else 1

if __name__ == "__main__":
    raise SystemExit(main())
```

## Run it

```bash
python3 wallet_monitor.py 0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045
```

Useful options:

```bash
# Wait longer for slow chains
python3 wallet_monitor.py YOUR_ADDRESS --timeout 30

# Retry less, useful when testing failure handling
python3 wallet_monitor.py YOUR_ADDRESS --retries 0

# Machine readable output for a dashboard or alert job
python3 wallet_monitor.py YOUR_ADDRESS --json
```

## Expected response

Each chain should report `OK`, a current block number, a balance, a response time and 2 attempts. Two attempts is normal here. It means one request for the block number and one request for the balance, with no retries needed. Block numbers and balances will be different when you run it, because the chains keep moving.

## Actual test results

I ran the exact command above on 14 December 2026. All five chains responded.

```text
Wallet: 0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045
Chain        Status   Block        Balance                Time     Attempts
----------------------------------------------------------------------------------
Ethereum     OK       26626843     5.952855 ETH             1.76     2
Base         OK       70203894     3.129408 ETH             1.82     2
Arbitrum     OK       533162645    0.159412 ETH             1.94     2
Polygon      OK       99017091     593.349490 POL             1.91     2
Optimism     OK       160816188    0.181080 ETH             1.92     2
```

The whole five chain check finished in about two seconds because the chains are queried in parallel. In an earlier sequential test the same calls took much longer, and Ethereum alone took over fifteen seconds once. That difference is exactly why the next section matters.

## Troubleshooting slow or failed requests

This is the part most basic RPC examples skip.

### One chain is slow, the others are fine

That usually means that chain or its route is having a slow moment, not that your code is broken. The script already waits up to 20 seconds per request and retries twice with backoff. If a chain is regularly slow in your runs, raise the timeout for testing, then move production traffic to a paid endpoint instead of endlessly raising timeouts.

### Every chain fails at the same time

Check your own connection first. Then check the endpoint template. If all five fail together, the problem is almost never five chains at once. It is your network, your endpoint or your request format.

### HTTP 404

Your chain slug or endpoint is probably wrong. I tested this on purpose by pointing the script at a wrong endpoint template. Every chain failed cleanly, the script did not crash, and each row printed this hint: "Endpoint or chain slug is probably wrong. Check the slug in the Pocket supported chains list." Compare your slug with the Supported Chains page. Note that Arbitrum is `arb-one`, Polygon is `poly` and Optimism is `op`. Guessing `arbitrum`, `polygon` or `optimism` will fail.

### Rate limited, HTTP 429

You are sending requests too quickly for your access level. The public endpoint is a limited trial. Slow down, keep the retry backoff in place, cache results you do not need to refetch, and use a paid endpoint for production monitoring.

### Invalid address

The script checks the address before making any request. I tested it with a bad address and it stopped immediately with: "Error: address must be a 42 character 0x wallet address." Failing fast like this saves requests and makes the real problem obvious.

### A balance looks wrong

Check which chain you are reading. The same wallet can hold ETH on Ethereum, Base, Arbitrum and Optimism, and POL on Polygon, all at different amounts. Also remember that this script reads the native token balance only. ERC-20 token balances need a contract call, which is a good next step after this tutorial.

## Moving to production

When this moves from a test to a real monitoring job, do three things.

1. Use a paid Pocket endpoint. Set it through the environment, never hardcode a secret in the file:

```bash
POCKET_ENDPOINT_TEMPLATE="https://{slug}.api.pocket.network" python3 wallet_monitor.py YOUR_ADDRESS
```

Replace that template with the endpoint format from your paid access.

2. Run it on a schedule and store the JSON output, so you can alert when a balance changes or a chain starts failing repeatedly.

3. Alert on patterns, not single failures. One slow response is normal. The same chain failing on several runs in a row is worth waking up for.

## Security notes

* Never put a private key in a monitoring script. This tool only reads public chain data. It cannot move funds, and it should stay that way.
* Never commit API keys or paid endpoint secrets to a public repository. Use environment variables.
* A wallet address itself is public information, but think before publishing your own main wallet address in screenshots or posts.

## Where to go next

Add an ERC-20 balance check, save results to a file with a timestamp, or send yourself an alert when a balance drops. The structure here already supports all three, because each chain result is a clean record with status, block, balance, timing and error detail.

References: Pocket Network docs at docs.pocket.network, Supported Chains page, and the Agentic Portal at agent.pocket.network/services.
