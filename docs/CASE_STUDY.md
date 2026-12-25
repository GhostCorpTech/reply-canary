# Case study: "we changed nothing, but the answers got worse"

[Русская версия](CASE_STUDY.ru.md)

## The situation

A company automates part of its work with a language model behind someone else's API: sorting requests, filling in forms, drafting replies. One morning the results are worse. The team looks for a mistake in its own prompt, because that is the part it can see. Days go into rewriting something that was fine.

The cause may be on the other side. The provider or a reseller switched the model, added its own instruction or started cutting long documents. The address, the key and the model name in the reply stay the same.

We met this twice in our own projects and built a tool that answers one question before anyone touches the prompt: **is the service behaving the way it did?**

## What we did

ReplyCanary sends the same short tasks to the service in question and to a control one. The tasks have exact answers, so a program checks them and nobody has to read anything. The tool then says "changed", "no difference found" or "not enough data", and shows the pairs of answers behind the verdict.

To learn how far it can be trusted, we damaged a real service in known ways and counted what the tool caught. The [results](../README.md#what-it-notices-and-what-it-misses) include what it missed.

## What it gives

- **A quick check instead of an argument.** A check takes up to 120 short calls and stops earlier when the answer is clear. The team learns whether to look at its own prompt or write to the provider.
- **Evidence.** The provider gets specific pairs of requests and replies instead of "it got worse".
- **A predictable cost.** The spending cap is set in advance and the check does not start if it could be exceeded.

## What it does not give

- It does not say who changed what. It sees behavior.
- Rare faults, one request in ten, usually slip through.
- A close relative of the same model looks the same on these tasks.
- It checks general skills. For your own process, add tasks taken from that process.

## Where it fits

- Before rewriting a prompt that "suddenly broke".
- When choosing between two resellers of the same model.
- When accepting a contractor's work, if the solution depends on an outside model.
- In the release process, as one more automatic step.

Questions or a similar problem: [tech@ghostcorp.online](mailto:tech@ghostcorp.online), [Telegram](https://t.me/GhostCorpTech).
