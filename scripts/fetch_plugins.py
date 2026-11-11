#!/usr/bin/env python3
"""fetch_plugins.py — download real-world server plugins for AstraMC compat testing.

Sources: Modrinth API (clean JSON + direct CDN urls) and GitHub releases.
Targets MC 1.21.x server-side plugins of every flavor:
  - WorldEdit   (Paper/Bukkit legacy, heavy scheduler+event use)
  - LuckPerms   (Bukkit, officially Folia-supported)
  - Chunky      (Paper, Folia-supported, region-threaded)
  - EssentialsX (pure Spigot/Bukkit legacy, NOT folia-marked historically)
  - Vault       (pure Bukkit legacy API provider)
Output: /home/z/my-project/plugins-corpus/
"""
import json
import os
import sys
import urllib.request

OUT = "/home/z/my-project/plugins-corpus"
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


def modrinth_latest(slug, loaders):
    """Return (url, filename, version_number, game_versions) for best matching build."""
    versions = get_json(f"{MODRINTH}/project/{slug}/version")
    for v in versions:  # newest first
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
    os.makedirs(OUT, exist_ok=True)
    results = []

    plan = [
        ("WorldEdit", "worldedit", ["paper", "bukkit", "folia"]),
        ("LuckPerms", "luckperms", ["bukkit", "paper", "folia"]),
        ("Chunky", "chunky", ["paper", "bukkit", "folia", "spigot"]),
        ("EssentialsX", "essentialsx", ["paper", "bukkit", "spigot", "folia"]),
    ]
    for name, slug, loaders in plan:
        try:
            hit = modrinth_latest(slug, loaders)
            if not hit:
                results.append((name, "NO-MATCH", 0, ""))
                continue
            url, fname, ver, gvs = hit
            dst = os.path.join(OUT, fname)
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
    vdst = os.path.join(OUT, "Vault.jar")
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
    print(f"\n{ok}/{len(results)} plugins ready in {OUT}")
    return 0 if ok == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
