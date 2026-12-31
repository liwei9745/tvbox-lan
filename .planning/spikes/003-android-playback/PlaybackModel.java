// JDK-only trace experiment. No Android code, bridge, player, or source input.
public final class PlaybackModel {
    enum Outcome { CLIP_ENDED, INCOMPLETE, NO_FRAME, NO_PROGRESS, DEADLINE, CANCELLED,
        DISCONTINUITY, CLOCK, SAMPLE_GAP, ASSET_IO, PARSE, CODEC_SETUP, DECODE,
        FORMAT, RENDER, PLAYER_TIMEOUT, UNKNOWN }
    enum Cleanup { NOT_STARTED, RUNNING, RETURNED, ERROR, THREW }

    // One session per listener and player; event times relative to launch, on one looper.
    static final class Session {
        final Runnable release;
        Outcome outcome;
        Cleanup cleanup = Cleanup.NOT_STARTED;
        long now, frameAt = -1, lastAt, lastPosition, startPosition;
        int increases;
        boolean sampling;

        Session(Runnable release) { this.release = release; }

        void finish(Outcome reason) {
            if (outcome != null) return;
            outcome = reason;  // Seal before release: it may reenter onPlayerError.
            cleanup = Cleanup.RUNNING;
            try {
                release.run();
                if (cleanup == Cleanup.RUNNING) cleanup = Cleanup.RETURNED;
            } catch (RuntimeException ignored) {
                cleanup = Cleanup.THREW;
            }
        }

        boolean tick(long ms) {
            if (outcome != null) return false;
            if (ms < now) finish(Outcome.CLOCK);
            else if ((now = ms) >= 10000) finish(Outcome.DEADLINE);
            return outcome == null;
        }

        void firstFrame(long ms) {
            if (!tick(ms)) return;
            if (frameAt >= 0) finish(Outcome.DISCONTINUITY);
            else frameAt = ms;
        }

        void sample(long ms, boolean playing, long position) {
            if (!tick(ms) || frameAt < 0) return;
            if (!playing) {
                sampling = false;
                increases = 0;
                return;
            }
            if (position < lastPosition || position > 4000 || position > ms + 100) {
                finish(Outcome.DISCONTINUITY);
                return;
            }
            if (!sampling) {
                sampling = true;
                startPosition = position;
            } else {
                long dt = ms - lastAt, dp = position - lastPosition;
                if (dt < 250 || dt > 750) { finish(Outcome.SAMPLE_GAP); return; }
                if (dp > dt + 100) { finish(Outcome.DISCONTINUITY); return; }
                if (dp == 0) {
                    increases = 0;
                    startPosition = position;
                } else increases++;
            }
            lastAt = ms;
            lastPosition = position;
        }

        boolean progressed() { return increases >= 2 && lastPosition - startPosition >= 900; }

        void ended(long ms, long endPosition) {
            if (!tick(ms)) return;
            if (frameAt < 0) finish(Outcome.NO_FRAME);
            else if (!progressed()) finish(Outcome.NO_PROGRESS);
            else if (lastPosition < 3500 || ms - lastAt > 750 || ms < 3900
                    || endPosition < 3950 || endPosition > 4050 || endPosition < lastPosition
                    || endPosition - lastPosition > ms - lastAt + 100) finish(Outcome.INCOMPLETE);
            else finish(Outcome.CLIP_ENDED);
        }

        void error(long ms, int code) {
            if (cleanup == Cleanup.RUNNING) { cleanup = Cleanup.ERROR; return; }
            if (!tick(ms)) return;
            switch (code) {  // Selected Media3 1.5.1 PlaybackException codes only.
                case 1003: finish(Outcome.PLAYER_TIMEOUT); break;
                case 2000: case 2005: finish(Outcome.ASSET_IO); break;
                case 3001: case 3003: finish(Outcome.PARSE); break;
                case 4001: case 4002: finish(Outcome.CODEC_SETUP); break;
                case 4003: case 4006: finish(Outcome.DECODE); break;
                case 4004: case 4005: finish(Outcome.FORMAT); break;
                case 7000: case 7001: finish(Outcome.RENDER); break;
                default: finish(Outcome.UNKNOWN);
            }
        }

        boolean modelAccepted() {
            return outcome == Outcome.CLIP_ENDED && cleanup == Cleanup.RETURNED;
        }
    }

    // Fake the player clock, release hook and both ordinary and reentrant callbacks.
    static class Trial {
        final Session s = new Session(this::release);
        int calls;
        void release() { calls++; }
        void advanceTo(int end) {
            s.firstFrame(100);
            for (int pos = 0; pos <= end; pos += 500) s.sample(100 + pos, true, pos);
        }
    }

    static int cases;
    static void expect(Trial trial, Outcome expected, Cleanup cleanup) {
        Session s = trial.s;
        if (s.outcome == null || trial.calls != 1) throw new AssertionError("missing finish: " + expected);
        s.finish(Outcome.CANCELLED); // Late cancel, timers and callbacks must be inert.
        s.firstFrame(11000);
        s.error(11001, 4003);
        s.ended(11002, 4000);
        if (s.outcome != expected || s.cleanup != cleanup || trial.calls != 1
                || s.modelAccepted() != (expected == Outcome.CLIP_ENDED && cleanup == Cleanup.RETURNED)) {
            throw new AssertionError(expected + " vs " + s.outcome + " / " + s.cleanup);
        }
        cases++;
        System.out.printf("mock t=%d first=%d pos=%d progress=%b %s release=%s accepted=%b%n",
                s.now, s.frameAt, s.lastPosition, s.progressed(), s.outcome, s.cleanup, s.modelAccepted());
    }

    static void check(Outcome expected, java.util.function.Consumer<Trial> events) {
        Trial t = new Trial();
        events.accept(t);
        expect(t, expected, Cleanup.RETURNED);
    }

    public static void main(String[] args) {
        check(Outcome.CLIP_ENDED, t -> { t.advanceTo(3500); t.s.ended(4100, 4000); });
        check(Outcome.INCOMPLETE, t -> { t.advanceTo(1500); t.s.ended(2100, 2000); });
        check(Outcome.INCOMPLETE, t -> { t.advanceTo(3500); t.s.ended(4100, 3600); });
        check(Outcome.INCOMPLETE, t -> { t.advanceTo(3500); t.s.ended(4800, 4000); });
        check(Outcome.NO_FRAME, t -> { t.s.sample(3500, true, 3500); t.s.ended(4100, 4000); });
        check(Outcome.NO_PROGRESS, t -> { t.s.firstFrame(100); t.s.ended(4100, 4000); });
        check(Outcome.NO_PROGRESS, t -> { t.advanceTo(3000); t.s.sample(3600, true, 3000); t.s.ended(4100, 4000); });
        check(Outcome.NO_PROGRESS, t -> { t.advanceTo(3000); t.s.sample(3600, false, 3500); t.s.ended(4100, 4000); });
        check(Outcome.DISCONTINUITY, t -> { t.advanceTo(500); t.s.sample(1100, true, 200); });
        check(Outcome.DISCONTINUITY, t -> { t.advanceTo(500); t.s.sample(1100, true, 3000); });
        check(Outcome.DISCONTINUITY, t -> { t.advanceTo(500); t.s.firstFrame(700); });
        check(Outcome.CLOCK, t -> { t.advanceTo(500); t.s.tick(599); });
        check(Outcome.SAMPLE_GAP, t -> { t.advanceTo(500); t.s.sample(1500, true, 1400); });
        check(Outcome.DEADLINE, t -> t.s.tick(10000));
        check(Outcome.DEADLINE, t -> { t.advanceTo(3500); t.s.ended(10000, 4000); });
        check(Outcome.CANCELLED, t -> { t.advanceTo(3500); t.s.finish(Outcome.CANCELLED); t.s.ended(4100, 4000); });
        check(Outcome.PLAYER_TIMEOUT, t -> t.s.error(100, 1003));
        check(Outcome.ASSET_IO, t -> t.s.error(100, 2005));
        check(Outcome.PARSE, t -> t.s.error(100, 3001));
        check(Outcome.CODEC_SETUP, t -> t.s.error(100, 4001));
        check(Outcome.DECODE, t -> { t.advanceTo(3500); t.s.error(3800, 4003); });
        check(Outcome.FORMAT, t -> t.s.error(100, 4005));
        check(Outcome.RENDER, t -> t.s.error(100, 7001));
        check(Outcome.UNKNOWN, t -> t.s.error(100, -1));

        Trial timeout = new Trial() {
            @Override void release() { super.release(); s.error(4200, 1003); }
        };
        timeout.advanceTo(3500);
        timeout.s.ended(4100, 4000);
        expect(timeout, Outcome.CLIP_ENDED, Cleanup.ERROR);
        Trial failed = new Trial() {
            @Override void release() { super.release(); throw new IllegalStateException(); }
        };
        failed.s.finish(Outcome.CANCELLED);
        expect(failed, Outcome.CANCELLED, Cleanup.THREW);
        Trial old = new Trial();
        old.s.finish(Outcome.CANCELLED);
        Trial retry = new Trial();
        old.s.firstFrame(100);
        retry.s.sample(3100, true, 3000);
        old.s.ended(4100, 4000);
        retry.s.ended(4100, 4000);
        expect(old, Outcome.CANCELLED, Cleanup.RETURNED);
        expect(retry, Outcome.NO_FRAME, Cleanup.RETURNED);
        System.out.println("mock cases=" + cases + "; Android not run; playbackVerified=false");
    }
}
