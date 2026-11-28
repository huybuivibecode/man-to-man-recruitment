from pathlib import Path


class PromptService:
    def __init__(self, prompt_dir: Path) -> None:
        self.prompt_dir = prompt_dir

    def load(self, name: str) -> str:
        path = (self.prompt_dir / f"{name}.md").resolve()
        try:
            path.relative_to(self.prompt_dir.resolve())
        except ValueError as error:
            raise FileNotFoundError(f"Prompt not found: {name}") from error
        if not path.is_file():
            raise FileNotFoundError(f"Prompt not found: {name}")
        return path.read_text(encoding="utf-8").strip()
