// Starts the daily container on a cron schedule and waits for it to finish.
// The container runs `python -m trumps.cloud_job` (see Dockerfile). All the real work happens there.
import { DurableObject } from "cloudflare:workers";

// Settings and secrets handed on to the container (they reach it as environment variables).
const PASS_ON = [
  "R2_ENDPOINT", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_DATA_BUCKET", "R2_SLIDES_BUCKET",
  "PUBLIC_BASE_URL", "IG_USER_ID", "IG_ACCESS_TOKEN", "PUBLISH",
];

export class TrumpsJob extends DurableObject {
  currentRun = null;

  // One run at a time: a second trigger while a run is active simply waits for that run.
  run(label) {
    if (!this.currentRun) {
      this.currentRun = this.runOnce(label).finally(() => {
        this.currentRun = null;
      });
    }
    return this.currentRun;
  }

  async runOnce(label) {
    const container = this.ctx.container;
    if (!container.running) {
      const env = {};
      for (const name of PASS_ON) {
        if (this.env[name]) env[name] = String(this.env[name]);
      }
      console.log(`starting the daily container (scheduled ${label}, PUBLISH=${env.PUBLISH || "unset"})`);
      await container.start({
        image: container.images.base,
        instance: "basic", // 1 GiB of memory; use "standard-1" if a run ever runs out of memory
        enableInternet: true, // needed: the job talks to R2 and to the Instagram API
        env,
      });
    }
    try {
      await container.monitor(); // resolves when the job exits with code 0, throws for any other exit code
      console.log("the daily job finished");
    } catch (err) {
      console.error(`the daily job FAILED (exit code ${err && err.exitCode}): ${err}`);
      throw err;
    }
  }
}

export default {
  async fetch() {
    return new Response("Train Trumps daily job. Nothing to see here.", { status: 404 });
  },

  async scheduled(controller, env) {
    const label = new Date(controller.scheduledTime).toISOString();
    await env.TRUMPS_JOB.getByName("daily").run(label);
  },
};
