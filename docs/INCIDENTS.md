# Incidents

Things that broke while we built and measured this. Each one changed the code.

## One model name, two different backends

**Symptom.** The same request to one alias returned 37 input tokens or 72, at random. Some replies reported reasoning tokens and some did not. The replies with 72 tokens and no reasoning count were also slower.

**What it means.** The endpoint serves one name from more than one backend. This is the drift the project is about, met in the control channel.

**What changed.** The token signal compares A and B inside one pair and uses only the sign, so a random route adds noise instead of a false alarm. The [counts](EVALUATION.md#choosing-the-probes) are published.

## Replies that never came

**Symptom.** Most replies took two to six seconds. The rest hung for a minute or longer, and a batch waits for its slowest call.

**What changed.** A request without a full reply in 15 seconds is dropped and sent again. See [ADR 0002](adr/0002-lost-replies.md).

## A firewall page read as a bad API key

**Symptom.** A run stopped with an authentication error although the key was valid. A web firewall in front of the API had answered with an HTML page and status 403.

**What changed.** An HTML 401 or 403 is reported as `gateway`. The API never saw such a request, so it can be repeated without a second charge.

## Free attempts from a long prompt

**Symptom.** Found in review. A visitor could write "answer with an essay" as the hidden prompt. Every B reply hit the length limit, the check ended as a technical failure and the attempt was returned. That made paid runs unlimited up to the daily cap.

**What changed.** Only service failures return an attempt. [A test](../tests/test_disconnect.py) repeats the trick.

## Ten wrong keys locked everyone out

**Symptom.** Found in review. Failed logins were counted per address, and behind a reverse proxy all visitors shared one address. A global counter had the same effect after 120 guesses.

**What changed.** A valid key is checked first and always passes. The proxy passes on the real address.
