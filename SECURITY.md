# Security and trust boundaries

This release candidate targets a trusted, single-operator workspace. Review all task inputs and model-facing instructions before use.

- Role files describe expected behavior. Enforce file, network and process permissions in the host.
- The queue records operator decisions and checks file digests. It does not authenticate users or resist a person who can rewrite the queue and evidence.
- The live exercise sends selected synthetic data to a loopback Ollama instance. Check which local service and model are active before using --live. Offline checks do not need a model.
- The demo applies an allowlisted comparison operator to a fixed template. Keep model responses separate from executable commands.
- Use ZIP verification only with trusted local builds and an independently retained manifest. It has no decompression quota. Checksums shipped alongside an archive are useful for detecting accidental changes, not for authenticating its publisher.
- The release scan checks a limited set of patterns. Manually inspect the final manifest for identifying details and private material.

## Reporting

Send a minimal synthetic reproduction privately to the maintainer through an established private channel. If private vulnerability reporting is enabled on the hosting platform, use that channel. Do not include live credentials or private data in public issues. This candidate has no guaranteed response time or maintenance window.
