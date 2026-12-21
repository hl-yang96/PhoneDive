"""Local VLM policy. Only return an action from the restricted vocabulary."""


class VisualPolicy:
    def __init__(self, weights):
        from mlx_vlm import load

        self.model, self.processor = load(weights)

    def decide(self, im, leg):
        from mlx_vlm import generate
        from mlx_vlm.prompt_utils import apply_chat_template

        prompt = "Transcribe the text at the bottom center. Reply with just the visible text."
        q = apply_chat_template(self.processor, self.model.config, prompt, num_images=1)
        ans = generate(
            self.model,
            self.processor,
            q,
            image=[im.crop((100, 1086, 476, 1146))],
            max_tokens=8,
            temperature=0,
            verbose=False,
        ).text.strip()

        return ("R" if leg == 1 else "F") if "END" in ans.upper() else "N"
