#!/usr/bin/env python3
"""fetch_plugins.py — download real-world server plugins for AstraMC compat testing.

Sources: Modrinth API (clean JSON + direct CDN urls) and GitHub releases.
Targets MC 1.21.x server-side plugins of every flavor:
  - WorldEdit   (Paper/Bukkit legacy, heavy scheduler+event use)
  - LuckPerms   (Bukkit, officially Folia-supported)
  - Chunky      (Paper, Folia-supported, region-threaded)
  - EssentialsX (pure Spigot/Bukkit legacy, NOT folia-marked historically)
  - Vault       (pure Bukkit legacy API provider)

Output: <out> (default: <repo>/plugins-corpus, or $OUT if set).
Usage:  scripts/fetch_plugins.py [--out DIR]
"""
import argparse
import json
import os
import sys
import urllib.request

UA = {"User-Agent": "AstraMC-compat-corpus/1.0 (build testing)"}
MODRINTH = "https://api.modrinth.com/v2"


def get_json(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode())


def download(url, dst):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=300) as r, open(dst, "wb") as f:
        while True:
            chunk = r.read(1 << 16)
            if not chunk:
                break
            f.write(chunk)
    return os.path.getsize(dst)


def modrinth_pick(slug, loaders, pin=None):
    """Return (url, filename, version_number, game_versions) for matching build.

    ``pin`` selects an exact Modrinth version number; otherwise newest wins.
    """
    versions = get_json(f"{MODRINTH}/project/{slug}/version")
    for v in versions:  # newest first
        if pin is not None and v.get("version_number") != pin:
            continue
        gl = set(v.get("game_versions") or [])
        # accept any 1.21.x (api-version compat carries older listings forward)
        if not any(g.startswith("1.21") for g in gl):
            continue
        ld = set(v.get("loaders") or [])
        if not (ld & set(loaders)):
            continue
        for f in v["files"]:
            if f["primary"]:
                return f["url"], f["filename"], v["version_number"], v["game_versions"]
    return None


def main():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=os.environ.get("OUT",
                                                    os.path.join(root, "plugins-corpus")))
    args = ap.parse_args()
    out = args.out
    os.makedirs(out, exist_ok=True)
    results = []

    plan = [
        # WorldEdit 7.4.3+ ships class-file version 69 (Java 25); 7.4.2 is the
        # newest 1.21.11 build that runs on the JDK 21 server runtime.
        ("WorldEdit", "worldedit", ["paper", "bukkit", "folia"], "7.4.2"),
        ("LuckPerms", "luckperms", ["bukkit", "paper", "folia"], None),
        ("Chunky", "chunky", ["paper", "bukkit", "folia", "spigot"], None),
        ("EssentialsX", "essentialsx", ["paper", "bukkit", "spigot", "folia"], None),
    ]
    for name, slug, loaders, pin in plan:
        try:
            hit = modrinth_pick(slug, loaders, pin)
            if not hit:
                results.append((name, "NO-MATCH", 0, ""))
                continue
            url, fname, ver, gvs = hit
            dst = os.path.join(out, fname)
            if os.path.exists(dst) and os.path.getsize(dst) > 10000:
                results.append((name, f"CACHED {ver}", os.path.getsize(dst), fname))
                continue
            size = download(url, dst)
            results.append((name, f"OK {ver} (gv:{','.join(gvs[-3:])})", size, fname))
        except Exception as e:
            results.append((name, f"FAIL {type(e).__name__}: {e}", 0, ""))

    # Vault: GitHub release (classic pure-Bukkit plugin)
    vault_urls = [
        "https://github.com/MilkBowl/Vault/releases/download/1.7.3/Vault.jar",
    ]
    vdst = os.path.join(out, "Vault.jar")
    if not (os.path.exists(vdst) and os.path.getsize(vdst) > 10000):
        for u in vault_urls:
            try:
                size = download(u, vdst)
                results.append(("Vault", "OK 1.7.3", size, "Vault.jar"))
                break
            except Exception as e:
                results.append(("Vault", f"FAIL {u} {e}", 0, ""))
    else:
        results.append(("Vault", "CACHED 1.7.3", os.path.getsize(vdst), "Vault.jar"))

    for name, status, size, fname in results:
        print(f"{name:14s} {status:40s} {size:>10,d} B  {fname}")
    ok = sum(1 for r in results if "OK" in r[1] or "CACHED" in r[1])
    print(f"\n{ok}/{len(results)} plugins ready in {out}")
    return 0 if ok == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
