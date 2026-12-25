# Roadmap

Not promised, roughly in order of value.

- **Harder accuracy probes for close models.** An older sibling of the control model is hard to tell apart today.
- **More independent control checks.** A 1% false alarm rate confirmed by live data alone needs at least 299 unmodified checks without an alarm.
- **Reuse of a saved reference.** Measure how the false alarm rate grows when one reference serves many checks.
- **Latency as a separate signal,** reported next to the behavior verdict and never mixed into it.
- **More faults in the proxy:** lower temperature, a changed output limit, rewritten user text.
- **Tool calls and structured output** in the probe set.
