import test from "node:test";
import assert from "node:assert/strict";
import { Protocol, receive } from "../src/stream.ts";

function frame(i: number, n: string) {
  return (
    "id: " +
    i +
    "\r\nevent: " +
    n +
    '\r\ndata: {"v":1,"seq":' +
    i +
    ',\r\ndata: "run":"A","sample":"маркер"}\r\n\r\n'
  );
}

test("all byte boundaries, comments and duplicates", async () => {
  const payload =
    frame(1, "started") +
    ": heartbeat\n\n" +
    frame(1, "started") +
    frame(2, "decision") +
    frame(3, "revealed") +
    frame(4, "done");
  const out: string[] = [];
  await receive(
    new ReadableStream({
      start(c) {
        for (const x of new TextEncoder().encode(payload))
          c.enqueue(Uint8Array.of(x));
        c.close();
      },
    }),
    (evt) => {
      assert.equal(evt.payload.sample, "маркер");
      out.push(evt.name);
    },
  );
  assert.deepEqual(out, ["started", "decision", "revealed", "done"]);
});
test("disclosure and continuity", () => {
  for (const bad of [
    frame(2, "revealed"),
    frame(3, "decision"),
    frame(2, "done").replace('"A"', '"B"'),
  ]) {
    assert.throws(() => new Protocol().feed(frame(1, "started") + bad));
  }
});
