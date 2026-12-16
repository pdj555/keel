# Security

## Reporting

Report vulnerabilities privately through [GitHub security advisories](https://github.com/pdj555/keel/security/advisories/new). Please do not open a public issue.

Only the latest release is supported.

## Trust model

keel runs code you give it and grades text your agent produces. The line between the two is the whole model.

**Trusted: your suite.** `keel run suite.py` imports and executes `suite.py`, the same as `python suite.py`. Run only suites you would run yourself. The GitHub Action does the same with the suite path and `extra-requirements` you pass it; the latter is split into words on purpose so you can pass flags like `-r requirements.txt`.

**Untrusted: agent output.** keel never evaluates, executes or unpickles what an agent returns. Checks compare strings. The LLM judge fences each answer in a tag with a random nonce, tells the grader that fenced text is data, and accepts only a `<score>` tag or a bare number in 0..1 from the grader's reply. Anything else scores 0. This narrows prompt injection; it cannot rule it out, so gate releases on deterministic checks where you can.

**Baselines are JSON.** They are parsed with `json`, never `pickle` or YAML.

## Supply chain

- Zero runtime dependencies. Provider SDKs are optional extras.
- Every GitHub Action is pinned to a full commit SHA, and Dependabot proposes updates after a seven-day cooldown.
- CI audits the workflows and the Action with [zizmor](https://docs.zizmor.sh), scans the optional extras with [pip-audit](https://pypi.org/project/pip-audit/), and lints with ruff's security rules.
- Releases go to PyPI by Trusted Publishing: no stored token. Each release carries a PEP 740 attestation linking the files to the workflow run that built them.
