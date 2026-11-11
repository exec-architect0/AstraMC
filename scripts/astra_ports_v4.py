#!/usr/bin/env python3
"""astra_ports_v4.py — flush-consolidation correctness fix.

The Krypton-inspired consolidator (v2) defers outbound flushes. Vanilla gates
`setupCompression` on the set-compression WRITE FUTURE
(PacketSendListener.thenRun); with deferred flushes that future completes late,
so packets written in between (login-success) escape the compression encoder
and go out raw-framed — breaking any correctly-framed client (observed as
zlib 'incorrect header check' in benchmark bots).

Fix: when flush-consolidation is enabled, run setupCompression synchronously
right after enqueueing the set-compression packet. Wire order is preserved by
enqueue order (the packet itself is written before the encoder is added; every
later write passes the encoder; the client cannot send compressed frames until
it receives the set-compression packet, so the eager decoder swap is safe).

Idempotent via "AstraMC start" marker; anchors assert loudly.
"""
import os
import sys

MC = "/home/z/my-project/server-fork/Folia/folia-server/src/minecraft/java"

applied = skipped = 0


def edit(relpath, old, new):
    global applied, skipped
    p = os.path.join(MC, relpath)
    with open(p) as f:
        src = f.read()
    marker = next((ln.strip() for ln in new.strip().splitlines()
                   if "AstraMC start" in ln), new[:40])
    if marker in src:
        skipped += 1
        return
    assert old in src, f"ANCHOR MISSING in {relpath}: {old[:90]!r}"
    src = src.replace(old, new, 1)
    with open(p, "w") as f:
        f.write(src)
    applied += 1


def main():
    edit(
        "net/minecraft/server/network/ServerLoginPacketListenerImpl.java",
        """         if (this.server.getCompressionThreshold() >= 0 && !this.connection.isMemoryConnection()) {
            this.connection
               .send(
                  new ClientboundLoginCompressionPacket(this.server.getCompressionThreshold()),
                  PacketSendListener.thenRun(() -> this.connection.setupCompression(this.server.getCompressionThreshold(), true))
               );
         }""",
        """         if (this.server.getCompressionThreshold() >= 0 && !this.connection.isMemoryConnection()) {
            // AstraMC start - Krypton-inspired flush consolidation: compression pipeline
            // setup must not be gated on the write future. The consolidator defers that
            // future, so a packet written between deferral and the deferred flush would
            // bypass the compression encoder (raw-framed after compression was enabled).
            // Wire order is preserved by enqueue order: this packet is written before the
            // encoder is added, every later write passes the encoder, and the client
            // cannot send compressed frames before it receives this packet, so the eager
            // decoder swap is safe. setupCompression is idempotent (threshold re-set).
            if (io.papermc.astramc.AstraConfig.get().network().flushConsolidation()) {
               this.connection.send(new ClientboundLoginCompressionPacket(this.server.getCompressionThreshold()));
               this.connection.setupCompression(this.server.getCompressionThreshold(), true);
            } else {
            // AstraMC end - Krypton-inspired flush consolidation compression ordering
            this.connection
               .send(
                  new ClientboundLoginCompressionPacket(this.server.getCompressionThreshold()),
                  PacketSendListener.thenRun(() -> this.connection.setupCompression(this.server.getCompressionThreshold(), true))
               );
            // AstraMC start - Krypton-inspired flush consolidation compression ordering (close)
            }
            // AstraMC end - Krypton-inspired flush consolidation compression ordering (close)
         }""",
    )

    print(f"ports v4: {applied} applied, {skipped} already present")
    if applied == 0 and skipped == 0:
        print("WARN: nothing matched — check anchors", file=sys.stderr)


if __name__ == "__main__":
    main()
