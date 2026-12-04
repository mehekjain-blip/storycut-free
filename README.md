# Storycut public runner

This repository currently contains only a **manual fictional source, duplicate-prevention, speech and video diagnostic**. The source and publication-safety checks use synthetic fixtures and an offline SQLite database only; it does not research live news, schedule videos, post to Instagram, or contain production credentials. The diagnostic runs on a standard GitHub-hosted runner, uploads no artifacts, and does not call paid AI APIs. Audio, video and model files remain on the ephemeral runner.

A successful diagnostic is not proof that captions are synchronized, that real news is accurate, or that the automation is ready to publish. Model and runtime licensing still require review before production use. See `external-ctc/LICENSE` for the upstream CTC alignment code license.

`candidate_render.py` is an experimental, no-credential renderer for a supplied
English script. Its request and output are digest-bound and it can be exercised
with a fictional fixture using `hosted_candidate_check.py`. It does **not**
validate news or authorize publication; a trusted private publisher must repeat
source, speech, caption, rights and ledger checks on the returned bytes. It is
not scheduled and is not connected to Instagram.
