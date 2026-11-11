package io.papermc.astramc.network;

import io.netty.handler.flush.FlushConsolidationHandler;

/**
 * AstraMC - Krypton-inspired flush consolidation.
 *
 * Network stacks under packet bursts issue one syscall flush per packet write.
 * This handler suppresses intermediate flush() requests and issues a single
 * flush once either {@code explicitFlushAfterFlushes} flushes have been
 * suppressed, a read completes on the channel, or the handler is removed —
 * whichever comes first. consolidateWhenNoReadInProgress=true covers
 * fully-asynchronous write paths (login, status ping, region-thread offloads).
 *
 * Compression-ordering note (see astra_ports_v4.py): vanilla gates
 * setupCompression on the set-compression write future; with consolidation that
 * future completes late, so setupCompression runs inline right after the
 * set-compression packet is enqueued instead (wire order preserved by enqueue
 * order; the client cannot send compressed frames before it receives the
 * packet, so the eager decoder swap is safe).
 *
 * Config: AstraConfig network().flushConsolidation() (default ON).
 */
public final class AstraFlushConsolidator extends FlushConsolidationHandler {

    /** Max suppressed flushes before an explicit flush; 256 matches Krypton parity. */
    private static final int EXPLICIT_FLUSH_AFTER_FLUSHES = 256;

    public AstraFlushConsolidator() {
        super(EXPLICIT_FLUSH_AFTER_FLUSHES, true);
    }
}
