export type Frame = { name: string; payload: Record<string, unknown> };

export class Protocol {
  seq = 0;
  run = "";
  done = false;
  locked = false;
  private partial = "";
  decode(block: string): Frame | undefined {
    const lines = block.split(/\r?\n/);
    const get = (k: string) =>
      lines
        .filter((l) => l.startsWith(k + ":"))
        .map((l) => l.slice(k.length + 1).replace(/^ /, ""));
    const data = get("data");
    if (!data.length) return;
    const name = get("event").at(-1) || "";
    const payload = JSON.parse(data.join("\n"));
    if (
      !payload ||
      payload.v !== 1 ||
      typeof payload.run !== "string" ||
      !Number.isSafeInteger(payload.seq) ||
      payload.seq < 1 ||
      get("id").at(-1) !== String(payload.seq)
    )
      throw Error("bad_event");
    if (this.run && payload.run !== this.run) throw Error("changed_run");
    if (payload.seq <= this.seq) return;
    if (
      this.done ||
      payload.seq !== this.seq + 1 ||
      (!this.seq && name !== "started")
    )
      throw Error("broken_stream");
    if (name === "revealed" && !this.locked) throw Error("early_reveal");
    if (name === "decision") this.locked = true;
    this.done = name === "done";
    this.seq = payload.seq;
    this.run = payload.run;
    return { name, payload };
  }
  feed(chunk: string) {
    this.partial += chunk;
    const blocks = this.partial.split(/\r?\n\r?\n/);
    this.partial = blocks.pop() || "";
    if (this.partial.length > 150000) throw Error("event_too_big");
    return blocks.map((b) => this.decode(b)).filter((v): v is Frame => !!v);
  }
}

export async function receive(
  body: ReadableStream<Uint8Array<ArrayBuffer>>,
  onEvent: (frame: Frame) => void,
) {
  const reader = body
    .pipeThrough(new TextDecoderStream("utf-8", { fatal: true }))
    .getReader();
  const protocol = new Protocol();
  try {
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      for (const row of protocol.feed(value)) onEvent(row);
    }
    if (!protocol.done) throw Error("disconnected");
  } finally {
    await reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}
