---
title: Keel Regression Gate
emoji: 🧪
colorFrom: gray
colorTo: blue
sdk: gradio
sdk_version: 5.49.1
app_file: app.py
pinned: false
---

# Keel Regression Gate

Interactive demonstration of [Keel](https://github.com/pdj555/keel), a Python regression gate for LLM agents.

Choose **Introduce regression** and run the comparison to see an individual failing case block the gate. Choose **No regression** for the passing control.

No model credentials or paid APIs are required.

## Deploy

Copy the files in this directory to the root of a new Gradio Space. Hugging Face installs `requirements.txt` automatically. The GitHub source remains the canonical implementation.

## Validate locally

```bash
pip install -r requirements.txt
python app.py
```

The Gradio interface has not yet been deployed or verified in a live Space.
