package io.papermc.astramc.network;

import io.netty.handler.flush.FlushConsolidationHandler;

/**
 * AstraMC start - Krypton-inspired flush consolidation
 *
 * Port of the Krypton (LGPL-3.0, Andrew Steinborn / CaffeineMC) network flush
 * consolidation mechanism. Instead of flushing the outbound channel for every
 * packet write (one syscall per write, storming under load), flushes are
 * batched: an explicit flush is only forwarded once every 256 pending
 * flushes, when the channel goes back to read-in-progress, or when it becomes
 * unwritable - whichever comes first. Netty's own FlushConsolidationHandler
 * provides the exact mechanism; Krypton's delta is wiring it with
 * consolidateWhenNoReadInProgress=true so bursts that never pause for a read
 * still consolidate (the dominant pattern for chunk-section and entity
 * tracker bursts on a busy region thread).
 *
 * Threshold 256 = Krypton's tested default: large enough to amortize syscall
 * cost, small enough that flush latency stays imperceptible (a flush always
 * lands within 256 packets or at the next read boundary).
 *
 * Region-thread safe: each pipeline is owned by one connection's event loop;
 * the handler holds only per-connection counters.
 * AstraMC end - Krypton-inspired flush consolidation
 */
public final class AstraFlushConsolidator extends FlushConsolidationHandler {

    public AstraFlushConsolidator() {
        // Krypton parity: 256 pending flushes before a forced flush, plus
        // consolidation when no read is in progress.
        super(256, true);
    }
}
