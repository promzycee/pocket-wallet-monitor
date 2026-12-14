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
