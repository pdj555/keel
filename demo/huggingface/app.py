import gradio as gr
import keel

CASES = [
    keel.Case("reset my password", expected="reset password", name="password-reset"),
    keel.Case("cancel my plan", expected="cancel plan", name="cancel-plan"),
]

def build_suite():
    suite = keel.Suite("support-agent")
    @suite.check(name="on_topic")
    def on_topic(case, result):
        return keel.contains(result.text, case.expected)
    return suite

def baseline_agent(query):
    if "password" in query:
        return "To reset password, use account settings."
    return "To cancel plan, open billing settings."

def regressed_agent(query):
    if "password" in query:
        return "Please contact support."
    return "To cancel plan, open billing settings."

def run_demo(mode):
    suite = build_suite()
    baseline = suite.evaluate(CASES, baseline_agent)
    current = suite.evaluate(CASES, regressed_agent if mode == "Introduce regression" else baseline_agent)
    diff = keel.compare(baseline, current)
    return baseline.summary(), current.summary(), diff.summary()

with gr.Blocks(title="Keel: Agent Regression Gate") as demo:
    gr.Markdown("# Keel\nCatch agent regressions that averages can hide. No API keys required.")
    mode = gr.Radio(["No regression", "Introduce regression"], value="Introduce regression", label="Scenario")
    run = gr.Button("Run regression gate", variant="primary")
    baseline = gr.Textbox(label="Baseline")
    current = gr.Textbox(label="Current")
    diff = gr.Textbox(label="Regression gate", lines=12)
    run.click(run_demo, inputs=mode, outputs=[baseline, current, diff])
    demo.load(run_demo, inputs=mode, outputs=[baseline, current, diff])

if __name__ == "__main__":
    demo.launch()
