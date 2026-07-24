import json
from pathlib import Path


class ConfigLoader:
    def __init__(self):
        self.clients_dir = Path("clients")

    def load_client(self, client_name: str) -> dict:
        """
        Load client configuration from clients/<client>/config.json
        """

        config_path = self.clients_dir / client_name / "config.json"

        if not config_path.exists():
            raise FileNotFoundError(
                f"Client configuration not found: {config_path}"
            )

        with open(config_path, "r", encoding="utf-8") as file:
            return json.load(file)  